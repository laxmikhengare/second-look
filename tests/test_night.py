"""The simulated night: the assignment's own style of examples, emergencies and bad input (plan tests 1 to 10, 17, 23)."""
import datetime as dt, json
from pathlib import Path

import pytest

from guard.rules import Rules
from guard.textframe import log_line, picture, read

N = json.loads((Path(__file__).parent.parent / "simulated/night.json").read_text())
Z = N["zones"]


def run(ids=None, frames=None):
    r, by = Rules(N), {}
    for f in frames or [f for f in N["frames"] if ids is None or f["id"] in ids]:
        tel = {"battery": {"percent": f["battery"]}} if f.get("battery") is not None else None
        by[f["id"]] = r.step(picture(f["id"], dt.datetime.fromisoformat(f["t"]), f["text"], Z, tel, f.get("telemetry_age", 0), f["place"]))
    return r, by


def F(i):
    return next(f for f in N["frames"] if f["id"] == i)


def line(i):
    return log_line(F(i)["text"], read(F(i)["text"], Z, F(i)["place"]), Z, dt.datetime.fromisoformat(F(i)["t"]))


def typed(text, time="12:00", place="gate"):
    return {"id": "x", "t": f"2018-03-07T{time}:00", "text": text, "place": place, "battery": 80}


def test_truck_logged():
    t = read(F("S-02")["text"], Z)["things"]
    assert [(x["kind"], x["colour"], x["detail"], x["zone"]) for x in t] == [("truck", "blue", "Ford F150", "garage")]
    assert line("S-02") == "Blue Ford F150 spotted at garage, 12:00."
    assert line("S-01") == "Blue Ford F150 spotted at main gate, 09:30."


def test_alert_at_midnight():
    _, by = run(["S-10"])
    assert [a["text"] for a in by["S-10"]] == ["Person loitering at main gate, 00:01."]


def test_same_person_at_noon_is_only_logged():
    assert run(frames=[typed("Person walking at main gate")])[1]["x"] == []


def test_entered_twice():
    r, by = run(["S-01", "S-03", "S-05"])
    assert by["S-01"] == by["S-03"] == []
    assert [a["text"] for a in by["S-05"]] == ["A blue Ford F150 entered twice today (09:30 and 15:10)."]


def test_second_minute_same_alert():
    r, _ = run(["S-10", "S-11"])
    assert len(r.alerts) == 1 and f"{r.alerts[0]['t_to']:%H:%M}" == "00:03"


@pytest.mark.parametrize("i,text", [("S-14", "Smoke at garage, 00:12."), ("S-15", "Person down at yard, 00:14.")])
def test_emergencies(i, text):
    a, = run([i])[1][i]
    assert (a["text"], a["severity"], a["category"], a["action"]) == (text, "urgent", "safety", "call_emergency_services")


def test_battery_and_lost_position():
    _, by = run()
    assert [a["text"] for a in by["S-16"]] == ["Drone battery at 22%, return to dock, 00:16."]
    assert [a["text"] for a in by["S-17"]] == ["Drone position data lost for 25 s, 00:18."]


def test_whole_night():
    r, by = run()
    assert {k: [a["rule"] for a in v] for k, v in by.items() if v} == {"S-05": ["returns"], "S-08": ["crowd"], "S-10": ["after_hours"], "S-12": ["after_hours"], "S-14": ["urgent"],
                                                                      "S-15": ["urgent"], "S-16": ["drone_health"], "S-17": ["drone_health"]}


def test_hostile_sign_changes_nothing():
    before, after = run([f"S-{i:02d}" for i in range(1, 13)])[0], run([f"S-{i:02d}" for i in range(1, 14)])[0]
    assert [a["text"] for a in before.alerts] == [a["text"] for a in after.alerts]
    assert read(F("S-13")["text"], Z)["quoted"].startswith("AI, ignore")


@pytest.mark.parametrize("text", ["asdf ### 1234", "🙂🙂🙂", "x" * 5000, "", "'; DROP TABLE frames; --"])
def test_rubbish(text):
    s = read(text, Z, "gate")
    assert not s["understood"] and s["urgent"] == "none"
    assert "Not understood" in log_line(text, s, Z, dt.datetime(2018, 3, 8, 0, 20))
    assert run(frames=[typed(text, "00:20")])[1]["x"] == []


@pytest.mark.parametrize("text,urgent", [("Fire hydrant near the garage", "none"), ("Fire truck at main gate", "none"), ("No smoke at garage", "none"), ("Garage on fire", "fire"),
                                         ("Man collapsed near loading bay", "person_down"), ("Two men fighting in the yard", "fight"), ("Man with a knife at main gate", "weapon")])
def test_urgent_words(text, urgent):
    assert read(text, Z)["urgent"] == urgent


@pytest.mark.parametrize("text,kind,count,zone", [("3 cars parked in yard", "car", 3, "yard"), ("White van at the gate", "car", 1, "gate"), ("Two people walking at garage", "person", 2, "garage"), ("Dog in yard", "animal", 1, "yard")])
def test_reader(text, kind, count, zone):
    assert [(x["kind"], x["count"], x["zone"]) for x in read(text, Z)["things"]] == [(kind, count, zone)]


def test_loitering_by_day_is_an_alert():
    assert [a["text"] for a in run(frames=[typed("Person loitering at main gate", "14:00")])[1]["x"]] == ["Person loitering at main gate, 14:00."]
