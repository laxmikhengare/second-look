"""The hard limits around the second look, with a fake model (plan tests 13 to 17). No internet, no real AI."""
import datetime as dt
from types import SimpleNamespace as O

import numpy as np
import pytest
from google.genai import types
from PIL import Image

from guard import llm, look

T = dt.datetime(2018, 3, 7, 11, 0)
SITE = {"zones": {"green": {"name": "Grass", "polygon": [[100, 100], [3000, 100], [3000, 2000], [100, 2000]], "people_min": 5, "vehicle_min": 3, "normal": "Nobody needs to be here."}}}
GOOD = {"verdict": "stop", "what_i_see": "A hydrant.", "reason_type": "not_what_the_rule_thought", "reason": "It is a hydrant.", "evidence_frame_ids": ["D1-1"], "settle": "", "action": "no_action", "action_note": ""}
ZOOM = ("zoom", {"frame_id": "D1-1", "x1": 700, "y1": 300, "x2": 900, "y2": 450, "why": "look"})


@pytest.fixture
def world(tmp_path):
    p = tmp_path / "a.jpg"
    Image.new("RGB", (3840, 2160), "green").save(p)
    pics = {f"D1-{i}": {"t": T + dt.timedelta(seconds=(i - 1) * 60), "drone": "D1", "path": p, "H": np.eye(3)} for i in (-2, -1, 0, 1, 2, 3)}   # D1-2 and D1-3 are later than the alert
    alert = {"id": "A1", "frame_id": "D1-1", "raised_at": T, "t_from": T - dt.timedelta(minutes=5), "zone": "green", "x": 1900, "y": 900, "facts": "x", "severity": "warning", "category": "safety", "rule": "person_still"}
    return alert, pics


def play(monkeypatch, world, turns, **change):
    """the fake model answers with these turns: lists of (tool, input), an exception, or None for an answer without a tool"""
    alert, pics, turns = {**world[0], **change}, world[1], list(turns)
    asked = []

    def call(contents, config, purpose, ref="", model=None, **_):
        asked.append((contents, config))
        t = turns.pop(0) if turns else None
        if isinstance(t, Exception):
            raise t
        fc = [types.FunctionCall(id=str(i), name=n, args=a) for i, (n, a) in enumerate(t or [])]
        return O(function_calls=fc, candidates=[O(content=types.Content(role="model", parts=[types.Part(function_call=f) for f in fc]))]), {"paid_price_usd": 0, "stop_reason": "MAX_TOKENS" if t is None else "STOP"}
    monkeypatch.setattr(llm, "call", call)
    r = look.run(alert, pics, SITE, lambda *a: "visible", lambda *a: "history")
    r["asked"] = asked
    return r


def V(**k):
    return ("give_verdict", {**GOOD, **k})


def test_a_proven_stop_is_accepted(monkeypatch, world):
    assert play(monkeypatch, world, [[ZOOM], [V()]])["verdict"] == "stop"


@pytest.mark.parametrize("turns", [[[V()]] * 6, [[ZOOM]] + [[V(evidence_frame_ids=[])]] * 5, [[ZOOM]] + [[V(evidence_frame_ids=["D9-000000"])]] * 5, [[ZOOM]] + [[V(evidence_frame_ids=["D1-2"])]] * 5,
                                   [[ZOOM]] + [[V(reason_type="unexplained")]] * 5, [[ZOOM]] + [[V(verdict="maybe")]] * 5])
def test_a_stop_without_proof_becomes_cant_tell(monkeypatch, world, turns):
    r = play(monkeypatch, world, turns)
    assert r["verdict"] == "cant_tell" and r["overruled"]


def test_a_rejected_stop_may_look_again(monkeypatch, world):
    r = play(monkeypatch, world, [[V()], [ZOOM], [V()]])
    assert r["verdict"] == "stop" and r["rejected"] == ["it did not look closer before stopping"]


