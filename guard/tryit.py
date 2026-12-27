"""'Try it': a visitor types frames, and the same rules engine reads them in order. The server keeps nothing: the browser sends back what was typed before."""
import datetime as dt

from guard import llm, textframe
from guard.rules import Rules

DAY = dt.datetime(2018, 3, 7)


def clock(rows):
    """times only go forward: an earlier time than the last one means the next day"""
    out, day = [], DAY
    for r in rows:
        t = day + dt.timedelta(hours=int(r["time"][:2]), minutes=int(r["time"][3:5]))
        if out and t < out[-1]:
            day += dt.timedelta(days=1)
            t += dt.timedelta(days=1)
        out.append(t)
    return out


def frame(new, memory, site, use_ai=True):
    """new, memory: {"text", "time", "place", "battery", "height_m", "lost", "things" and "urgent" if the AI read it before}"""
    zones, rules, rows = site["zones"], Rules(site), list(memory)[-50:] + [new]
    read_by, last = "pattern", None
    for i, (r, t) in enumerate(zip(rows, clock(rows))):
        seen = textframe.read(r["text"], zones, r["place"])
        if r.get("things") and not seen["understood"]:                     # the AI read this one earlier
            seen = {**seen, "things": r["things"], "urgent": r.get("urgent") or "none", "urgent_zone": r["place"], "understood": True}
        elif i == len(rows) - 1 and not seen["understood"] and use_ai:     # the word lists do not know it: ask the AI once
            try:
                seen, read_by = textframe.read_ai(r["text"], zones, r["place"]), "ai"
            except (llm.AIOff, ValueError, KeyError):
                pass
        tel = {"t": t.isoformat(), "simulated": True, "global_position": {"height": r["height_m"]}, "battery": {"percent": r["battery"]}}
        before = {a["id"]: a["t_to"] for a in rules.alerts}
        alerts = rules.step(textframe.picture(f"T-{i + 1:02d}", t, r["text"], zones, None if r.get("lost") else tel, 25 if r.get("lost") else 0, r["place"], seen))
        last = seen, t, alerts, [a for a in rules.alerts if a["id"] in before and a["t_to"] != before[a["id"]]]
    seen, t, alerts, longer = last
    show = lambda a: {"text": a["text"], "severity": a["severity"], "category": a["category"], "action": a["action"]}
    return {"log": textframe.log_line(new["text"], seen, zones, t), "next_day": t.date() > DAY.date(), "read_by": read_by if seen["understood"] else "nobody", "understood": seen["understood"], "quoted": seen["quoted"],
            "things": [{**{k: x[k] for k in ("kind", "count", "colour", "detail", "doing", "zone")}, "place": zones[x["zone"]]["name"] if x["zone"] else None} for x in seen["things"]], "urgent": seen["urgent"],
            "alerts": [show(a) for a in alerts], "extended": [{**show(a), "until": f"{t:%H:%M}"} for a in longer], "all_alerts": [show(a) for a in rules.alerts]}
