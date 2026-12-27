"""Line every picture up with one 'site picture', so zones drawn once work on every flight.
usage: python align.py FRAMES_DIR site.json OUT.json
Output: {"<clip>/<frame>": {"H": 3x3 matrix (4K picture point -> site picture point), "points": weakest link, "via": [...]} or null}
null = cannot be placed on the map; treat every zone as "not visible" in that picture."""
import heapq, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

W, K = 1600, 3840 / 1600        # work at 1600 px, report in 4K pixels
MIN = 40                        # fewest agreeing points for a link we trust
cv2.setNumThreads(1)


def feat(p):
    g = cv2.resize(cv2.imread(str(p), 0), (W, W * 9 // 16), interpolation=cv2.INTER_AREA)
    k, d = cv2.SIFT_create(3000).detectAndCompute(g, None)
    if d is None or len(k) < 50:
        return None
    return np.float32([q.pt for q in k]) * K, np.sqrt(d / np.maximum(d.sum(1, keepdims=True), 1e-6)).astype(np.float32)


def norm(H):
    """same matrix, scaled so that the ground at the bottom of the picture is in front of the camera (w = 1 there)"""
    return H / (H[2] @ [1920, 2100, 1])


def fit(p, q, px):
    H, ok = cv2.findHomography(p, q, cv2.USAC_MAGSAC, px, maxIters=3000, confidence=0.999)
    if H is None:
        return 0, None
    ok = ok.ravel().astype(bool)
    w = np.c_[p[ok], np.ones(ok.sum())] @ H[2]
    if ok.sum() < 4 or not (np.all(w > 0) or np.all(w < 0)):    # some points would land behind the camera
        return 0, None
    H = H * np.sign(w[0])
    c = np.r_[p[ok].mean(0), 1]
    s, x, y = H[2] @ c, H[0] @ c, H[1] @ c
    J = np.array([[H[0, 0] * s - x * H[2, 0], H[0, 1] * s - x * H[2, 1]], [H[1, 0] * s - y * H[2, 0], H[1, 1] * s - y * H[2, 1]]]) / s ** 2
    return (int(ok.sum()), H) if 0.0025 < np.linalg.det(J) < 400 else (0, None)   # no mirror image, no wild zoom


def link(fa, fb):
    m = [x for x, y in cv2.BFMatcher().knnMatch(fa[1], fb[1], k=2) if x.distance < 0.8 * y.distance]
    if len(m) < 12:
        return 0, None
    return fit(fa[0][[x.queryIdx for x in m]], fb[0][[x.trainIdx for x in m]], 8.0)


def solve(names, pairs, F, site):
    """strongest chain of links from every picture to the site picture"""
    E = {}
    def add(a, b, n, H):
        E.setdefault(a, []).append((b, n, H))
        E.setdefault(b, []).append((a, n, np.linalg.inv(H)))
    todo = [(a, b) for a, b in pairs if F.get(a) is not None and F.get(b) is not None]
    with ThreadPoolExecutor(6) as ex:
        for (a, b), (n, H) in zip(todo, ex.map(lambda ab: link(F[ab[0]], F[ab[1]]), todo)):
            if n >= MIN:
                add(a, b, n, H)
    for h in site["hand_marked"]:
        p, q = np.float32(h["picture_points"]), np.float32(h["on_points"])
        H, ok = cv2.findHomography(p, q, cv2.RANSAC, 60)
        add(h["picture"], h["on"], 200, H)
        r = np.linalg.norm(cv2.perspectiveTransform(p[None], H)[0] - q, axis=1)
        print(f"hand-marked {h['picture']}: {int(ok.sum())} of {len(p)} points agree, typical error {np.median(r):.1f} px")
    base = site["base"]
    best, q = {base: (0.0, np.eye(3), 999, [])}, [(0.0, base)]
    while q:
        c, b = heapq.heappop(q)
        if c > best[b][0]:
            continue
        for a, n, Hba in E.get(b, []):                          # Hba: b -> a
            w = c + 1 / n + 0.002                               # few and strong links win
            if a not in best or w < best[a][0]:
                best[a] = (w, best[b][1] @ np.linalg.inv(Hba), min(best[b][2], n), best[b][3] + [b])
                heapq.heappush(q, (w, a))
    return {n: {"H": norm(best[n][1]).tolist(), "points": best[n][2], "via": best[n][3][::-1]} if n in best else None for n in names}


if __name__ == "__main__":
    src, site, out = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3])
    t, names = time.time(), [f"{f.parent.name}/{f.stem}" for f in sorted(src.glob("*/*.jpg")) if (f.parent / "times.json").exists()]
    with ThreadPoolExecutor(6) as ex:
        F = dict(zip(names, ex.map(lambda n: feat(src / f"{n}.jpg"), names)))
    clips = {}
    for n in names:
        clips.setdefault(n.split("/")[0], []).append(n)
    refs = {c: sorted({v[int(len(v) * f)] for f in (0.2, 0.5, 0.8)}) for c, v in clips.items()}
    keep = {site["base"], *(h["picture"] for h in site["hand_marked"])} & set(names)
    allref = sorted({r for v in refs.values() for r in v} | keep)
    pairs = {(a, b) for i, a in enumerate(allref) for b in allref[i + 1:]}          # references against each other
    for c, v in clips.items():
        near = refs[c] + [k for k in keep if k.startswith(c)]
        for i, n in enumerate(v):                                                   # every picture: its clip's references + the one before
            pairs |= {tuple(sorted((n, r))) for r in near + v[max(0, i - 1):i] if r != n}
    res = solve(names, sorted(pairs), F, site)
    out.write_text(json.dumps(res))
    lost = [n for n in names if res[n] is None]
    print(f"{len(names) - len(lost)} of {len(names)} pictures placed on the site map in {time.time() - t:.0f}s; not placed: {lost}")
