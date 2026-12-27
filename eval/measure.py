"""Compare the second look with the labels -> eval/results.json. Morning = what we tuned on, evening = the exam; they are never added together.
usage: python -m eval.measure"""
import json, math
from pathlib import Path

from guard import look
from pipeline import run_looks

ROOT = Path(__file__).resolve().parent.parent


def wilson(k, n, z=1.96):
    """95% range for k out of n"""
    if n == 0:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    c, r = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - r) / d), min(1.0, (c + r) / d)


def score(rows):
    """rows: [(label, status)]"""
    real, harmless = [s for l, s in rows if l in "AC"], [s for l, s in rows if l == "B"]
    share = lambda k, n: {"k": k, "n": n, "range95": [round(v, 3) for v in wilson(k, n)]}
    return {"cases": len(rows), "real_alerts": len(real), "real_wrongly_stopped": share(real.count("stop"), len(real)), "false_alarms_stopped": share(harmless.count("stop"), len(harmless)),
            "false_alarms_sent": harmless.count("send"), "false_alarms_cant_tell": harmless.count("cant_tell")}


def half(name, site, labels):
    rows = []
    for a, runs, status in run_looks.results(name, site):
        rows.append({"id": a["id"], "text": a["text"], "near": a["near"], "showcase": a["showcase"], "label": labels[a["key"]]["label"], "note": labels[a["key"]]["note"], "status": status,
                     "runs": [r["verdict"] for r in runs], "reasons": [r.get("reason") or r.get("failed") for r in runs], "failed": sum("failed" in r for r in runs),
                     "seconds": [r["seconds"] for r in runs], "paid_price_usd": round(sum(r["paid_price_usd"] for r in runs), 5), "frame": a["frame_id"]})
    n = [r for r in rows if len(r["runs"]) == 3]
    counted = [r for r in n if not r["showcase"]]
    secs = sorted(s for r in n for s in r["seconds"])
    return {"rows": rows, "complete": len(n) == len(rows), "counted": score([(r["label"], r["status"]) for r in counted]), "counted_first_run_only": score([(r["label"], r["runs"][0]) for r in counted]),
            "showcase": score([(r["label"], r["status"]) for r in n if r["showcase"]]), "runs_disagreed": sum(len(set(r["runs"])) > 1 for r in n), "all": len(n), "failed_runs": sum(r["failed"] for r in n),
            "seconds_median_run": secs[len(secs) // 2] if secs else None, "paid_price_per_alert": round(sum(r["paid_price_usd"] for r in n) / max(1, len(n)), 4)}


if __name__ == "__main__":
    site, labels = json.loads((ROOT / "site.json").read_text()), json.loads((ROOT / "eval/labels.json").read_text())
    out = {h: half(h, site, labels) for h in ("morning", "evening")}
    (ROOT / "eval/results.json").write_text(json.dumps(out, indent=1))
    for h, v in out.items():
        print(h, {k: x for k, x in v.items() if k != "rows"})
        for r in v["rows"]:
            if (r["label"] == "B") != (r["status"] == "stop"):
                print("  ", r["id"], r["label"], r["status"], r["runs"], r["showcase"] or "", r["text"], "|", r["note"], "\n      ", "\n       ".join(map(str, r["reasons"])))
