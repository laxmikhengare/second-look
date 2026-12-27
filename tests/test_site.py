"""The website's data and search: nothing private or unreleased, every verdict has its proof, and odd input is harmless."""
import json, sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data/site.db").exists(), reason="run python -m pipeline.build_site morning first")
import app as site

web = TestClient(site.app)


@pytest.fixture(scope="module")
def day():
    return json.loads((ROOT / "public/data/day.json").read_text())


def ask(**p):
    r = web.get("/api/search", params=p)
    return r.status_code, r.json()


def test_evening_is_hidden_until_the_ai_is_frozen(day):
    if day["released"] == "all":
        pytest.skip("released on purpose after the test")
    c = sqlite3.connect(ROOT / "data/site.db")
    noon = "2018-03-07T12:00"
    assert c.execute("SELECT count(*) FROM frames WHERE mode='real' AND t >= ?", (noon,)).fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM alerts WHERE mode='real' AND raised_at >= ?", (noon,)).fetchone()[0] == 0
    for t in ("sightings", "visible", "frames_fts"):
        assert c.execute(f"SELECT count(*) FROM {t} WHERE frame_id NOT IN (SELECT id FROM frames)").fetchone()[0] == 0
    assert all(f["t"] < "12" for f in day["frames"]) and all(a["at"] < "12" for a in day["alerts"])
    assert not [p for p in (ROOT / "public/frames").iterdir() if p.name[3:5] >= "12"]


def test_every_judged_alert_has_reason_and_trail(day):
    ids = {f["id"] for f in day["frames"]}
    judged = [a for a in day["alerts"] if a["group"] == "judged"]
    assert len(judged) == (21 if day["released"] == "morning" else 39)
    for a in judged:
        assert a["frame"] in ids and a["reason"] and (len(a["runs"]) == 3 or a["unfinished"] and a["status"] == "cant_tell") and set(a["evidence"]) <= ids
        if a["status"] == "stop":
            assert [r["verdict"] for r in a["runs"]] == ["stop"] * 3 and a["steps"] and a["evidence"]
        for s in a["steps"]:
            assert not s["img"] or (ROOT / "public" / s["img"]).exists()


def test_all_pictures_exist(day):
    assert all((ROOT / f"public/frames/{f['id']}.avif").exists() for f in day["frames"])


def test_search_by_word_object_place_time():
    s, r = ask(q="yellow vests")
    assert s == 200 and r["total"] > 0 and all(x["img"] for x in r["rows"])
    s, r = ask(kind="truck", zone="entrance", **{"from": "10:45", "to": "10:50"})
    assert s == 200 and r["total"] > 0 and all("10:45" <= x["t"][:5] <= "10:50" for x in r["rows"])
    assert ask(q="yellow vests", **{"from": "14:00", "to": "15:00"})[1]["total"] == 0
    assert ask(kind="car", **{"from": "11:23", "to": "16:55"})[1]["total"] == 0


def test_simulated_day_is_separate():
    s, r = ask(mode="simulated", kind="truck")
    assert r["total"] >= 4 and all(x["id"].startswith("S-") for x in r["rows"])


@pytest.mark.parametrize("q", ['"', "' OR 1=1 --", "😀", "NEAR(a b)", "* AND", "<script>alert(1)</script>", "   "])
def test_odd_words_do_not_break_the_search(q):
    assert ask(q=q)[0] == 200


@pytest.mark.parametrize("p", [{"from": "25:00"}, {"to": "now"}, {"q": "x" * 101}, {"limit": 5000}, {"mode": "all"}, {"colour": "%"}])
def test_wrong_input_gets_a_plain_sentence(p):
    s, r = ask(**p)
    assert s == 422 and r["error"].startswith("Please check")


def test_health_says_nothing_secret():
    r = web.get("/api/health").json()
    assert r["ok"] and set(r) == {"ok", "ai", "frames", "search"}


def test_no_key_or_private_text_in_public():
    for p in (ROOT / "public").rglob("*"):
        if p.suffix in (".html", ".js", ".css", ".json", ".svg"):
            t = p.read_text()
            assert "AQ." not in t and "AIza" not in t and "FlytBase" not in t and "/Users/" not in t, p


def test_accuracy_page_uses_the_measured_numbers(day):
    r = json.loads((ROOT / "public/data/results.json").read_text())
    if day["released"] == "morning":
        assert r is None
        return
    m = json.loads((ROOT / "eval/results.json").read_text())
    assert all(r[h]["counted"] == m[h]["counted"] and r[h]["complete"] == m[h]["complete"] for h in m)


def test_strips_exist(day):
    for a in day["alerts"]:
        assert len(a["strip"]) <= 24 and all((ROOT / f"public/crops/{a['id']}/s_{i}.avif").exists() for i in a["strip"])
