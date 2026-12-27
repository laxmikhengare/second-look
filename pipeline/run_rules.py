"""Step P8: walk through the day in time order, as if live, and store alerts and stays in the index. Also stores the simulated night.
usage: python -m pipeline.run_rules morning|evening|all [--print]     (the evening stays closed until the rules are frozen)"""
import collections, datetime as dt, json, shutil, sys
from pathlib import Path

from guard import db, textframe
from guard.rules import LOST_SECONDS, Rules

ROOT = Path(__file__).resolve().parent.parent


def pictures(c, day="all"):
    """real pictures from the index as the rules engine wants them, in time order"""
    watch, things = collections.defaultdict(dict), collections.defaultdict(list)
    for r in c.execute("SELECT * FROM visible"):
        watch[r["frame_id"]][r["zone"]] = {"people": bool(r["people_ok"]), "vehicles": bool(r["vehicles_ok"])}
    for s in c.execute("SELECT * FROM sightings WHERE source = 'detector'"):
        things[s["frame_id"]].append({"kind": s["kind"], "count": 1, "zone": s["zone"], "site_x": s["site_x"], "site_y": s["site_y"], "x": (s["x1"] + s["x2"]) / 2, "y": (s["y1"] + s["y2"]) / 2,
                                      "colour": None, "detail": None, "doing": None})   # the rules use only what the detector measured
    out = []
    for f in c.execute("SELECT * FROM frames WHERE mode = 'real' ORDER BY t, id"):
        if day != "all" and (f["t"][11:13] < "12") != (day == "morning"):
            continue
        p = ROOT / f"work/describe/{f['id']}.json"
        d = json.loads(p.read_text()) if p.exists() else None
        out.append({"frame_id": f["id"], "t": dt.datetime.fromisoformat(f["t"]), "drone": f["drone"], "mode": "real", "usable": bool(f["usable"]), "telemetry": json.loads(f["telemetry"]),
                    "telemetry_age": 0, "watch": watch[f["id"]], "things": things[f["id"]], "described": d is not None, "urgent": d["urgent"] if d else "none"})
    return out


def run(site, pics):
    r, last = Rules(site), None
    for p in pics:
        if last and (p["t"] - last).total_seconds() > LOST_SECONDS:
            r._sweep(p["t"])                                      # nobody flew for a while: nothing may count as "still there" across that gap
        r.step(p)
        last = p["t"]
    r.finish()
    return r


def store(c, r, mode):
    row = {}
    for s in r.stays:
        if s["zone"] in ("lot_low", "lot_up", "bus") and s["kind"] != "person":
            continue
        cur = c.execute("INSERT INTO stays(mode,kind,zone,t_from,t_to,site_x,site_y,people_median,frames_seen,frames_covered) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (mode, s["kind"], s["zone"], s["t_from"].isoformat(timespec="seconds"), s["t_to"].isoformat(timespec="seconds"), *s["spot"], s["people_median"], s["frames_seen"], s["frames_covered"]))
        row[id(s["stay"])] = cur.lastrowid
        if s["stay"].alert:
            row[s["stay"].alert["id"]] = cur.lastrowid
    for a in r.alerts:
        judged = mode == "real" and a["category"] != "drone" and a["severity"] != "info"
        c.execute("INSERT INTO alerts(id,mode,rule,category,severity,zone,raised_at,t_from,t_to,text,frame_id,stay_id,x,y,status,action,runs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (a["id"], mode, a["rule"], a["category"], a["severity"], a["zone"], *(a[k].isoformat(timespec="seconds") for k in ("raised_at", "t_from", "t_to")), a["text"], a["frame_id"], row.get(a["id"]),
                   a["x"], a["y"], "checking" if judged else "send", a["action"], json.dumps({k: a[k] for k in ("seen", "watchable", "usual", "since_start", "again", "previous")})))


def night(c):
    """the simulated night goes through the same engine and into the same index"""
    n = json.loads((ROOT / "simulated/night.json").read_text())
    r = Rules(n)
    for f in n["frames"]:
        t = dt.datetime.fromisoformat(f["t"])
        tel = None if f["battery"] is None else {"t": f["t"], "device": "S1", "simulated": True, "location": n["zones"][f["place"]]["name"], "global_position": {"height": f["height_m"]}, "battery": {"percent": f["battery"]}}
        seen = textframe.read(f["text"], n["zones"], f["place"])
        c.execute("INSERT INTO frames VALUES (?,?,?,?,?,?,NULL,NULL,1,?,'typed',?)", (f["id"], "simulated", "S1", None, None, f["t"], textframe.log_line(f["text"], seen, n["zones"], t), json.dumps(tel)))
        for x in seen["things"]:
            c.execute("INSERT INTO sightings(frame_id,kind,zone,colour,detail,doing,source) VALUES (?,?,?,?,?,?,'typed')", (f["id"], x["kind"], x["zone"], x["colour"], x["detail"], x["doing"]))
        w = [f["text"]] + [v for x in seen["things"] for v in (x["kind"], n["zones"].get(x["zone"], {}).get("name"), x["colour"], x["detail"], x["doing"]) if v]
        c.execute("INSERT INTO frames_fts VALUES (?,?)", (f["id"], " ".join(w)))
        c.execute("INSERT INTO visible VALUES (?,?,1,NULL,1,1)", (f["id"], f["place"]))
        r.step(textframe.picture(f["id"], t, f["text"], n["zones"], tel, f.get("telemetry_age", 0), f["place"], seen))
    r.finish()
    store(c, r, "simulated")
    return r


def main(day):
    src, tmp = ROOT / "data/guard.db", ROOT / "data/guard.rules"
    shutil.copy(src, tmp)                                         # others may be reading the index: change a copy, then swap
    c = db.connect(tmp, write=True)
    c.executescript("""DELETE FROM steps; DELETE FROM alerts; DELETE FROM stays; DELETE FROM frames_fts WHERE frame_id LIKE 'S-%'; DELETE FROM sightings WHERE frame_id LIKE 'S-%';
                       DELETE FROM visible WHERE frame_id LIKE 'S-%'; DELETE FROM frames WHERE mode = 'simulated';""")
    r = run(json.loads((ROOT / "site.json").read_text()), pictures(c, day))
    store(c, r, "real")
    night(c)
    c.commit()
    c.close()
    tmp.replace(src)
    return r


if __name__ == "__main__":
    r = main(sys.argv[1])
    print(len(r.alerts), "alerts;", dict(collections.Counter(a["rule"] for a in r.alerts)), "; notes", len(r.notes))
    if "--print" in sys.argv:
        for a in r.alerts:
            print(a["id"], a["raised_at"].strftime("%H:%M:%S"), a["frame_id"], a["rule"], "|", a["text"], f"| seen {a['seen']}/{a['watchable']} usual {a['usual']}")
