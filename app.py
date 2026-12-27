"""Second Look: the web API. Vercel finds `app` by name and serves public/ itself."""
import os, sqlite3

from fastapi import FastAPI

app = FastAPI(title="Second Look", docs_url=None, redoc_url=None, openapi_url=None)


def search_kind():
    try:
        with sqlite3.connect(":memory:") as c:
            c.execute("CREATE VIRTUAL TABLE t USING fts5(w)")
            c.execute("INSERT INTO t VALUES ('blue truck')")
            return "fts5" if c.execute("SELECT count(*) FROM t WHERE t MATCH 'truck'").fetchone()[0] else "like"
    except sqlite3.Error:
        return "like"


@app.get("/api/health")
def health():
    return {"ok": True, "ai": "on" if os.environ.get("GEMINI_API_KEY") else "off", "search": search_kind()}


if not os.environ.get("VERCEL"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory="public", html=True))
