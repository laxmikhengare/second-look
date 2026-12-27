"""The only place that calls an AI model (Google Gemini): pacing, retries, a call and cost log, and one error type.
The key comes from GEMINI_API_KEY, or on the laptop from ../.env. It is never printed."""
import json, os, threading, time
from pathlib import Path

from google import genai
from google.genai import errors, types

MODEL = os.environ.get("GUARD_MODEL", "gemini-3.5-flash-lite")
PRICE = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.1-flash-lite": (0.25, 1.50)}   # paid price, $ per million tokens in/out; we use the free tier
ROOT = Path(__file__).resolve().parent.parent
LOG = None if os.environ.get("VERCEL") else ROOT / "work/ai_calls.jsonl"
PER_MINUTE = int(os.environ.get("GUARD_RPM", "12"))
_lock, _sent, _client = threading.Lock(), [], None


class AIOff(Exception):
    """no key, no quota left, or the service is down: callers must stay useful without AI"""


def key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    f = ROOT.parent / ".env"
    for line in f.read_text().splitlines() if f.exists() else []:
        if line.startswith("GEMINI_API_KEY=") and line.split("=", 1)[1].strip():
            return line.split("=", 1)[1].strip()
    raise AIOff("no key")


def client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=key(), http_options=types.HttpOptions(timeout=45_000))
    return _client


def pace():
    """wait until one more call fits in the per-minute limit"""
    while True:
        with _lock:
            now = time.time()
            _sent[:] = [t for t in _sent if now - t < 60]
            if len(_sent) < PER_MINUTE:
                _sent.append(now)
                return
            wait = 60 - (now - _sent[0]) + 0.1
        time.sleep(wait)


def log(**row):
    if LOG:
        LOG.parent.mkdir(exist_ok=True)
        with _lock, LOG.open("a") as f:
            f.write(json.dumps(row) + "\n")


TRIES = int(os.environ.get("GUARD_TRIES", "2" if os.environ.get("VERCEL") else "7"))   # offline work can wait for a busy service, a visitor cannot


def call(contents, config, purpose, ref="", model=None, tries=TRIES):
    """one model call -> (response, info). Raises AIOff when the model cannot be used."""
    model = model or MODEL
    for n in range(tries):
        pace()
        t = time.time()
        try:
            r = client().models.generate_content(model=model, contents=contents, config=config)
        except errors.APIError as e:
            log(at=time.strftime("%Y-%m-%dT%H:%M:%S"), purpose=purpose, ref=ref, model=model, seconds=round(time.time() - t, 2), error=f"{e.code} {str(e.message)[:200]}")
            if e.code == 429 and "PerDay" in str(e.details):
                raise AIOff("daily free limit reached") from e
            if e.code not in (429, 500, 503, 504) or n == tries - 1:
                raise AIOff(f"model error {e.code}") from e
            time.sleep(20 if e.code == 429 else min(2 * 2 ** n, 20))
            continue
        except Exception as e:                                       # timeouts and broken connections come from the http library
            log(at=time.strftime("%Y-%m-%dT%H:%M:%S"), purpose=purpose, ref=ref, model=model, seconds=round(time.time() - t, 2), error=type(e).__name__)
            if n == tries - 1:
                raise AIOff("no answer from the model") from e
            continue
        u = r.usage_metadata
        i, o = u.prompt_token_count or 0, (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)
        p = PRICE.get(model, (0, 0))
        info = dict(model=model, input_tokens=i, output_tokens=o, paid_price_usd=round((i * p[0] + o * p[1]) / 1e6, 6), seconds=round(time.time() - t, 2),
                    stop_reason=str(r.candidates[0].finish_reason) if r.candidates else "blocked")
        log(at=time.strftime("%Y-%m-%dT%H:%M:%S"), purpose=purpose, ref=ref, **info)
        return r, info
