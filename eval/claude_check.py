"""The checks that Gemini's free daily limit left open, done by Claude: same frozen instructions, tools and limits (guard/look.py), another model.
usage: pip install anthropic, then python -m eval.claude_check      -> work/looks/evening/<case>/run3.json. ANTHROPIC_API_KEY comes from the environment or ../.env"""
import base64, json, os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as O

from guard import db, llm
from pipeline import run_looks

MODEL = "claude-opus-5-6"
PRICE = dict(input_tokens=4, cache_creation_input_tokens=5, cache_read_input_tokens=0.2, output_tokens=20)      # $ per million tokens
LAST = "No rounds left. Call give_verdict now."


def picture(blob):
    return {"type": "image", "source": {"type": "base64", "media_type": blob.mime_type, "data": base64.b64encode(blob.data).decode()}}


def block(p):
    """one part in Google's form -> one block in Anthropic's form"""
    if p.text is not None:
        return {"type": "text", "text": p.text}
    if p.inline_data:
        return picture(p.inline_data)
    f = p.function_response
    text = f.response.get("result", f.response.get("error"))
    return {"type": "tool_result", "tool_use_id": f.id, "is_error": "error" in f.response, "content": [{"type": "text", "text": text}] + [picture(x.inline_data) for x in f.parts or []]}


def caller(client):
    """a stand-in for llm.call that asks Claude"""
    def call(contents, config, purpose, ref="", model=None, **_):
        forced = config.tool_config.function_calling_config.allowed_function_names
        if forced:                                                    # this model cannot be forced to use one tool, so it is told. Kept in the history: earlier messages must never change
            contents[-1].parts.append(llm.types.Part.from_text(text=LAST))
        tools = [{"name": t.name, "description": t.description, "input_schema": t.parameters_json_schema} for t in config.tools[0].function_declarations]
        cost = 0
        for _ in range(3):
            messages = [c if isinstance(c, dict) else {"role": "user", "content": [block(p) for p in c.parts]} for c in contents]
            r = client.messages.create(model=MODEL, max_tokens=16000, system=config.system_instruction, tools=tools, messages=messages, output_config={"effort": "medium"}, cache_control={"type": "ephemeral"})
            cost += sum((getattr(r.usage, k, 0) or 0) * v for k, v in PRICE.items()) / 1e6
            if r.stop_reason in ("refusal", "max_tokens"):            # no other model steps in: every answer must come from the model we name
                raise llm.AIOff(f"model error {r.stop_reason}")
            calls = [O(id=b.id, name=b.name, args=b.input) for b in r.content if b.type == "tool_use"]
            answer = {"role": "assistant", "content": r.content}
            if calls:
                break
            contents += [answer, llm.types.Content(role="user", parts=[llm.types.Part.from_text(text="Use one of the tools.")])]
        return O(function_calls=calls, candidates=[O(content=answer)]), {"paid_price_usd": cost, "stop_reason": r.stop_reason}
    return call


def main():
    import anthropic
    env = run_looks.ROOT.parent / ".env"
    key = os.environ.get("ANTHROPIC_API_KEY") or next(l.split("=", 1)[1].strip().strip("\"'") for l in env.read_text().splitlines() if l.startswith("ANTHROPIC_API_KEY="))
    llm.call = caller(anthropic.Anthropic(api_key=key, timeout=120))
    site, pics = json.loads((run_looks.ROOT / "site.json").read_text()), run_looks.load_pictures(db.connect())
    open_ = {r["id"] for r in json.loads((run_looks.ROOT / "eval/results.json").read_text())["evening"]["rows"] if len(r["runs"]) < 3}
    todo = [a for a in run_looks.cases("evening", site) if a["id"] in open_ and not (run_looks.folder("evening", a) / "run3.json").exists()]
    with ThreadPoolExecutor(3) as ex:
        for a, r in zip(todo, ex.map(lambda a: run_looks.one("evening", a, 3, pics, site), todo)):
            print(a["id"], r["verdict"], "|", a["text"], "|", r.get("what_i_see"), "|", r.get("reason") or r.get("failed"), "|", r.get("overruled") or "", "|", [s["tool"] for s in r["steps"]], f"{r['seconds']}s ${r['paid_price_usd']}", flush=True)


if __name__ == "__main__":
    main()
