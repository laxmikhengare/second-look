"""The cases for the measurement (plan 20.1): every alert the rules raise on the real day, plus 'near alerts' from the same rules with lower limits if a half has fewer than 20.
usage: python -m eval.cases morning|evening      -> eval/cases_<half>.json. No AI verdicts are involved."""
import copy, json, sys
from pathlib import Path

import numpy as np

from guard import db, rules
from pipeline import run_rules
from pipeline.ground import to_site

ROOT = Path(__file__).resolve().parent.parent
WANT = {"morning": 12, "evening": 20}                             # counted cases wanted per half; the evening is the exam
# things the prompt was built with: shown on the page, never counted. Spot on the site picture and radius
SHOWCASE = {"hydrant": ((1008, 912), 60), "utility box": ((2862, 572), 80), "pickup": ((2398, 1405), 130)}


def near_limits(site):
    s = copy.deepcopy(site)
    for z in s["zones"].values():
        z["people_min"] = z["people_min"] and 1
        z["vehicle_min"] = z["vehicle_min"] and 1
    return s


def site_spot(c, a):
    H = c.execute("SELECT H FROM frames WHERE id = ?", (a["frame_id"],)).fetchone()["H"]
    return to_site(json.loads(H), [(a["x"], a["y"])])[0] if H and a["x"] is not None else (np.nan, np.nan)


def showcase(a, p, half):
    for n, (q, r) in SHOWCASE.items():
        if np.hypot(p[0] - q[0], p[1] - q[1]) < (45 if n == "pickup" and a["frame_id"].startswith("D1") else r):   # drone 1 places vehicles exactly; another car may stand next to it
            return n
    return "road crew" if half == "morning" and a["zone"] == "layby" and a["rule"] != "crowd" and f"{a['raised_at']:%H:%M}" >= "10:58" else None


def main(half):
    c, site = db.connect(), json.loads((ROOT / "site.json").read_text())
    pics = run_rules.pictures(c, half)
    judged = lambda r: [a for a in r.alerts if a["category"] != "drone" and a["severity"] not in ("info", "urgent")]
    real = judged(run_rules.run(site, pics))
    def finish(a, near, i=None):
        a = {**a, "near": near, **({"id": f"N{i:02d}", "previous": None} if near else {})}
        a["showcase"] = showcase(a, site_spot(c, a), half)
        a["key"] = f"{a['rule']}@{a['frame_id']}" + ("#near" if near else "") + f"/{a['x']:.0f}"
        return a
    out = [finish(a, False) for a in real]
    counted = sum(a["showcase"] is None for a in out)
    if counted < WANT[half]:
        old, rules.STILL_MIN = rules.STILL_MIN, 2
        extra = judged(run_rules.run(near_limits(site), pics))
        rules.STILL_MIN = old
        extra = [a for a in extra if not a["again"] and not any(b["zone"] == a["zone"] and b["rule"] == a["rule"] and b["t_from"] <= a["raised_at"] <= b["t_to"] for b in real)]
        extra = [a for a in (finish(a, True, i) for i, a in enumerate(extra, 1)) if a["showcase"] is None]
        n = min(WANT[half] - counted, len(extra))
        out += [extra[i] for i in sorted({round(i) for i in np.linspace(0, len(extra) - 1, n)})] if n else []
    for a in out:
        for k in ("raised_at", "t_from", "t_to"):
            a[k] = a[k].isoformat(timespec="seconds")
    out.sort(key=lambda a: a["raised_at"])
    (ROOT / f"eval/cases_{half}.json").write_text(json.dumps(out, indent=1))
    print(half, len(real), "alerts +", len(out) - len(real), "near alerts;", sum(a["showcase"] is None for a in out), "count, the rest are showcase scenes")


if __name__ == "__main__":
    main(sys.argv[1])
