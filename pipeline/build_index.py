"""Steps P4 to P6: pictures, simulated telemetry, 'could we see it?', and sightings -> data/guard.db
usage: python -m pipeline.build_index"""
import collections, datetime as dt, json, random
from pathlib import Path

import numpy as np

from guard import db
from pipeline import ground as g

ROOT = Path(__file__).resolve().parent.parent
MIN_PERSON, MIN_VEHICLE = 20, 12                                      # expected height of a person in 4K pixels needed to judge people / vehicles
VEHICLES = ("car", "truck", "bus")


def telemetry(info, start, seconds, seed):
    """SIMULATED: one record per second. Real: start position and start height of the clip. Everything else is invented with a fixed seed."""
    r, out, lat, lon, h = random.Random(seed), [], info["start_lat"], info["start_lon"], info["height_m"]
    for s in range(int(seconds) + 2):
        lat, lon, h = lat + r.gauss(0, 2e-7), lon + r.gauss(0, 2e-7), max(5, h + r.gauss(0, 0.05))
        pct = max(5, 98 - 3 * s / 60)
        out.append({"t": (start + dt.timedelta(seconds=s)).isoformat(), "device": info["drone"], "simulated": True,
                    "global_position": {"latitude": round(lat, 6), "longitude": round(lon, 6), "height": round(h, 1), "satellites": r.randint(14, 19)},
                    "battery": {"percent": round(pct), "remaining_flight_time": round((pct - 5) / 3 * 60)},
                    "flight_status": {"status": "in_flight", "mode": "auto", "in_air": True}})
    return out


def line(sight, names):
    """template sentence, used until (and wherever) the AI description is missing"""
    n = collections.Counter((s["zone"], "person" if s["kind"] == "person" else "vehicle") for s in sight if s["zone"])
    word = lambda k, c: f"{c} {'people' if k == 'person' and c > 1 else k + ('s' if k == 'vehicle' and c > 1 else '')}"
    people = [(z, k, c) for (z, k), c in n.items() if k == "person"]
    odd = [(z, k, c) for (z, k), c in n.items() if k == "vehicle" and z not in ("lot_low", "lot_up", "bus")]
    parked = sum(c for (z, k), c in n.items() if k == "vehicle" and z in ("lot_low", "lot_up", "bus"))
    at = {"entrance": "in the", "layby": "in the", "drive": "on the", "road": "on the", "lawn": "on the", "green": "on the", "bus": "at the"}
    place = lambda z: f"{at.get(z, 'in the')} {names[z][0].lower() + names[z][1:]}"
    bits = [f"{word(k, c)} {place(z)}" for z, k, c in sorted(people, key=lambda v: -v[2]) + sorted(odd, key=lambda v: -v[2])]
    text = ", ".join(bits + ([f"{parked} parked vehicle{'s' if parked > 1 else ''}"] if parked else []))
    return text[0].upper() + text[1:] + "." if text else "Nothing found in the watched places."


