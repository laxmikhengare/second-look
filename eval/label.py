"""A small page on this computer for labelling alerts by hand, before any AI verdict is shown.
usage: python -m eval.label      then open http://localhost:8200"""
import datetime as dt, json, os
from pathlib import Path

import numpy as np
import uvicorn
from fastapi import Body, FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse

from guard import db, look

ROOT = Path(__file__).resolve().parent.parent
FILE = Path(os.environ.get("LABELS", ROOT / "eval/labels.json"))
site = json.loads((ROOT / "site.json").read_text())
c = db.connect()
P = {f["id"]: {"t": dt.datetime.fromisoformat(f["t"]), "drone": f["drone"], "path": ROOT / f"work/frames/{f['clip']}/{f['frame_no']:06d}.jpg", "H": np.array(json.loads(f["H"])) if f["H"] else None}
     for f in c.execute("SELECT * FROM frames WHERE mode = 'real'")}
app = FastAPI()


def cases():
    out = []
    for h in ("morning", "evening"):
        f = ROOT / f"eval/cases_{h}.json"
        out += [{**a, "half": h} for a in json.loads(f.read_text())] if f.exists() else []
    return out


def labels():
    return json.loads(FILE.read_text()) if FILE.exists() else {}


@app.get("/list")
def listing():
    l = labels()
    return [{"key": a["key"], "text": a["text"], "zone": site["zones"][a["zone"]]["name"], "normal": site["zones"][a["zone"]]["normal"], "seen": a["seen"], "watchable": a["watchable"], "half": a["half"],
             "label": l.get(a["key"], {}).get("label"), "note": l.get(a["key"], {}).get("note", "")} for a in cases()]


@app.get("/pic/{n}/{what}")
def pic(n: int, what: str):
    a = dict(cases()[n])
    for k in ("raised_at", "t_from", "t_to"):
        a[k] = dt.datetime.fromisoformat(a[k])
    a["facts"] = ""
    k = look.Look(a, P, site, None, None)
    if what == "earlier":
        minutes = max(5, round((a["raised_at"] - a["t_from"]).total_seconds() / 60) + 3)
        _, im = k.same_spot(a["x"] / look.S, a["y"] / look.S, minutes)
        if im is None:
            raise HTTPException(404)
    else:
        im = k.first()[1 if what == "overview" else 3]
    return Response(look.jpeg(im), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.post("/save")
def save(key: str = Body(), label: str = Body(), note: str = Body("")):
    if label not in "ABC" or key not in {a["key"] for a in cases()}:
        raise HTTPException(400)
    l = labels()
    l[key] = {"label": label, "note": note[:300], "at": dt.datetime.now().isoformat(timespec="seconds")}
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(l, indent=1))
    tmp.replace(FILE)
    return {"done": len(l)}


@app.get("/", response_class=HTMLResponse)
def page():
    return """<!doctype html><html lang=en><meta charset=utf-8><title>Label the alerts</title><style>
body{background:#101311;color:#E9ECE8;font:17px/1.45 system-ui;margin:0;padding:14px 20px}h1{font-size:22px;margin:4px 0}.q{color:#A3ABA5}img{display:block;max-width:100%;background:#181C19}
.g{display:grid;grid-template-columns:1fr 1fr;gap:12px}button{font:inherit;color:inherit;background:#181C19;border:1px solid #56605a;border-radius:4px;padding:10px 14px;cursor:pointer;margin:0 6px 6px 0}
button.on{background:#FFB020;color:#101311}input{font:inherit;background:#181C19;color:inherit;border:1px solid #56605a;border-radius:4px;padding:9px;width:320px}.bar{position:sticky;top:0;background:#101311;padding:8px 0;z-index:2}</style>
<div class=bar><span id=n class=q></span><h1 id=t></h1><div class=q id=r></div><div style="margin-top:8px">
<button data-l=A>A &nbsp;A guard should hear about this</button><button data-l=B>B &nbsp;No need, I can see why</button><button data-l=C>C &nbsp;Can't tell from these pictures</button>
<input id=note placeholder="Why? (optional)" aria-label="Why, optional"> <button id=p>&larr; Back</button><button id=x>Next &rarr;</button></div></div>
<div class=g><div><p class=q>Close-up at the moment of the alert</p><img id=z alt="close-up"></div><div><p class=q>Whole picture (red circle = the spot)</p><img id=o alt="overview"></div></div>
<p class=q>The same spot earlier, oldest first</p><img id=e alt="same spot earlier">
<script>let L=[],i=0;const $=q=>document.getElementById(q);
async function load(){L=await(await fetch('/list')).json();i=Math.max(0,L.findIndex(a=>!a.label));if(L.length&&L.every(a=>a.label))i=L.length-1;show()}
function show(){const a=L[i],d=L.filter(a=>a.label).length;$('n').textContent=`Alert ${i+1} of ${L.length} (${a.half}). ${d} labelled${d==L.length?'. All done, thank you!':''}`;$('t').textContent=a.text;
$('r').textContent=`House rule for ${a.zone}: ${a.normal} Seen in ${a.seen} of ${a.watchable} pictures.`;$('note').value=a.note;
document.querySelectorAll('[data-l]').forEach(b=>b.classList.toggle('on',b.dataset.l==a.label));$('z').src=`/pic/${i}/zoom`;$('o').src=`/pic/${i}/overview`;$('e').src=`/pic/${i}/earlier`;scrollTo(0,0)}
function go(d){i=Math.min(L.length-1,Math.max(0,i+d));show()}
async function mark(l){const a=L[i];a.note=$('note').value;const r=await fetch('/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:a.key,label:l,note:a.note})});
if(!r.ok){alert('Not saved, please try again');return}a.label=l;i<L.length-1?go(1):show()}
document.querySelectorAll('[data-l]').forEach(b=>b.onclick=()=>mark(b.dataset.l));$('p').onclick=()=>go(-1);$('x').onclick=()=>go(1);
onkeydown=e=>{if(e.target.id=='note'||e.metaKey||e.ctrlKey)return;const k=e.key.toUpperCase();if('ABC'.includes(k)&&k.length==1)mark(k);if(e.key=='ArrowLeft')go(-1);if(e.key=='ArrowRight')go(1)};load()</script>"""


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8200)), log_level="warning")
