"""Saved answers and the one-sentence summary, made in advance so the website is useful without AI. Writes public/data/answers.json.
usage: python -m pipeline.answers [--model NAME]        keeps answers that already exist; --fresh makes all again"""
import argparse, json
from pathlib import Path

from guard import ask, db, llm

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = {
    "real": ["What objects were in the video?", "How long was the pickup at the school entrance in the morning?", "Was anyone at the entrance at 14:00?", "What did you stop today, and why?",
             "Did someone stand on the grass between the car parks all morning?", "Who was working in the bus pull-in?"],
    "simulated": ["What needs a person tonight?", "How often did the blue Ford F150 come?", "Was there any smoke or fire?", "Was anyone at the garage at 03:00?"]}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model"); p.add_argument("--fresh", action="store_true"); p.add_argument("--questions-only", action="store_true"); p.add_argument("--wait", type=int, default=80)
    p = p.parse_args()
    models = (p.model,) if p.model else ask.MODELS
    out, c = ROOT / "public/data/answers.json", db.connect(ROOT / "data/site.db")
    day, night = (json.loads((ROOT / f"public/data/{n}.json").read_text()) for n in ("day", "night"))
    zones = {"real": {k: z["name"] for k, z in day["zones"].items()}, "simulated": night["zones"]}
    a = {"summary": {}, "answers": {}} if p.fresh or not out.exists() else json.loads(out.read_text())
    a["questions"] = QUESTIONS                                   # shown on the page even when an answer is not there yet
    out.write_text(json.dumps(a, ensure_ascii=False, indent=1))
    if p.questions_only:
        raise SystemExit
    for m, qs in QUESTIONS.items():
        if a["summary"].get(m, {}).get("by") in (None, "template"):
            a["summary"][m] = ask.summary(c, m, zones[m], models, p.wait)
        print(m, a["summary"][m])
        have = {x["question"] for x in a["answers"].get(m, [])}
        for q in qs:
            if q not in have:
                try:
                    r = ask.ask(q, c, m, zones[m], models=models, tries=2, wait=p.wait)
                except llm.AIOff as e:
                    print("no answer yet:", q, "|", e)
                    continue
                a["answers"].setdefault(m, []).append({"question": q, **r})
                print(f"{r['status']:9} {r['seconds']}s {q} -> {r['text']} {r['frames']}")
            out.write_text(json.dumps(a, ensure_ascii=False, indent=1))
