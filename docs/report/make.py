"""Builds the report from report.md: Second-Look-report.docx (to edit) and Second-Look-report.pdf (to look at). Test numbers come from eval/results.json.
usage: python docs/report/make.py /path/to/chrome-headless-shell"""
import html, json, re, sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Cm, Pt, RGBColor
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
r, day = json.loads((ROOT / "eval/results.json").read_text()), json.loads((ROOT / "public/data/day.json").read_text())


def pct(x): return f"{round(x * 100)}%"


def results():
    out = ["| | False alarms | Stopped | Can't tell | Sent to a person | 95% range for stopped |", "|---|---|---|---|---|---|"]
    for k, name in (("evening", "Evening (the test)"), ("morning", "Morning (used for tuning)")):
        c = r[k]["counted"]; s = c["false_alarms_stopped"]
        out.append(f"| {name} | {s['n']} | {s['k']} of {s['n']} | {c['false_alarms_cant_tell']} | {c['false_alarms_sent']} | {pct(s['range95'][0])} to {pct(s['range95'][1])} |")
    e = r["evening"]; missing = [x for x in e["rows"] if len(x["runs"]) < 3 and not x["showcase"]]
    if missing:
        out += ["", f"**Not finished:** {len(missing)} more evening cases still miss one of their three checks and are not counted, because the free daily limit ran out."]
    third = [x for x in e["rows"] if x.get("third_by")]
    if third:
        out += ["", f"**Two models:** {len(third)} of the {3 * e['all']} evening checks were made by Claude Opus 5.6, because Gemini's free daily limit ran out. It did the third check of {len(third)} cases the next day, with the same instructions and limits. By then the first two answers were known."]
    return "\n".join(out)


def mistakes():
    word = {"cant_tell": "Can't tell", "send": "Sent to a person", "stop": "Stopped"}
    rows = [x for x in r["evening"]["rows"] if len(x["runs"]) == 3 and not x["showcase"] and x["status"] != "stop"]
    return "\n".join(["| Alert | Result | What was really there |", "|---|---|---|"] + [f"| {x['text']} | {word[x['status']]} | {x['note']} |" for x in rows])


md = (HERE / "report.md").read_text()
judged = [a for a in day["alerts"] if a["group"] == "judged"]
for k, v in {"frames": str(len(day["frames"])), "alerts": str(len(judged)), "one_sent": str(r["evening"]["counted_first_run_only"]["false_alarms_sent"]), "three_sent": str(r["evening"]["counted"]["false_alarms_sent"]), "three_cant": str(r["evening"]["counted"]["false_alarms_cant_tell"]), "results": results(), "mistakes": mistakes()}.items():
    md = md.replace("{{" + k + "}}", v)

blocks, lines = [], md.split("\n")
while lines:
    l = lines.pop(0)
    if not l.strip(): continue
    if l.startswith("#"): blocks.append((f"h{len(l) - len(l.lstrip('#'))}", l.lstrip("# ")))
    elif l.startswith("!["): blocks.append(("img", re.match(r"!\[(.*)\]\((.*)\)", l).groups()))
    elif l.startswith("{{YOU"): blocks.append(("you", l[2:-2].replace("YOU: ", "YOUR WORDS: ")))
    elif l.startswith("- "):
        items = [l[2:]]
        while lines and lines[0].startswith("- "): items.append(lines.pop(0)[2:])
        blocks.append(("ul", items))
    elif l.startswith("|"):
        rows = [l]
        while lines and lines[0].startswith("|"): rows.append(lines.pop(0))
        blocks.append(("table", [[c.strip() for c in x.strip("|").split("|")] for x in rows if not x.startswith("|---")]))
    else: blocks.append(("p", l))