def test_a_picture_that_is_not_on_the_map_is_never_stopped(monkeypatch, world):
    world[1]["D1-1"]["H"] = None
    assert play(monkeypatch, world, [[ZOOM]] + [[V()]] * 5)["verdict"] == "cant_tell"


@pytest.mark.parametrize("turns", [[llm.AIOff("daily free limit reached")], [[ZOOM], llm.AIOff("no answer from the model")], [None], [[ZOOM]] * 6])
def test_any_failure_leaves_the_alert_open(monkeypatch, world, turns):
    r = play(monkeypatch, world, turns)
    assert r["verdict"] == "cant_tell" and r["failed"]


def test_urgent_is_never_stopped(monkeypatch, world):
    assert play(monkeypatch, world, [[ZOOM]] + [[V()]] * 5, severity="urgent")["verdict"] == "send"
    assert play(monkeypatch, world, [llm.AIOff("x")], severity="urgent")["verdict"] == "send"


def test_nothing_later_than_the_alert(monkeypatch, world):
    k = look.Look(world[0], world[1], SITE, None, None)
    assert set(k.p) == {"D1--2", "D1--1", "D1-0", "D1-1"}
    text, im = k.same_spot(776, 367, 60)
    assert "D1-0" in text and "D1-2" not in text and im is not None
    assert k.use("zoom", {**ZOOM[1], "frame_id": "D1-2"})[2] and k.use("zoom", {**ZOOM[1], "frame_id": "D1-3"})[2]


def test_bad_tool_input_is_a_friendly_error(world):
    k = look.Look(world[0], world[1], SITE, lambda *a: 1 / 1, None)
    for name, args in (("zoom", {**ZOOM[1], "x2": 1}), ("zoom", {}), ("fly", {}), ("was_visible", {"zone": "moon", "from_time": "1", "to_time": "2"}), ("same_spot", {"x": "a", "y": 1, "minutes_back": 5})):
        text, im, bad = k.use(name, args)
        assert bad and im is None and "Traceback" not in text


@pytest.mark.parametrize("v,out", [(["stop"] * 3, "stop"), (["send", "send", "cant_tell"], "send"), (["stop", "stop", "send"], "cant_tell"), (["send", "send", "stop"], "cant_tell"), (["cant_tell"] * 3, "cant_tell"), (["stop"], "stop"), (["stop", "stop"], "cant_tell")])
def test_three_runs(v, out):
    assert look.decide(v) == out


def test_claude_gets_the_same_check(monkeypatch, world):
    """the translator of eval/claude_check.py: same instructions and tools, results linked to their call, and earlier messages never change"""
    from eval.claude_check import LAST, caller
    alert, pics = world
    turns = [[ZOOM]] * (look.ROUNDS - 1) + [[V()]]
    sent = []

    def create(**k):
        sent.append(k)
        return O(content=[O(type="tool_use", id=f"t{len(sent)}", name=n, input=a) for n, a in turns[len(sent) - 1]], usage=O(input_tokens=1000, output_tokens=100), stop_reason="tool_use")
    monkeypatch.setattr(llm, "call", caller(O(messages=O(create=create))))
    r = look.run(alert, pics, SITE, lambda *a: "visible", lambda *a: "history")
    assert r["verdict"] == "stop" and r["calls"] == look.ROUNDS and r["paid_price_usd"] == round(look.ROUNDS * 0.006, 5)
    assert sent[0]["system"] == look.SYSTEM and [t["name"] for t in sent[0]["tools"]] == [t["name"] for t in look.TOOLS]
    for a, b in zip(sent, sent[1:]):
        assert b["messages"][:len(a["messages"])] == a["messages"]
        assert b["messages"][-1]["content"][0]["tool_use_id"] == b["messages"][-2]["content"][0].id and b["messages"][-1]["content"][0]["content"][1]["type"] == "image"
    assert [m["content"][-1].get("text") == LAST for m in (s["messages"][-1] for s in sent)] == [False] * (look.ROUNDS - 1) + [True]
