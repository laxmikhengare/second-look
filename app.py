"""Second Look: the web API. Vercel finds `app` by name and serves public/ itself."""
import json, os, time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pydantic import BaseModel, Field

from guard import ask as asking, db, llm, tryit

app = FastAPI(title="Second Look", docs_url=None, redoc_url=None, openapi_url=None)
DB = Path(__file__).resolve().parent / "data/site.db"
ROOT = Path(__file__).resolve().parent
NIGHT = json.loads((ROOT / "simulated/night.json").read_text())
ZONES = {"real": {k: z["name"] for k, z in json.loads((ROOT / "site.json").read_text())["zones"].items()}, "simulated": {k: z["name"] for k, z in NIGHT["zones"].items()}}
CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"


@app.exception_handler(RequestValidationError)
def wrong_input(_, e):
    return JSONResponse({"error": "Please check what you typed. Times look like 10:43, a question or a frame may be at most 300 characters, and search words at most 100."}, 422)


@app.exception_handler(Exception)
def broken(_, e):
    print("error", type(e).__name__)                                  # never the message: it can hold a visitor's text
    return JSONResponse({"error": "Something went wrong here. Please try again."}, 500)


@app.get("/api/health")
def health():
    c = db.connect(DB)
    try:
        n = c.execute("SELECT count(*) FROM frames WHERE mode = 'real'").fetchone()[0]
        c.execute("SELECT count(*) FROM frames_fts WHERE words MATCH 'truck'").fetchone()
        return {"ok": True, "ai": "on" if os.environ.get("GEMINI_API_KEY") else "off", "frames": n, "search": "fts5"}
    finally:
        c.close()


@app.get("/api/search")
def search(mode: Literal["real", "simulated"] = "real", q: str = Query("", max_length=100), kind: str = Query("", max_length=20), zone: str = Query("", max_length=20),
           colour: str = Query("", max_length=20, pattern=r"^[A-Za-z-]*$"), start: str = Query("", alias="from", pattern=CLOCK + "|^$"), end: str = Query("", alias="to", pattern=CLOCK + "|^$"),
           limit: int = Query(24, ge=1, le=1000)):
    c = db.connect(DB)
    try:
        n, rows = db.search(c, mode, q.strip() or None, kind or None, colour or None, zone or None, start or None, end or None, limit)
        return {"total": n, "rows": [{"id": r["id"], "t": r["t"][11:19], "drone": r["drone"], "summary": r["summary"], "img": r["image"]} for r in rows]}
    finally:
        c.close()


# shortcut: counted in memory, so every copy of the server counts for itself. Google's free daily limit is the hard stop: this key cannot cost money.
SEEN = {}


def too_many(request, what, *limits):
    """limits: (how many, in how many seconds)"""
    who, now = (what, request.headers.get("x-real-ip") or (request.client.host if request.client else "?")), time.time()
    times = SEEN[who] = [t for t in SEEN.get(who, []) if now - t < limits[-1][1]]
    if len(SEEN) > 5000:
        SEEN.clear()
    if any(sum(now - t < s for t in times) >= n for n, s in limits):
        return JSONResponse({"error": "That is a lot of requests. Please try again in a minute."}, 429)
    times.append(now)


class Turn(BaseModel):
    question: str = Field(max_length=300)
    text: str = Field(max_length=1200)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    mode: Literal["real", "simulated"] = "real"
    history: list[Turn] = Field([], max_length=3)


@app.post("/api/ask")
def ask(q: Question, request: Request):
    stop = too_many(request, "ask", (5, 60), (40, 86400))
    if stop:
        return stop
    c = db.connect(DB)
    try:
        if not any(ch.isalnum() for ch in q.question):
            return {"status": "cant_tell", "text": "Please type a question in words.", "frames": [], "steps": [], "source": "search"}
        try:
            return {**asking.ask(q.question, c, q.mode, ZONES[q.mode], [t.model_dump() for t in q.history]), "source": "live"}
        except llm.AIOff:
            return {**asking.fallback(q.question, c, q.mode), "source": "search"}
    finally:
        c.close()


class Thing(BaseModel):
    kind: Literal["person", "car", "truck", "bus", "animal", "object", "other", "fire", "smoke"]
    count: int = Field(1, ge=1, le=999)
    colour: str | None = Field(None, max_length=20)
    detail: str | None = Field(None, max_length=60)
    doing: Literal["present", "loitering", "lying", "entering", "leaving", "parked", "walking", "running", "working", "staying"] = "present"
    zone: Literal["gate", "garage", "yard", "bay", "fence"] | None = None


class Typed(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    time: str = Field(pattern=CLOCK)
    place: Literal["gate", "garage", "yard", "bay", "fence"]
    battery: int = Field(80, ge=0, le=100)
    height_m: int = Field(42, ge=0, le=500)
    lost: bool = False
    things: list[Thing] = Field([], max_length=20)
    urgent: Literal["none", "fire", "smoke", "person_down", "weapon", "crash", "fight"] = "none"


class Frame(Typed):
    memory: list[Typed] = Field([], max_length=50)


@app.post("/api/frame")
def frame(f: Frame, request: Request):
    stop = too_many(request, "frame", (30, 60), (600, 86400))
    if stop:
        return stop
    return tryit.frame(f.model_dump(exclude={"memory", "things", "urgent"}), [m.model_dump() for m in f.memory], NIGHT)


if not os.environ.get("VERCEL"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent / "public", html=True))
