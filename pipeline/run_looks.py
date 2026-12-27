"""Step P9: the second look on every case, three separate runs each. Every run is kept in work/looks/<half>/, so it can stop and restart.
usage: python -m pipeline.run_looks morning|evening [--runs 3] [--show]"""
import argparse, datetime as dt, json, re, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from guard import db, look

ROOT = Path(__file__).resolve().parent.parent
TIMES = ("raised_at", "t_from", "t_to")


def load_pictures(c):
    return {f["id"]: {"t": dt.datetime.fromisoformat(f["t"]), "drone": f["drone"], "path": ROOT / f"work/frames/{f['clip']}/{f['frame_no']:06d}.jpg", "H": np.array(json.loads(f["H"])) if f["H"] else None}
            for f in c.execute("SELECT * FROM frames WHERE mode = 'real'")}


def cases(half, site):
    out = json.loads((ROOT / f"eval/cases_{half}.json").read_text())
    for a in out:
        a.update({k: dt.datetime.fromisoformat(a[k]) for k in TIMES})
        s = site
        if a["near"]:                                            # tell the AI the limit that really raised this case
            s = {**site, "zones": {z: {**v, "people_min": 1, "vehicle_min": 1} for z, v in site["zones"].items()}}
        a["facts"] = look.facts(a, s)
        if a["near"]:
            a["facts"] = a["facts"].replace("for 5 minutes or more", "for 2 minutes or more")
    return out


def folder(half, a):
    return ROOT / f"work/looks/{half}/{a['id']}_{re.sub(r'[^0-9A-Za-z]+', '-', a['key'])}"


def tools_for_index():
    """was_visible and zone_history read the index; every thread needs its own connection"""
    return (lambda z, a, b, until: db.watched(db.connect(), z, a, b, until=until)["text"]), (lambda z, m, until: db.history(db.connect(), z, m, until))


def one(half, a, n, pictures, site):
    d = folder(half, a)
    visible, history = tools_for_index()
    r = look.run(a, pictures, site, visible, history)
    if "failed" in r and ("model" in r["failed"] or "limit" in r["failed"] or "key" in r["failed"]):
        return r                                                 # the service was down: not an answer, try again later
    d.mkdir(parents=True, exist_ok=True)
    for s in r["steps"]:
        im = s.pop("image")
        s["picture"] = None
        if im is not None:
            s["picture"] = f"{n}_{s['n']}.jpg"
            (d / s["picture"]).write_bytes(look.jpeg(im))
    if n == 1:
        for name, im in zip(("overview", "spot"), look.Look(a, pictures, site, visible, history).first()[1::2]):
            (d / f"{name}.jpg").write_bytes(look.jpeg(im))
    (d / f"run{n}.json").write_text(json.dumps(r, indent=1))
    return r


def results(half, site):
    """-> [(case, [runs], status)]"""
    out = []
    for a in cases(half, site):
        runs = [json.loads(p.read_text()) for p in sorted(folder(half, a).glob("run*.json"))]
        out.append((a, runs, look.decide([r["verdict"] for r in runs]) if runs else "checking"))
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("half"); p.add_argument("--runs", type=int, default=3); p.add_argument("--show", action="store_true")
    p = p.parse_args()
    site = json.loads((ROOT / "site.json").read_text())
    if not p.show:
        c, t0, bad = db.connect(), time.time(), 0
        pics = load_pictures(c)
        todo = [(a, n) for n in range(1, p.runs + 1) for a in cases(p.half, site) if not (folder(p.half, a) / f"run{n}.json").exists()]
        with ThreadPoolExecutor(4) as ex:
            for i, f in enumerate(as_completed([ex.submit(one, p.half, a, n, pics, site) for a, n in todo]), 1):
                bad += "failed" in f.result()
                if i % 9 == 0 or i == len(todo):
                    print(f"{i}/{len(todo)} runs, {bad} failed, {time.time() - t0:.0f}s", flush=True)
    for a, runs, status in results(p.half, site):
        print(f"{a['id']} {a['showcase'] or 'counts':11} {status:9} {[r['verdict'] for r in runs]} {[len(r['steps']) for r in runs]} | {a['text'][:48]} | {(runs[0].get('reason') or runs[0].get('failed')) if runs else ''}")
