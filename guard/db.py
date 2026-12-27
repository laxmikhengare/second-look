"""The index: open it, search it, count things, and answer 'could we see it?'. Every number people read comes from here, never from the AI."""
import datetime as dt
import re, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIND = "COALESCE(s.described_kind, s.kind)"                            # what it really is, if a description said so


def connect(path=ROOT / "data/guard.db", write=False):
    c = sqlite3.connect(path) if write else sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def match(q, joiner=" "):
    """user words, quoted one by one, so odd characters cannot break or abuse the search"""
    return joiner.join('"%s"' % w for w in re.findall(r"\w+", q))


def _where(mode, kind=None, zone=None, from_time=None, to_time=None, colour=None):
    w, a = ["f.mode = ?"], [mode]
    for sql, v in ((f"{KIND} = ?", kind), ("s.zone = ?", zone), ("s.colour LIKE ?", f"%{colour}%" if colour else None)):
        if v:
            w.append(sql)
            a.append(v)
    if from_time:
        w.append("substr(f.t, 12, 8) >= ?")
        a.append(from_time if len(from_time) > 5 else from_time + ":00")
    if to_time:
        w.append("substr(f.t, 12, 8) <= ?")
        a.append(to_time if len(to_time) > 5 else to_time + ":59")
    return w, a


def search(c, mode="real", words=None, kind=None, colour=None, zone=None, from_time=None, to_time=None, limit=12):
    """-> (total number of pictures, first rows in time order)"""
    w, a = _where(mode, kind, zone, from_time, to_time, colour)
    base = "FROM frames f " + ("JOIN sightings s ON s.frame_id = f.id " if kind or colour or zone else "")
    if words is not None:
        for joiner in (" ", " OR "):                                  # every word must be there; if nothing is found, any word
            q = match(words, joiner)
            if not q:
                return 0, []
            ww, aa = w + ["f.id IN (SELECT frame_id FROM frames_fts WHERE words MATCH ?)"], a + [q]
            n = c.execute(f"SELECT count(DISTINCT f.id) {base} WHERE {' AND '.join(ww)}", aa).fetchone()[0]
            if n:
                break
    else:
        ww, aa = w, a
        n = c.execute(f"SELECT count(DISTINCT f.id) {base} WHERE {' AND '.join(ww)}", aa).fetchone()[0]
    rows = c.execute(f"SELECT DISTINCT f.id, f.t, f.drone, f.summary, f.image {base} WHERE {' AND '.join(ww)} ORDER BY f.t, f.id LIMIT ?", aa + [limit]).fetchall()
    return n, [dict(r) for r in rows]


def count(c, mode, kind, zone=None, from_time=None, to_time=None):
    """in how many pictures, the most at once and where, first and last. Never a sum over pictures: one parked car is in hundreds of them."""
    w, a = _where(mode, kind, zone, from_time, to_time)
    rows = c.execute(f"SELECT f.id, f.t, count(*) n FROM frames f JOIN sightings s ON s.frame_id = f.id WHERE {' AND '.join(w)} GROUP BY f.id ORDER BY f.t", a).fetchall()
    if not rows:
        return {"pictures": 0, "most_at_once": 0}
    top = max(rows, key=lambda r: r["n"])
    return {"pictures": len(rows), "most_at_once": top["n"], "most_at_once_in": top["id"], "first": rows[0]["t"][11:19], "first_id": rows[0]["id"], "last": rows[-1]["t"][11:19], "last_id": rows[-1]["id"]}


