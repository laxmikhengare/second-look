"""Where on the ground is this? Helpers between a 4K drone picture and the 'site picture' that the zones are drawn on.
H always means: picture point -> site picture point (from align.py). Needs only numpy, so the website can use it too.
self-check: python ground.py ALIGN.json DETECT.json site.json"""
import datetime as dt

import numpy as np


def clock(clip, frame_no):
    """('2018-03-07.11-04-10', 11750) -> 2018-03-07 11:10:42"""
    return dt.datetime.strptime(clip[:19], "%Y-%m-%d.%H-%M-%S") + dt.timedelta(seconds=int(frame_no) * 1001 / 30000)


def move(M, pts):
    """points through a 3x3 matrix; a point that falls behind the camera becomes nan"""
    q = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ np.asarray(M, float).T
    front = q[:, 2:] > 1e-9
    return np.where(front, q[:, :2] / np.where(front, q[:, 2:], 1), np.nan)


def to_site(H, pts):
    return move(H, pts)


def to_picture(H, pts):
    return move(np.linalg.inv(np.asarray(H, float)), pts)


def ground_point(box):
    """the spot where a detected thing touches the ground: feet of a person, lower middle of a vehicle"""
    x1, y1, x2, y2, _, kind = box
    return (x1 + x2) / 2, y2 if kind == "person" else y1 + 0.65 * (y2 - y1)


def inside(poly, pts):
    """for each point: is it in the outline? (nan counts as outside)"""
    a, p = np.asarray(poly, float), np.asarray(pts, float).reshape(-1, 2)
    b, x, y = np.roll(a, -1, 0), p[:, :1], p[:, 1:]
    crosses = (a[:, 1] > y) != (b[:, 1] > y)
    with np.errstate(divide="ignore", invalid="ignore"):               # level edges never count as crossed
        at = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return (crosses & (x < at)).sum(1) % 2 == 1


def away(poly, p):
    """distance from a point to the outline, in site pixels"""
    a = np.asarray(poly, float)
    ab = np.roll(a, -1, 0) - a
    k = np.clip(((p - a) * ab).sum(1) / (ab ** 2).sum(1), 0, 1)
    return float(np.hypot(*(a + k[:, None] * ab - p).T).min())


def zone_of(zones, p, person):
    """which zone a ground point is in, or None. zones = site["zones"], tested in the order of the file"""
    if np.isnan(p[0]):
        return None
    off = {z: 0 if inside(v["polygon"], [p])[0] else away(v["polygon"], p) for z, v in zones.items()}   # 0 = inside
    if not person:   # cars at the edge of a car park, and drone 2's far view of the entrance, land up to 31 px outside the outline
        z = min(("entrance", "lot_low", "lot_up"), key=off.get)
        if off[z] <= 35:
            return z
    return next((z for z, d in off.items() if d == 0), None)


def share_in_view(H, poly, w=3840, h=2160, n=14):
    """how much of a zone is inside the picture, 0 to 1 (does not know about trees or roofs in the way)"""
    a = np.asarray(poly, float)
    (x0, y0), (x1, y1) = a.min(0), a.max(0)
    g = np.array([(x, y) for x in np.linspace(x0, x1, n) for y in np.linspace(y0, y1, n)])
    r = to_picture(H, g[inside(poly, g)])
    return float(np.mean((r[:, 0] >= 0) & (r[:, 0] < w) & (r[:, 1] >= 0) & (r[:, 1] < h)))   # nan compares as False


def person_line(people):
    """expected height of a person in pixels = a * foot_y + b, fitted on all people boxes of one clip (needs about 15)"""
    y = np.array([p[3] for p in people], float)
    hgt = y - np.array([p[1] for p in people], float)
    r, best = np.random.default_rng(0), (0, 0.0, float(np.median(hgt)))
    for _ in range(400):
        i, j = r.choice(len(y), 2, replace=False)
        if abs(y[i] - y[j]) < 150:
            continue
        a = (hgt[i] - hgt[j]) / (y[i] - y[j])
        b = hgt[i] - a * y[i]
        if 0 <= a <= 0.2:
            n = int((np.abs(hgt - (a * y + b)) < 0.25 * np.maximum(a * y + b, 8)).sum())
            best = max(best, (n, float(a), float(b)))
    return best[1], best[2]


if __name__ == "__main__":
    import json, sys
    A, D, site = (json.load(open(f)) for f in sys.argv[1:4])
    assert str(clock("2018-03-07.11-04-10", 11750)) == "2018-03-07 11:10:42.058333"
    pickup, hydrant = (2398, 1405), (1008, 912)                       # known things on the site picture
    near = lambda n, spot, person, px: any((b[5] == "person") == person and b[4] >= (0.35 if person else 0.4) and np.hypot(*(to_site(A[n]["H"], [ground_point(b)])[0] - spot)) < px for b in D[n])
    am = [n for n in A if A[n] and "10-41" <= n[11:16] <= "11-12" and n[11:16] not in ("10-46", "10-56", "11-04")]   # drone 1, morning
    d2 = [n for n in A if A[n] and n[11:16] in ("10-46", "10-56", "11-04", "11-13", "16-56", "17-07", "17-18", "17-30")]
    a, b = sum(near(n, pickup, False, 40) for n in am), sum(near(n, hydrant, True, 20) for n in d2)
    print(f"pickup found on its spot in {a} of {len(am)} drone-1 morning pictures; hydrant taken for a person in {b} of {len(d2)} drone-2 pictures")
    far = [n for n in d2 if n[11:13] < "12"]                          # drone 2, morning: the pickup lands 79 to 115 px off, but must still be "entrance"
    c = sum(any(b[5] != "person" and b[4] >= 0.4 and np.hypot(*(p := to_site(A[n]["H"], [ground_point(b)])[0]) - pickup) < 130
                and zone_of(site["zones"], p, False) == "entrance" for b in D[n]) for n in far)
    print(f"pickup counted at the entrance in {c} of {len(far)} drone-2 morning pictures")
    for n in ("2018-03-07.11-12-59/006423", site["base"]):
        if A.get(n):
            print(n, {z: round(share_in_view(A[n]["H"], v["polygon"]), 2) for z, v in site["zones"].items()})
    # wrong alignment gives about 0 for both; the detector itself misses some, so do not ask for 100%
    assert a >= 0.6 * len(am) and b >= 0.4 * len(d2) and c >= 0.8 * len(far), "the known things are not where they should be: check align.py first"
    print("ok")
