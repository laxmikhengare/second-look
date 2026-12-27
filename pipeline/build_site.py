"""Step P10: everything the website shows. Writes public/frames, public/crops, public/data and data/site.db (the copy the server searches).
usage: python -m pipeline.build_site morning|all        'all' is refused until the tag ai-frozen exists, so no evening result can slip out early"""
import json, shutil, sqlite3, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from guard import db
from pipeline import run_looks
from pipeline.ground import to_picture, to_site

ROOT = Path(__file__).resolve().parent.parent
PUB, NOON = ROOT / "public", "2018-03-07T12:00:00"
KINDS = ["person", "car", "truck", "bus"]


def avif(job):
    src, dst, size = job
    dst = Path(dst)
    if not dst.exists() or dst.stat().st_mtime < Path(src).stat().st_mtime:
        dst.parent.mkdir(parents=True, exist_ok=True)
        im = Image.open(src).convert("RGB")
        im = im.resize(size, Image.LANCZOS) if size else im
        tmp = dst.with_suffix(".tmp")
        im.save(tmp, "AVIF", quality=45, speed=7)
        tmp.replace(dst)


def strip(job):
    """one full-size cut-out of a spot, for 'this spot through the day'"""
    src, dst, x, y = job
    dst = Path(dst)
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        im = Image.open(src).convert("RGB")
        x0, y0 = min(max(x - 200, 0), im.width - 400), min(max(y - 150, 0), im.height - 300)
        im.crop((int(x0), int(y0), int(x0) + 400, int(y0) + 300)).save(dst, "AVIF", quality=45, speed=7)


def spread(ok, n):
    """n of the pictures, evenly over the time in which there are any"""
    if len(ok) <= n:
        return ok
    return [ok[i] for i in sorted({round(i) for i in np.linspace(0, len(ok) - 1, n)})]


def told(a, runs, status):
    """one judged alert as the page shows it: the trail of the first run that gave the final verdict"""
    r = next((r for r in runs if r["verdict"] == status), runs[0])
    return r, {"what_i_see": r.get("what_i_see"), "reason": r.get("reason") or r.get("failed"), "settle": r.get("settle") or None,
               "action": r.get("action") if status == "send" else None, "action_note": (r.get("action_note") or None) if status == "send" else None,
               "evidence": r.get("evidence_frame_ids") or [], "runs": [{"verdict": x["verdict"], "reason": x.get("reason") or x.get("failed")} for x in runs],
               "seconds": round(sum(x["seconds"] for x in runs)), "paid_price_usd": round(sum(x["paid_price_usd"] for x in runs), 4)}


