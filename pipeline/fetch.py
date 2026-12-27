"""Get every full picture (keyframe) of the MEVA drone clips without downloading the whole 28 GB file.
usage: python fetch.py clips.txt OUT_DIR [clip-name-part ...]     e.g. python fetch.py clips.txt work/frames 11-04-10
Writes OUT_DIR/<start>/<frame number>.jpg (3840x2160) and OUT_DIR/<start>/times.json {frame number: seconds from clip start}."""
import http.client, json, os, struct, subprocess, sys, tempfile, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URL = "https://s3.amazonaws.com/mevadata-public-01/uav-drop-01/meva-uav-drop-01.tar"
FPS = 30000 / 1001


def rng(a, b, tries=12):
    for n in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(URL, headers={"Range": f"bytes={a}-{b}"}), timeout=60)
            d = r.read()
            if r.status == 206 and len(d) == b - a + 1:
                return d
        except (OSError, http.client.HTTPException):          # HTTPException: the connection closed halfway through
            pass
        time.sleep(4)
    raise SystemExit(f"network: could not read bytes {a}-{b}")


def boxes(b, i, end):
    while i + 8 <= end:
        n, h = int.from_bytes(b[i:i + 4], "big"), 8
        if n == 1:
            n, h = int.from_bytes(b[i + 8:i + 16], "big"), 16
        if n < h:
            return
        yield b[i + 4:i + 8], i + h, i + n
        i += n


def find(b, i, end, path):
    for t, s, e in boxes(b, i, end):
        if t == path[0]:
            return (s, e) if len(path) == 1 else find(b, s, e, path[1:])


def table(b, stbl, name, fmt, skip=8):
    r = find(b, *stbl, [name])
    if not r:
        return []
    n, w = int.from_bytes(b[r[0] + skip - 4:r[0] + skip], "big"), struct.calcsize(">" + fmt)
    return [struct.unpack_from(">" + fmt, b, r[0] + skip + k * w) for k in range(n)]


def keyframes(tail):
    """[(sample index, offset in the mp4, size)] of every keyframe, read from the index at the end of the clip."""
    m = tail.rfind(b"moov") - 4
    stbl = find(tail, m, len(tail), [b"moov", b"trak", b"mdia", b"minf", b"stbl"])
    sizes = [x[0] for x in table(tail, stbl, b"stsz", "I", skip=12)]
    chunks = table(tail, stbl, b"co64", "Q") or table(tail, stbl, b"stco", "I")
    runs, keys = table(tail, stbl, b"stsc", "III"), {k[0] - 1 for k in table(tail, stbl, b"stss", "I")}
    out, i, r = [], 0, 0
    for c, (pos,) in enumerate(chunks, 1):
        while r + 1 < len(runs) and runs[r + 1][0] <= c:
            r += 1
        for _ in range(runs[r][1]):
            if i in keys:
                out.append((i, pos, sizes[i]))
            pos += sizes[i]
            i += 1
    return out


def clip(name, a, z, out):
    start = name.split(".")[0] + "." + name.split(".")[1]          # 2018-03-07.11-04-10
    d = Path(out) / start
    if (d / "times.json").exists():
        return f"{start}: already here"
    d.mkdir(parents=True, exist_ok=True)
    tail = rng(max(a, z - 700_000), z)
    ks = keyframes(tail)
    with ThreadPoolExecutor(4) as ex:                              # 4 connections are ~3x faster than 1
        parts = list(ex.map(lambda k: rng(a + k[1], a + k[1] + k[2] - 1), ks))
    with tempfile.NamedTemporaryFile(suffix=".mp4", dir=out) as f:  # sparse copy: only index + keyframes are real
        f.write(rng(a, a + 4095))
        for (_, pos, _), p in zip(ks, parts):
            f.seek(pos)
            f.write(p)
        f.seek(z - a + 1 - len(tail))
        f.write(tail)
        f.flush()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-discard", "nokey", "-i", f.name, "-map", "0:v:0",
                        "-fps_mode", "passthrough", "-q:v", "3", str(d / "t%05d.jpg")], check=True)
    got = sorted(d.glob("t*.jpg"))
    if len(got) != len(ks):
        raise SystemExit(f"{start}: expected {len(ks)} pictures, got {len(got)}")
    for g, (i, _, _) in zip(got, ks):
        g.rename(d / f"{i:06d}.jpg")
    (d / "times.json").write_text(json.dumps({f"{i:06d}": round(i / FPS, 2) for i, _, _ in ks}))
    return f"{start}: {len(ks)} pictures"


if __name__ == "__main__":
    lst, out, want = sys.argv[1], sys.argv[2], sys.argv[3:]
    os.makedirs(out, exist_ok=True)
    todo = [l.split() for l in open(lst) if l.strip() and not l.startswith("#")]
    todo = [l for l in todo if not want or any(w in l[0] for w in want)]
    t = time.time()
    with ThreadPoolExecutor(4) as ex:                              # 4 clips at a time, 4 connections each
        for r in ex.map(lambda l: clip(l[0], *map(int, l[2].split("-")), out), todo):
            print(r, f"({time.time() - t:.0f}s)", flush=True)