def watched(c, zone, from_time, to_time, mode="real", day="2018-03-07", kind="people", until=None, longest_gap=60):
    """when could this place really be watched between two times? -> {"pictures", "gaps": [(from, to)], "complete", "text"}"""
    a, b = (dt.datetime.fromisoformat(f"{day}T{t if len(t) > 5 else t + s}") for t, s in ((from_time, ":00"), (to_time, ":59" if from_time == to_time else ":00")))
    if until and a > until:
        return {"pictures": 0, "gaps": [], "complete": False, "text": f"That time is later than this alert ({until:%H:%M:%S}). Ask about earlier times."}
    b = min(b, until) if until else b
    if b < a:
        raise ValueError("to_time is before from_time")
    col = "people_ok" if kind == "people" else "vehicles_ok"
    rows = c.execute(f"SELECT f.t, f.drone FROM frames f JOIN visible v ON v.frame_id = f.id WHERE f.mode = ? AND v.zone = ? AND v.{col} = 1 AND f.t >= ? AND f.t <= ? ORDER BY f.t",
                     (mode, zone, (a - dt.timedelta(seconds=longest_gap)).isoformat(), (b + dt.timedelta(seconds=0 if until and b >= until else longest_gap)).isoformat())).fetchall()
    ts = [dt.datetime.fromisoformat(r["t"]) for r in rows]
    inside = [t for t in ts if a <= t <= b]
    marks = [max([t for t in ts if t <= a], default=a - dt.timedelta(days=1))] + inside + [min([t for t in ts if t >= b], default=b if until and b >= until else b + dt.timedelta(days=1))]
    gaps = [(max(x, a), min(y, b)) for x, y in zip(marks, marks[1:]) if (y - x).total_seconds() > longest_gap]
    # name the real edges of a gap, not only the asked window: it tells people when watching stopped and began again
    named = []
    for x, y in gaps:
        p = c.execute(f"SELECT max(f.t) FROM frames f JOIN visible v ON v.frame_id = f.id WHERE f.mode = ? AND v.zone = ? AND v.{col} = 1 AND f.t <= ?", (mode, zone, x.isoformat())).fetchone()[0]
        n = None if until else c.execute(f"SELECT min(f.t) FROM frames f JOIN visible v ON v.frame_id = f.id WHERE f.mode = ? AND v.zone = ? AND v.{col} = 1 AND f.t >= ?", (mode, zone, y.isoformat())).fetchone()[0]
        named.append((p[11:19] if p else None, n[11:19] if n else None))
    drones = sorted({r["drone"] for r, t in zip(rows, ts) if a <= t <= b})
    text = f"{len(inside)} pictures between {a:%H:%M:%S} and {b:%H:%M:%S} show this place well enough to judge {kind}" + (f" (drones {', '.join(drones)})." if drones else ".")
    text += " No gap over %d seconds." % longest_gap if not named else " Not watched: " + "; ".join(f"{p or 'start of the day'} to {n or 'now' if until else n or 'end of the day'}" for p, n in named) + "."
    return {"pictures": len(inside), "gaps": named, "complete": not gaps and bool(ts), "text": text}


def history(c, zone, minutes, until, mode="real", rows_max=30):
    """people and vehicles per picture in one place, as text for the second look; nothing later than `until`"""
    rows = c.execute(f"""SELECT f.id, f.t, sum({KIND} = 'person') p, sum({KIND} IN ('car','truck','bus')) v FROM frames f JOIN visible w ON w.frame_id = f.id AND w.zone = ? AND w.vehicles_ok = 1
        LEFT JOIN sightings s ON s.frame_id = f.id AND s.zone = w.zone WHERE f.mode = ? AND f.t <= ? AND f.t >= ? GROUP BY f.id ORDER BY f.t""",
                     (zone, mode, until.isoformat(), (until - dt.timedelta(minutes=minutes)).isoformat())).fetchall()
    if not rows:
        return "No picture shows this place in that time."
    step = max(1, -(-len(rows) // rows_max))
    return f"{len(rows)} pictures, every {step}. shown (detector counts, it makes mistakes):\n" + "\n".join(f"{r['id']} {r['t'][11:19]}: {r['p'] or 0} people, {r['v'] or 0} vehicles" for r in rows[::step])