def main():
    A, D, site, info = (json.loads((ROOT / p).read_text()) for p in ("work/align.json", "work/detect.json", "site.json", "pipeline/clip_info.json"))
    zones, names = site["zones"], {k: v["name"] for k, v in site["zones"].items()}
    out = ROOT / "data/guard.db"
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".new")
    tmp.unlink(missing_ok=True)
    c = db.connect(tmp, write=True)
    c.executescript((ROOT / "guard/schema.sql").read_text())
    clips = collections.defaultdict(list)
    for n in sorted(D):
        clips[n.split("/")[0]].append(n)
    people = {k: [b for n in v if A[n] for b in D[n] if b[5] == "person" and b[4] >= 0.35] for k, v in clips.items()}
    drone = {k: info[k[11:19]]["drone"] for k in clips}
    ids, lines, dropped = set(), {}, collections.Counter()
    for clip, ns in clips.items():
        ps = people[clip] if len(people[clip]) >= 15 else [b for k in clips if drone[k] == drone[clip] for b in people[k]]
        a, b0 = lines[clip] = g.person_line(ps)
        start = g.clock(clip, 0)
        tel = telemetry(info[clip[11:19]], start, (g.clock(clip, ns[-1].split("/")[1]) - start).total_seconds(), clip)
        for n in ns:
            no, H = int(n.split("/")[1]), np.array(A[n]["H"]) if A[n] else None
            t = g.clock(clip, no)
            i = f"{drone[clip]}-{t:%H%M%S}"
            if i in ids:                                              # two pictures within one second (end of a tiny clip)
                i += "b"
            assert i not in ids, i
            ids.add(i)
            sight = []
            for box in D[n] if H is not None else []:                 # a picture that is only grass still gives false "people"
                x1, y1, x2, y2, score, kind = box
                person = kind == "person"
                if score < (0.35 if person else 0.40):
                    continue
                want = a * y2 + b0
                if person and not 0.4 * want <= y2 - y1 <= 1.8 * want:
                    dropped["size"] += 1
                    continue
                if not person and max(x2 - x1, y2 - y1) > 9 * max(want, 12):   # longer than about 15 m: an empty driveway or a roof, not a vehicle
                    dropped["too big for a vehicle"] += 1
                    continue
                p = g.to_site(H, [g.ground_point(box)])[0]
                sight.append(dict(kind=kind, zone=g.zone_of(zones, p, person), box=(x1, y1, x2, y2), score=score, p=None if np.isnan(p[0]) else p))
            sec = (t - start).total_seconds()
            rec = tel[round(sec)]
            c.execute("INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (i, "real", drone[clip], clip, no, t.isoformat(timespec="seconds"), f"frames/{i}.avif",
                      json.dumps(H.tolist()) if H is not None else None, int(H is not None), line(sight, names) if H is not None else "Not on the map: take-off, landing or looking elsewhere.", "template", json.dumps(rec)))
            for s in sight:
                c.execute("INSERT INTO sightings(frame_id,kind,zone,x1,y1,x2,y2,score,site_x,site_y,source) VALUES (?,?,?,?,?,?,?,?,?,?,'detector')",
                          (i, s["kind"], s["zone"], *s["box"], s["score"], *(s["p"] if s["p"] is not None else (None, None))))
            for z, v in zones.items():
                share, px = 0.0, None
                if H is not None:
                    share = g.share_in_view(H, v["polygon"])
                    q = g.to_picture(H, v["polygon"])
                    q = q[(q[:, 0] >= 0) & (q[:, 0] < 3840) & (q[:, 1] >= 0) & (q[:, 1] < 2160)]
                    px = float(np.median(a * q[:, 1] + b0)) if len(q) else None
                ok = lambda least: int(share >= 0.8 and px is not None and px >= least)
                c.execute("INSERT INTO visible VALUES (?,?,?,?,?,?)", (i, z, round(share, 3), px and round(px, 1), ok(MIN_PERSON), ok(MIN_VEHICLE)))
    refresh_words(c, names)
    c.commit()
    c.close()
    tmp.replace(out)
    print(len(ids), "pictures;", "dropped:", dict(dropped))
    return lines


def refresh_words(c, names):
    """search text of each picture: summary + kinds + places + colours + details + what they do"""
    c.execute("DELETE FROM frames_fts")
    for f in c.execute("SELECT id, summary FROM frames").fetchall():
        w = [f["summary"]]
        for s in c.execute("SELECT DISTINCT kind, described_kind, zone, colour, detail, doing FROM sightings WHERE frame_id = ?", (f["id"],)):
            w += [s["described_kind"] or s["kind"], names.get(s["zone"], s["zone"] or ""), s["colour"] or "", s["detail"] or "", s["doing"] or ""]
        c.execute("INSERT INTO frames_fts VALUES (?,?)", (f["id"], " ".join(dict.fromkeys(x for x in w if x))))


if __name__ == "__main__":
    main()