ARCH = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 490" width="1000" height="490" font-family="Helvetica, Arial" font-size="17">
<rect width="1000" height="560" fill="#fff"/><defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z" fill="#444"/></marker></defs>
<text x="20" y="30" fill="#666">On the laptop, once per day of footage</text><text x="700" y="30" fill="#666">Online</text><line x1="670" y1="15" x2="670" y2="480" stroke="#bbb" stroke-dasharray="5 5"/>%s
<g stroke="#444" stroke-width="2" fill="none" marker-end="url(#a)"><path d="M155 114V148"/><path d="M155 224V258"/><path d="M290 296H343"/><path d="M485 258V224"/><path d="M485 148V114"/><path d="M485 334V398"/><path d="M155 334V398"/><path d="M620 436H703"/><path d="M620 76H640V400H703"/><path d="M835 398V334"/><path d="M835 258V224"/></g></svg>"""


def box(x, y, title, sub, fill="#f3f5f4"):
    return f'<rect x="{x}" y="{y}" width="270" height="76" rx="5" fill="{fill}" stroke="#555"/><text x="{x + 135}" y="{y + 32}" text-anchor="middle" font-weight="bold">{title}</text><text x="{x + 135}" y="{y + 56}" text-anchor="middle" font-size="14">{sub}</text>'


ARCH = ARCH % "".join([box(20, 38, "4K pictures, telemetry", "one picture about every 8 s"), box(20, 148, "Find and place", "people, vehicles, spot on the map"), box(20, 258, "Index (SQLite)", "every picture, by time and object"),
                       box(20, 398, "Descriptions", "one line per picture, by AI"), box(350, 258, "Rules", "plain code, in time order"), box(350, 148, "Second look (AI agent)", "zoom, same spot earlier, visible?", "#fff3d6"),
                       box(350, 38, "Decision", "needs a person, stopped, can't tell", "#dff3e6"), box(350, 398, "Drone and urgent alerts", "straight to a person"), box(710, 398, "Website data", "pictures, alerts, index copy"),
                       box(710, 258, "Website and API", "today, search, ask, try it, proof"), box(710, 148, "Guard or owner", "agrees or disagrees")])


def inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t); t = re.sub(r"\*(.+?)\*", r"<i>\1</i>", t)
    return re.sub(r"(https://\S+)", r'<a href="\1">\1</a>', t)


def runs(p, t):
    for part in re.split(r"(\*\*.+?\*\*|\*[^*]+?\*)", t):
        if part.startswith("**"): p.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and len(part) > 2: p.add_run(part[1:-1]).italic = True
        elif part: p.add_run(part)
    return p


def page():
    out = []
    for k, v in blocks:
        if k[0] == "h": out.append(f"<{k}>{inline(v)}</{k}>")
        elif k == "p": out.append(f"<p>{inline(v)}</p>")
        elif k == "you": out.append(f"<p><mark>[{inline(v)}]</mark></p>")
        elif k == "ul": out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in v) + "</ul>")
        elif k == "img": out.append(f'<figure><img class="{"tall" if "hydrant" in v[1] else ""}" src="{(HERE / v[1]).resolve().as_uri()}"><figcaption>{inline(v[0])}</figcaption></figure>')
        else: out.append("<table><tr>" + "".join(f"<th>{inline(c)}</th>" for c in v[0]) + "</tr>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in x) + "</tr>" for x in v[1:]) + "</table>")
    return "<!doctype html><meta charset=utf-8><title>Second Look</title><style>body{font:10.5pt/1.45 Helvetica,Arial;color:#111}h1{font-size:22pt;margin:0}h1+p{font-size:13pt;color:#444;margin-top:2pt}h2{font-size:14pt;margin:16pt 0 5pt;break-after:avoid}p,ul{margin:5pt 0}li{margin:2pt 0}table{border-collapse:collapse;width:100%;margin:7pt 0}tr{break-inside:avoid}th,td{border-bottom:1px solid #ccc;padding:4pt 6pt;text-align:left;vertical-align:top}th{border-color:#555}figure{margin:9pt 0;break-inside:avoid}img{max-width:100%;max-height:165pt}img[src*=arch]{max-height:215pt}img.tall{max-height:225pt}figcaption{font-size:9pt;color:#555}mark{background:#ffef8a;-webkit-print-color-adjust:exact}a{color:#0b57a4}</style>" + "".join(out)


def word():
    d = Document(); s = d.sections[0]; s.page_width, s.page_height = Cm(21), Cm(29.7); s.left_margin = s.right_margin = Cm(2.2); s.top_margin = s.bottom_margin = Cm(2)
    d.styles["Normal"].font.name = "Arial"; d.styles["Normal"].font.size = Pt(10.5)
    for n in ("Title", "Heading 1"): d.styles[n].font.name = "Arial"; d.styles[n].font.color.rgb = RGBColor(17, 17, 17)
    for k, v in blocks:
        if k == "h1": d.add_heading(v, 0)
        elif k[0] == "h": d.add_heading(v, 1)
        elif k == "p": runs(d.add_paragraph(), v)
        elif k == "you": d.add_paragraph().add_run(f"[{v}]").font.highlight_color = WD_COLOR_INDEX.YELLOW
        elif k == "ul":
            for x in v: runs(d.add_paragraph(style="List Bullet"), x)
        elif k == "img":
            d.add_picture(str((HERE / v[1]).resolve()), width=Cm(9 if "hydrant" in v[1] else 11.5 if "crew" in v[1] else 16.5)); c = d.add_paragraph(); c.add_run(v[0]).font.size = Pt(9)
        else:
            t = d.add_table(len(v), len(v[0]), style="Light Grid")
            for i, row in enumerate(v):
                for j, c in enumerate(row): p = t.cell(i, j).paragraphs[0]; runs(p, c if i else f"**{c}**" if c else "")
            d.add_paragraph()
    d.save(HERE / "Second-Look-report.docx")


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=sys.argv[1], timeout=20000)
    q = b.new_page(viewport={"width": 1000, "height": 490}, device_scale_factor=2); q.set_content(f"<style>body{{margin:0}}</style>{ARCH}"); q.screenshot(path=HERE / "architecture.png")
    (HERE / "preview.html").write_text(page()); q.goto((HERE / "preview.html").as_uri()); q.pdf(path=HERE / "Second-Look-report.pdf", format="A4", margin={k: "18mm" for k in ("top", "bottom", "left", "right")}); b.close()
(HERE / "preview.html").unlink()
word()
print("words", len(re.sub(r"[|*#-]", " ", md).split()), "| yours to write:", sum(k == "you" for k, _ in blocks))
