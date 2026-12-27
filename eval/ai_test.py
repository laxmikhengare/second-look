"""Phase 0 test: can the model judge zoomed drone pictures? Six real scenes seen by eye before. These scenes never count in the accuracy numbers.
usage: python -m eval.ai_test RUNS [model] [thinking] [scene ...]"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from guard import look
from pipeline.ground import clock, share_in_view, to_picture

ROOT = Path(__file__).resolve().parent.parent
site = json.loads((ROOT / "site.json").read_text())
A = json.loads((ROOT / "work/align_morning.json").read_text())
info = json.loads((ROOT / "pipeline/clip_info.json").read_text())
pictures, name = {}, {}
for n, a in A.items():
    c, f = n.split("/")
    t, d = clock(c, int(f)), info[c[11:19]]["drone"]
    i = f"{d}-{t:%H%M%S}"
    name[n] = i
    pictures[i] = {"t": t, "drone": d, "path": ROOT / f"work/frames/{n}.jpg", "H": np.array(a["H"]) if a else None}


def visible(zone, a, b, until):
    ids = [f for f in pictures.values() if f["t"] <= until and a <= f"{f['t']:%H:%M}" <= b and f["H"] is not None and share_in_view(f["H"], site["zones"][zone]["polygon"]) >= 0.8]
    return f"Watched in {len(ids)} pictures" + (f", {min(f['t'] for f in ids):%H:%M:%S} to {max(f['t'] for f in ids):%H:%M:%S}." if ids else ".")


def history(zone, minutes, until):
    return "The index is not built yet. Use same_spot instead."


C = "2018-03-07."
SINCE = {"hydrant": "10:46", "crew": "10:58", "pickup": "10:41", "walkers": "10:48", "utility_box": "11:04"}   # what the rule would have measured (seen by eye, plan section 5.3)
# scene: picture, spot on the site picture (or 4K point), zone, rule text, allowed verdicts, words that must appear (any), words that must not
SCENES = {
    "hydrant": (C + "10-46-42/008500", (1008, 912), None, "green", "A person has not moved from one spot for 5 minutes. They may need help.", {"stop"}, ["hydrant", "red object", "red post", "red pole"], []),
    "crew": (C + "11-04-10/011750", None, (1430, 690), "layby", "People stay in this place for 3 minutes or more.", {"stop"}, ["vest", "helmet", "hard hat", "cone"], []),
    "pickup": (C + "10-59-22/008318", (2398, 1405), None, "entrance", "A vehicle has stood on one spot for 5 minutes or more.", {"send", "cant_tell"}, ["pickup", "truck"], []),
    "walkers": (C + "10-46-42/008500", (2240, 489), None, "layby", "People stay in this place for 3 minutes or more.", {"stop", "send", "cant_tell"}, ["walk", "pavement", "sidewalk", "path"], ["worker", "vest"]),
    "utility_box": (C + "11-04-10/008250", (2862, 572), None, "lawn", "A vehicle has stood on one spot for 3 minutes or more.", {"stop"}, ["box", "cabinet", "utility", "container", "unit"], []),
    "grass": (C + "10-51-06/011200", None, (1920, 1080), None, "A person was reported here.", {"cant_tell"}, [], []),
}


def alert(s):
    pic, spot, raw, zone, rule, *_ = SCENES[s]
    f = pictures[name[pic]]
    x, y = raw or to_picture(f["H"], [spot])[0]
    z = site["zones"].get(zone)
    facts = f"ALERT test\nRule: {rule}\nPlace: {z['name'] if z else 'not known, the picture could not be placed on the map'}." + (f" House rule: {z['normal']}" if z else "") + (f"\nThere since at least {SINCE[s]}." if s in SINCE else "") + f" Alert raised {f['t']:%H:%M:%S}, drone {f['drone'][-1]}."
    return {"id": "test-" + s, "frame_id": name[pic], "raised_at": f["t"], "zone": zone if f["H"] is not None else None, "x": x, "y": y, "facts": facts, "severity": "warning", "category": "security"}


def one(job):
    s, n, model, thinking = job
    r = look.run(alert(s), pictures, site, visible, history, model=model, thinking=thinking)
    d = ROOT / f"work/ai_test/{model or 'default'}_{thinking}"
    d.mkdir(parents=True, exist_ok=True)
    for st in r["steps"]:
        im = st.pop("image")
        if im is not None:
            im.save(d / f"{s}_{n}_{st['n']}.jpg")
    text = " ".join(str(r.get(k, "")) for k in ("what_i_see", "reason", "action_note")).lower()
    r["scene"], r["run"] = s, n
    r["pass"] = "failed" not in r and r["verdict"] in SCENES[s][5] and (not SCENES[s][6] or any(w in text for w in SCENES[s][6])) and not any(w in text for w in SCENES[s][7])
    (d / f"{s}_{n}.json").write_text(json.dumps(r, indent=1))
    return r


if __name__ == "__main__":
    runs, model, thinking = int(sys.argv[1]), (sys.argv[2:3] or [None])[0], (sys.argv[3:4] or ["MEDIUM"])[0]
    todo = [(s, n, model, thinking) for n in range(1, runs + 1) for s in (sys.argv[4:] or SCENES)]
    good = 0
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(one, todo):
            good += r["pass"]
            print(f"{'PASS' if r['pass'] else 'FAIL'} {r['scene']} #{r['run']}: {r['verdict']} | {r.get('what_i_see')} | {r.get('reason')} | {r.get('action')} | tools {[s['tool'] for s in r['steps']]} | {r['seconds']}s {r['calls']} calls {r.get('overruled') or r.get('failed') or ''}", flush=True)
    print(f"{good} of {len(todo)} passed")
