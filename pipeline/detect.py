"""Find people and vehicles in 4K drone pictures by looking at 640 px pieces at full size (shrinking the picture loses the people).
usage: python detect.py FRAMES_DIR OUT.json     (FRAMES_DIR/<clip>/<frame>.jpg)
Output: {"<clip>/<frame>": [[x1, y1, x2, y2, score, "person|car|bus|truck"], ...]} in 4K pixels."""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

MODEL = os.environ.get("DETECTOR", str(Path(__file__).parent.parent / "models/yolox_m.onnx"))
PROVIDERS = os.environ.get("PROVIDERS", "CUDAExecutionProvider,CoreMLExecutionProvider,CPUExecutionProvider").split(",")   # NVIDIA, Mac, any
Z, STEP, THR = 640, 520, 0.3
KEEP = {0: "person", 2: "car", 5: "bus", 7: "truck"}
_g, _s = [], []
for s in (8, 16, 32):
    n = Z // s
    y, x = np.mgrid[:n, :n]
    _g.append(np.stack([x, y], -1).reshape(-1, 2))
    _s.append(np.full((n * n, 1), s))
G, ST = np.concatenate(_g), np.concatenate(_s)


def session():
    if hasattr(ort, "preload_dlls"):
        ort.preload_dlls()                                  # makes the pip-installed CUDA libraries visible
    return ort.InferenceSession(MODEL, providers=[p for p in PROVIDERS if p in ort.get_available_providers()])


def piece(sess, a, ox, oy):
    """a: 640x640x3 RGB piece whose top-left corner is (ox, oy) in the picture"""
    o = sess.run(None, {"images": a[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
    xy, wh = (o[:, :2] + G) * ST, np.exp(o[:, 2:4]) * ST
    c = o[:, 5:].argmax(1)
    p = o[:, 4] * o[np.arange(len(o)), 5 + c]
    return [(float(x - w / 2 + ox), float(y - h / 2 + oy), float(x + w / 2 + ox), float(y + h / 2 + oy), float(q), KEEP[int(k)])
            for (x, y), (w, h), q, k in zip(xy, wh, p, c) if q > THR and int(k) in KEEP]


def merge(found, t=0.5):
    """drop doubles from overlapping pieces; people and vehicles never cancel each other"""
    out = []
    for b in sorted(found, key=lambda b: -b[4]):
        for q in out:
            if (q[5] == "person") == (b[5] == "person"):
                iw, ih = min(b[2], q[2]) - max(b[0], q[0]), min(b[3], q[3]) - max(b[1], q[1])
                if iw > 0 and ih > 0 and iw * ih > t * min((b[2] - b[0]) * (b[3] - b[1]), (q[2] - q[0]) * (q[3] - q[1])):
                    break
        else:
            out.append(b)
    return out


def detect(sess, im):
    a = np.asarray(im)
    h, w = a.shape[:2]
    found = []
    for y in sorted({min(y, h - Z) for y in range(0, h, STEP)}):
        for x in sorted({min(x, w - Z) for x in range(0, w, STEP)}):
            found += piece(sess, a[y:y + Z, x:x + Z], x, y)
    return [[*(round(v, 1) for v in b[:4]), round(b[4], 3), b[5]] for b in merge(found)]


if __name__ == "__main__":
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    done = json.loads(out.read_text()) if out.exists() else {}
    todo = [f for f in sorted(src.glob("*/*.jpg")) if (f.parent / "times.json").exists() and f"{f.parent.name}/{f.stem}" not in done]
    sess, t = session(), time.time()
    print(len(todo), "pictures to do,", len(done), "already done, using", sess.get_providers()[0], flush=True)
    with ThreadPoolExecutor(3) as ex:                       # decode ahead while the GPU works
        for i in range(0, len(todo), 12):
            for f, im in zip(todo[i:i + 12], ex.map(lambda f: Image.open(f).convert("RGB"), todo[i:i + 12])):
                done[f"{f.parent.name}/{f.stem}"] = detect(sess, im)
            tmp = out.with_suffix(".tmp")
            tmp.write_text(json.dumps(done))
            tmp.replace(out)                                # a stop in the middle loses at most 12 pictures
            print(f"{min(i + 12, len(todo))}/{len(todo)} in {time.time() - t:.0f}s", flush=True)
