"""Second Look: the web API. Vercel finds `app` by name and serves public/ itself."""
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from guard import db

app = FastAPI(title="Second Look", docs_url=None, redoc_url=None, openapi_url=None)
DB = Path(__file__).resolve().parent / "data/site.db"
CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"


@app.exception_handler(RequestValidationError)
def wrong_input(_, e):
    return JSONResponse({"error": "Please check what you typed. Times look like 10:43, and words may be at most 100 characters."}, 422)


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


if not os.environ.get("VERCEL"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent / "public", html=True))
