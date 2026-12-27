"""Timing rules on made-up observations: a picture every 8 seconds (plan tests 8, 11, 12, 13)."""
import datetime as dt

from guard.rules import Rules

SITE = {"zones": {"layby": {"name": "Bus pull-in", "people_min": 3, "vehicle_min": 10}, "entrance": {"name": "Loop", "people_min": 5, "vehicle_min": 5}}, "must_watch": ["entrance"]}
T0 = dt.datetime(2018, 3, 7, 10, 0)


def person(x=100, y=100, zone="layby", kind="person"):
    return {"kind": kind, "count": 1, "zone": zone, "site_x": x, "site_y": y, "x": x, "y": y}


def pic(s, things=(), drone="D1", ok=True, **k):
    return {"frame_id": f"{drone}-{s}", "t": T0 + dt.timedelta(seconds=s), "drone": drone, "mode": "real", "usable": True, "telemetry": None, "things": list(things),
            "watch": {z: {"people": ok, "vehicles": ok} for z in SITE["zones"]}, **k}


def walkers(s):
    """people in the zone who move, so nobody stands on one spot"""
    return [person(100 + (s * 7) % 400, 100)]


def run(pics):
    r = Rules(SITE)
    for p in pics:
        r.step(p)
    r.finish()
    return r


def stays(r, rule="people_stay"):
    return [(a["raised_at"] - T0).total_seconds() for a in r.alerts if a["rule"] == rule]


def test_fires_at_the_limit_and_again_after_ten_minutes():
    assert stays(run([pic(s, walkers(s)) for s in range(0, 14 * 60, 8)])) == [184, 784]          # first picture past 180 s, then 600 s later


def test_not_before_the_limit():
    assert stays(run([pic(s, walkers(s)) for s in range(0, 180, 8)])) == []


def test_leaving_and_coming_back_is_a_new_alert():
    there = lambda s: s < 200 or s >= 500
    assert stays(run([pic(s, walkers(s) if there(s) else []) for s in range(0, 800, 8)])) == [184, 688]


def test_not_watchable_is_not_gone():
    r = run([pic(s, walkers(s) if not 80 <= s < 160 else [], ok=not 80 <= s < 160) for s in range(0, 200, 8)])
    assert stays(r) == [184]


def test_a_sighting_beats_the_other_drones_empty_picture():
    pics = sorted([pic(s, walkers(s), "D2") for s in range(0, 200, 8)] + [pic(s + 3, [], "D1") for s in range(0, 200, 8)], key=lambda p: p["t"])
    assert stays(run(pics)) == [184]


def test_somebody_not_moving():
    r = run([pic(s, [person(100 + s % 3, 100)]) for s in range(0, 400, 8)])
    assert stays(r, "person_still") == [304]


def test_vehicle_seen_by_both_drones_is_one_alert():
    car = lambda d: [person(1000 + (90 if d == "D2" else 0), 500, "entrance", "truck")]
    pics = sorted([pic(s, car("D1"), "D1") for s in range(0, 600, 8)] + [pic(s + 3, car("D2"), "D2") for s in range(0, 600, 8)], key=lambda p: p["t"])
    assert len(stays(run(pics), "vehicle_stays")) == 1


def test_no_looking_ahead():
    """cut the day at the moment of the alert: the same alert must come out"""
    day = [pic(s, walkers(s)) for s in range(0, 840, 8)]
    full = run(day).alerts
    for a in full:
        again = run([p for p in day if p["t"] <= a["raised_at"]]).alerts[-1]
        assert {k: v for k, v in again.items() if k != "t_to"} == {k: v for k, v in a.items() if k != "t_to"}


def test_smoke_in_real_pictures_needs_two_of_three():
    one = run([pic(0, described=True, urgent="smoke"), pic(8, described=True, urgent="none"), pic(16, described=True, urgent="none")])
    assert one.alerts == [] and one.notes[0]["text"] == "Smoke mentioned once, unconfirmed."
    two = run([pic(0, described=True, urgent="smoke"), pic(8, described=True, urgent="none"), pic(16, described=True, urgent="smoke")])
    assert [(a["severity"], a["action"]) for a in two.alerts] == [("urgent", "call_emergency_services")]


def test_not_watched_is_raised_by_the_clock():
    r = run([pic(0), pic(8), pic(3600)])
    a, = [a for a in r.alerts if a["rule"] == "not_watched"]
    assert (a["raised_at"] - T0).total_seconds() == 608 and a["frame_id"] == "D1-8"


def test_crowd_needs_two_pictures():
    many = [person(i * 30, 0) for i in range(12)]
    assert stays(run([pic(0, many)]), "crowd") == [] and stays(run([pic(0, many), pic(8, many)]), "crowd") == [8]


def test_nothing_is_still_there_after_hours_without_a_drone():
    import datetime as dt
    from pipeline import run_rules
    site = {"zones": {"lawn": {"name": "lawn", "vehicle_min": 3, "people_min": 3}}}
    t0 = dt.datetime(2018, 3, 7, 11, 0)
    pic = lambda i, t: {"frame_id": f"D1-{i}", "t": t, "drone": "D1", "mode": "real", "usable": True, "telemetry": None, "telemetry_age": 0, "described": False, "urgent": "none", "watch": {"lawn": {"people": True, "vehicles": True}},
                        "things": [{"kind": "truck", "count": 1, "zone": "lawn", "site_x": 100, "site_y": 100, "x": 1, "y": 1, "colour": None, "detail": None, "doing": None}]}
    pics = [pic(i, t0 + dt.timedelta(seconds=8 * i)) for i in range(40)]
    pics += [pic(100 + i, t0 + dt.timedelta(hours=6, seconds=8 * i)) for i in range(40)]
    texts = [a["text"] for a in run_rules.run(site, pics).alerts if a["rule"] == "vehicle_stays"]
    assert texts == ["Vehicle stopped at lawn, 11:03. There since at least 11:00.", "Vehicle stopped at lawn, 17:03. There since 17:00."]