def main(part):
    t0, site = time.time(), json.loads((ROOT / "site.json").read_text())
    if part == "all" and not subprocess.run(["git", "tag", "-l", "ai-frozen"], cwd=ROOT, capture_output=True, text=True).stdout.strip():
        sys.exit("The evening stays hidden until the tag ai-frozen exists.")

    # the server's own copy of the index: without the evening until it is released, with the verdicts and trails
    tmp = ROOT / "data/site.tmp"
    shutil.copy(ROOT / "data/guard.db", tmp)
    c = db.connect(tmp, write=True)
    c.execute("PRAGMA foreign_keys = OFF")
    if part == "morning":
        gone = "(SELECT id FROM frames WHERE mode = 'real' AND t >= '%s')" % NOON
        for t in ("sightings", "visible"):
            c.execute(f"DELETE FROM {t} WHERE frame_id IN {gone}")
        c.execute(f"DELETE FROM frames_fts WHERE frame_id IN {gone}")
        c.execute("DELETE FROM alerts WHERE mode = 'real' AND raised_at >= ?", (NOON,))
        c.execute("DELETE FROM stays WHERE mode = 'real' AND t_from >= ?", (NOON,))
        c.execute("DELETE FROM frames WHERE mode = 'real' AND t >= ?", (NOON,))

    jobs, looks, spots, cuts, strips = [], {}, [], [], {}
    for half in ("morning", "evening") if part == "all" else ("morning",):
        for a, runs, status in run_looks.results(half, site):
            if a["near"]:                                       # near alerts exist only for the measurement
                continue
            if not runs:
                sys.exit(f"{a['id']} has no runs. Finish run_looks first.")
            hit = c.execute("SELECT id FROM alerts WHERE mode='real' AND rule=? AND frame_id=? AND zone=? AND abs(x-?) < 1", (a["rule"], a["frame_id"], a["zone"], a["x"])).fetchall()
            if len(hit) != 1:
                sys.exit(f"{half} {a['id']} fits {len(hit)} alerts of the index. Run run_rules all and cases again.")
            r, v = told(a, runs, status)
            alert_id = hit[0]["id"]                             # the evening cases were numbered in their own run
            v["steps"] = []
            v["unfinished"] = len(runs) < 3                      # a missing run is not a yes: it stays "can't tell"
            spots.append((alert_id, a["frame_id"], a["x"], a["y"]))
            for s in r["steps"]:
                img = None
                if s["picture"]:
                    img = f"crops/{alert_id}/{s['picture'][:-4]}.avif"
                    jobs.append((run_looks.folder(half, a) / s["picture"], PUB / img, None))
                v["steps"].append({"tool": s["tool"], "input": s["input"], "result": s["result"], "error": s["error"], "img": img})
                c.execute("INSERT INTO steps VALUES (?,?,?,?,?,?,?)", (alert_id, runs.index(r) + 1, s["n"], s["tool"], json.dumps(s["input"]), s["result"], img))
            looks[alert_id] = {"status": status, **v}
            c.execute("UPDATE alerts SET text=?, status=?, what_i_see=?, reason=?, settle=?, action=?, action_note=?, seconds=?, cost_usd=0, runs=? WHERE id=?",
                          (a["text"], status, v["what_i_see"], v["reason"], v["settle"], v["action"], v["action_note"], v["seconds"], json.dumps(v["runs"]), alert_id))
    left = c.execute("SELECT count(*) FROM alerts WHERE status = 'checking'").fetchone()[0]
    if left:
        sys.exit(f"{left} alerts have no verdict yet.")
    c.commit()
    c.execute("VACUUM")

    def alert(r):
        kind = "note" if r["category"] == "drone" or r["severity"] == "info" else "judged"
        out = {k: r[k] for k in ("id", "rule", "severity", "category", "zone", "text", "status", "action", "action_note")}
        out |= {"group": kind, "frame": r["frame_id"], "at": r["raised_at"][11:19], "from": r["t_from"][11:19], "to": r["t_to"][11:19], "x": r["x"], "y": r["y"]}
        return out | looks.get(r["id"], {})

    alerts = {m: [alert(r) for r in c.execute("SELECT * FROM alerts WHERE mode = ? ORDER BY raised_at, id", (m,))] for m in ("real", "simulated")}
    frames, boxes, flights = [], {}, {}
    sight = {}
    for s in c.execute("SELECT frame_id, kind, zone, x1, y1, x2, y2 FROM sightings WHERE source = 'detector'"):
        sight.setdefault(s["frame_id"], []).append([round(s["x1"]), round(s["y1"]), round(s["x2"]), round(s["y2"]), KINDS.index(s["kind"]) if s["kind"] in KINDS else 1])
    for f in c.execute("SELECT * FROM frames WHERE mode = 'real' ORDER BY t, id"):
        tel, H = json.loads(f["telemetry"] or "null"), json.loads(f["H"]) if f["H"] else None
        frames.append({"id": f["id"], "t": f["t"][11:19], "drone": f["drone"], "clip": f["clip"], "H": [float(f"{v / H[2][2]:.7g}") for row in H for v in row] if H else None,
                       "summary": f["summary"], "by": f["described_by"], "tel": [round(tel["global_position"]["height"]), tel["battery"]["percent"]] if tel else None})
        boxes.setdefault(f["clip"], {})[f["id"]] = sight.get(f["id"], [])
        fl = flights.setdefault(f["clip"], {"clip": f["clip"], "drone": f["drone"], "from": f["t"][11:19]})
        fl["to"] = f["t"][11:19]
        jobs.append((ROOT / f"work/frames/{f['clip']}/{f['frame_no']:06d}.jpg", PUB / f["image"], (1280, 720)))
    placed = [(f["id"], f["t"][11:19], f["drone"], np.array(json.loads(f["H"])), ROOT / f"work/frames/{f['clip']}/{f['frame_no']:06d}.jpg")
              for f in c.execute("SELECT * FROM frames WHERE mode = 'real' AND H IS NOT NULL ORDER BY t, id")]
    H_of = {p[0]: p[3] for p in placed}
    for i, fid, x, y in spots:
        g, ok = to_site(H_of[fid], [(x, y)]), []
        for pid, t, drone, H, path in placed:
            q = to_picture(H, g)[0]
            if 100 <= q[0] < 3740 and 80 <= q[1] < 2080:
                ok.append((pid, path, float(q[0]), float(q[1])))
        early, late = [o for o in ok if o[0][3:5] < "12"], [o for o in ok if o[0][3:5] >= "12"]
        pick = spread(early, 12) + spread(late, 12) if early and late else spread(ok, 24)
        strips[i] = [pid for pid, *_ in pick]
        cuts += [(path, PUB / f"crops/{i}/s_{pid}.avif", x_, y_) for pid, path, x_, y_ in pick]
    names = {k: z["name"] for k, z in site["zones"].items()}
    trucks = []
    for s in c.execute("SELECT * FROM stays WHERE mode = 'real' AND kind = 'truck' ORDER BY t_from, id").fetchall():
        f = c.execute("""SELECT f.id FROM frames f JOIN sightings s ON s.frame_id = f.id WHERE f.mode = 'real' AND f.t >= ? AND f.t <= ? AND s.zone = ? AND COALESCE(s.described_kind, s.kind) = 'truck' ORDER BY f.t LIMIT 1""",
                      (s["t_from"], s["t_to"], s["zone"])).fetchone()
        if f:
            trucks.append({"zone": names[s["zone"]], "from": s["t_from"][11:19], "to": s["t_to"][11:19], "seen": s["frames_seen"], "frame": f["id"]})
    day = {"released": part, "zones": {k: {"name": z["name"], "polygon": z["polygon"], "normal": z["normal"]} for k, z in site["zones"].items()},
           "flights": list(flights.values()), "frames": frames, "alerts": [{**a, "strip": strips.get(a["id"], [])} for a in alerts["real"]], "trucks": trucks}
    n = json.loads((ROOT / "simulated/night.json").read_text())
    typed = [{"id": f["id"], "t": f["t"][11:19], "summary": f["summary"], "tel": json.loads(f["telemetry"] or "null"),
              "kinds": [s["kind"] for s in c.execute("SELECT kind FROM sightings WHERE frame_id = ?", (f["id"],))]}
             for f in c.execute("SELECT * FROM frames WHERE mode = 'simulated' ORDER BY t").fetchall()]
    night = {"zones": {k: z["name"] for k, z in n["zones"].items()}, "frames": typed, "alerts": alerts["simulated"]}
    c.close()
    res = ROOT / "eval/results.json"
    results = json.loads(res.read_text()) if res.exists() and part == "all" else None
    if results:                                                  # the accuracy page shows the numbers of eval/measure.py and nothing else
        for h, v in results.items():
            for r in v["rows"]:
                r["alert"] = next((a["id"] for a in alerts["real"] if a["frame"] == r["frame"] and a["text"] == r["text"]), None)

    (PUB / "data/boxes").mkdir(parents=True, exist_ok=True)
    for name, v in [("day", day), ("night", night), ("results", results)] + [(f"boxes/{k}", v) for k, v in boxes.items()]:
        (PUB / f"data/{name}.json").write_text(json.dumps(v, separators=(",", ":"), ensure_ascii=False))
    with ProcessPoolExecutor(6) as ex:
        list(ex.map(avif, jobs, chunksize=4))
        list(ex.map(strip, cuts, chunksize=8))
    want = {Path(j[1]) for j in jobs + cuts} | {PUB / f"data/boxes/{k}.json" for k in boxes}
    extra = [p for d in ("frames", "crops", "data/boxes") for p in (PUB / d).rglob("*") if p.is_file() and p not in want]
    for p in extra:                                             # only files this step made in an earlier build
        p.unlink()
    tmp.replace(ROOT / "data/site.db")
    size = sum(p.stat().st_size for d in (PUB, ROOT / "data/site.db") for p in ([d] if d.is_file() else d.rglob("*")) if p.is_file()) / 1e6
    print(f"{part}: {len(frames)} pictures, {len(alerts['real'])} + {len(alerts['simulated'])} alerts, {len(trucks)} truck rows, {len(extra)} old files removed, upload {size:.1f} MB, {time.time() - t0:.0f}s")
    if size > 90:
        sys.exit("Too big: the upload must stay under 90 MB.")


if __name__ == "__main__":
    main(sys.argv[1])
