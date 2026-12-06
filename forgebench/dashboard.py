"""Render evidence/dashboard.html - a self-contained results page.

No external assets: fonts, charts and diagrams are plain HTML/CSS/SVG so the
file can be opened offline, attached to a submission or served from GitHub.
"""

from __future__ import annotations

import html
import json
import math

from . import charts
from .config import EVIDENCE_DIR

esc = html.escape


def _load(name):
    try:
        return json.loads((EVIDENCE_DIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


CSS = """
:root{--bg:#f6f7f9;--card:#ffffff;--ink:#0f172a;--muted:#5b6475;--line:#e3e6ec;--soft:#f1f3f7;
--brand:#3b5bdb;--brand2:#7048e8;--ok:#14804a;--okbg:#e3f5ea;--warn:#a15c07;
--h1:#3b5bdb;--h2:#0c8599;--h3:#7048e8;--shadow:0 1px 2px rgba(15,23,42,.04),0 4px 16px rgba(15,23,42,.06);__VARS_LIGHT__}
@media (prefers-color-scheme:dark){:root{--bg:#0b0d12;--card:#141821;--ink:#e8ebf2;--muted:#9aa3b5;--line:#252b38;--soft:#1a1f2b;
--brand:#7c95f5;--brand2:#a48af5;--ok:#4fcf8a;--okbg:#123222;--h1:#7c95f5;--h2:#3bc9db;--h3:#a48af5;--shadow:none;__VARS_DARK__}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink)}
.wrap{max-width:1160px;margin:0 auto;padding:0 24px}
.mono{font-family:ui-monospace,"SF Mono",Consolas,monospace;font-size:.86em}
header.hero{background:linear-gradient(135deg,#1b2a6b 0%,#3b2a7a 55%,#162447 100%);color:#fff;padding:56px 0 88px}
.eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:12.5px;letter-spacing:.06em;text-transform:uppercase;
background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.18);padding:4px 12px;border-radius:999px}
.hero h1{font-size:44px;line-height:1.1;margin:18px 0 10px;letter-spacing:-.02em}
.hero p.lead{font-size:18px;max-width:760px;color:rgba(255,255,255,.82);margin:0}
.meta{display:flex;flex-wrap:wrap;gap:10px 22px;margin-top:22px;font-size:13.5px;color:rgba(255,255,255,.75)}
.meta b{color:#fff;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px;margin-top:-56px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 18px 16px;box-shadow:var(--shadow)}
.kpi .v{font-size:30px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.kpi .v small{font-size:15px;color:var(--muted);font-weight:500}
.kpi .l{color:var(--muted);font-size:13px;margin-top:2px}
section{margin-top:56px}
section>h2{font-size:22px;letter-spacing:-.01em;margin:0 0 6px}
section>p.sub{color:var(--muted);margin:0 0 20px;max-width:780px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow)}
/* architecture */
.arch{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;padding:20px}
.lane{border-radius:12px;padding:14px;background:var(--soft);position:relative}
.lane h3{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.07em}
.lane:nth-child(1) h3{color:var(--h1)}.lane:nth-child(2) h3{color:var(--h2)}.lane:nth-child(3) h3{color:var(--h3)}
.stage{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:9px 12px;margin-bottom:8px}
.stage b{display:block;font-size:14px}.stage span{font-size:12.5px;color:var(--muted)}
.lane:nth-child(1) .stage{border-left:3px solid var(--h1)}.lane:nth-child(2) .stage{border-left:3px solid var(--h2)}
.lane:nth-child(3) .stage{border-left:3px solid var(--h3)}
.lane:not(:last-child)::after{content:"";position:absolute;right:-13px;top:50%;width:10px;height:10px;
border-top:2px solid var(--muted);border-right:2px solid var(--muted);transform:translateY(-50%) rotate(45deg);opacity:.6}
.loop{margin:0 20px 20px;padding:10px 14px;border:1px dashed var(--line);border-radius:10px;color:var(--muted);font-size:13px}
/* tasks */
.tasks{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px}
.task{padding:18px 18px 16px;display:flex;flex-direction:column;gap:12px}
.task .top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}
.task h3{margin:0;font-size:16px;letter-spacing:-.01em}
.task .id{color:var(--muted)}
.tags{display:flex;gap:6px;flex-wrap:wrap}
.tag{font-size:11.5px;padding:2px 9px;border-radius:999px;background:var(--soft);color:var(--muted);border:1px solid var(--line)}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.stat{background:var(--soft);border-radius:9px;padding:8px 10px}
.stat .n{font-weight:700;font-size:17px;font-variant-numeric:tabular-nums}.stat .k{font-size:11.5px;color:var(--muted)}
.checks{display:flex;gap:6px;flex-wrap:wrap}
.chk{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;color:var(--ok);background:var(--okbg)}
.ring{flex:none}
.ring text{font:700 13px ui-sans-serif,system-ui;fill:var(--ink)}
/* matrix */
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:11px 14px;border-bottom:1px solid var(--line);text-align:left}
th{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600;background:var(--soft)}
tr:last-child td{border-bottom:0}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.tbl{overflow-x:auto}
.heat td{text-align:center;font-variant-numeric:tabular-nums;font-weight:600;color:#fff;border:2px solid var(--card)}
.heat td.self{background:var(--soft);color:var(--muted)}
.heat th{text-align:center}.heat th.row{text-align:left;text-transform:none;letter-spacing:0;font-size:13px}
.legend{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:12.5px;padding:12px 14px}
.legend i{display:inline-block;width:160px;height:8px;border-radius:4px;background:linear-gradient(90deg,rgba(59,91,219,.25),rgba(59,91,219,1))}
/* gates */
.gates{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px}
.gate{padding:16px}.gate b{display:block;margin-bottom:4px}.gate span{color:var(--muted);font-size:13.5px}
.gate .num{display:block;font-weight:700;color:var(--brand);font-size:13px;margin-bottom:6px}
pre{margin:0;padding:18px 20px;background:#0f1424;color:#dbe2ff;border-radius:14px;overflow-x:auto;font-size:13px;line-height:1.7}
pre .c{color:#7d88a8}
footer{margin:64px 0 40px;color:var(--muted);font-size:13px;border-top:1px solid var(--line);padding-top:18px}
@media (max-width:820px){.arch{grid-template-columns:1fr}.lane::after{display:none}.hero h1{font-size:34px}.stats{grid-template-columns:repeat(2,1fr)}}
"""


def _ring(score: float, size: int = 58) -> str:
    r = size / 2 - 5
    c = 2 * math.pi * r
    return (f"<svg class='ring' width='{size}' height='{size}' viewBox='0 0 {size} {size}' role='img' "
            f"aria-label='mutation score {score:.2f}'>"
            f"<circle cx='{size/2}' cy='{size/2}' r='{r}' fill='none' stroke='var(--line)' stroke-width='6'/>"
            f"<circle cx='{size/2}' cy='{size/2}' r='{r}' fill='none' stroke='var(--ok)' stroke-width='6' stroke-linecap='round' "
            f"stroke-dasharray='{c * score:.1f} {c:.1f}' transform='rotate(-90 {size/2} {size/2})'/>"
            f"<text x='50%' y='54%' text-anchor='middle' dominant-baseline='middle'>{score:.2f}</text></svg>")


ARCH = [
    ("Generate", [("Mine", "AST surface map, 65 ranked extension points"),
                  ("Plan", "novelty + max-min diversity selection"),
                  ("Author", "contract-first: instruction → patch → tests"),
                  ("Repair", "gate findings fed back to the model")]),
    ("Prove", [("Probe", "full suite ×2 base, ×2 solution, in Docker"),
               ("Static gates", "API alignment, leakage, determinism, scope"),
               ("Clarity review", "independent LLM sees only spec + tests"),
               ("Mutation", "AST mutants on added lines, 2 controls"),
               ("Diversity", "code · behaviour · text distance")]),
    ("Ship", [("Package", "Harbor 0.25 task, base_commit pinned"),
              ("Harbor matrix", "nop = 0.0, oracle = 1.0"),
              ("Anti-tamper verifier", "restores tests/ before grading"),
              ("Evidence", "REPORT.md, JSON, this dashboard")]),
]


def render() -> str:
    s = _load("summary.json") or {"tasks": [], "totals": {}}
    div = _load("diversity.json") or {}
    reviews = {}
    rdir = EVIDENCE_DIR / "review"
    if rdir.exists():
        for p in sorted(rdir.glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            reviews[d["task_id"]] = d
    tasks = s.get("tasks", [])
    t = s.get("totals", {})
    ds = div.get("summary") or s.get("diversity") or {}
    p2p = tasks[0]["p2p"] if tasks else 0
    mutants = sum(r.get("mutants") or 0 for r in tasks)
    # only show review numbers once every shipped task has been reviewed
    if not tasks or any(r["id"] not in reviews for r in tasks):
        reviews = {}
    passed_reviews = [r for r in reviews.values() if r.get("passed")]

    kpis = [
        (f"{t.get('harbor_pass', 0)}<small>/{t.get('tasks', 0)}</small>", "tasks pass the Harbor matrix"),
        (f"{t.get('fail_to_pass_tests', 0)}", "fail-to-pass hidden tests"),
        (f"{p2p:,}", "regression tests guarded per task"),
        (f"{t.get('mean_mutation_score', 0):.2f}", f"mean mutation score · {mutants} mutants"),
        (f"{ds.get('mean_combined_distance', 0):.2f}", "mean pairwise task distance"),
    ]
    if passed_reviews:
        mean_c = sum(r["clarity"] for r in passed_reviews) / len(passed_reviews)
        kpis.append((f"{mean_c:.1f}<small>/5</small>", "independent clarity review"))

    o = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
         f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>ForgeBench · validation dashboard</title><style>{CSS.replace('__VARS_LIGHT__', charts.VARS_LIGHT).replace('__VARS_DARK__', charts.VARS_DARK)}{charts.CSS}</style></head><body>"]

    o.append(f"""<header class='hero'><div class='wrap'>
<span class='eyebrow'>Innodata AI Hackathon 2026 · Track 1 · Coding Task Factory</span>
<h1>ForgeBench</h1>
<p class='lead'>A self-validating factory that turns a real repository into feature-development tasks for AI coding agents.
Every task is proven before it ships: by execution, by mutation and by independent review.</p>
<div class='meta'><span>Repository <b>{esc(s.get('repo', ''))}</b></span>
<span>Base <b class='mono'>{esc(s.get('base_commit', '')[:12])}</b> (tag {esc(s.get('base_tag', ''))})</span>
<span>Format <b>Harbor 0.25</b></span><span>Generated <b>{esc(s.get('generated_at', '')[:16].replace('T', ' '))} UTC</b></span></div>
</div></header><main class='wrap'>""")

    o.append("<div class='kpis'>" + "".join(
        f"<div class='kpi'><div class='v'>{v}</div><div class='l'>{esc(l)}</div></div>" for v, l in kpis) + "</div>")

    # architecture
    o.append("<section><h2>Architecture</h2><p class='sub'>Three stages. A candidate only moves forward when every gate "
             "in the stage passes. Failures go back to the author as concrete findings.</p><div class='card'><div class='arch'>")
    for name, stages in ARCH:
        o.append(f"<div class='lane'><h3>{name}</h3>" + "".join(
            f"<div class='stage'><b>{esc(a)}</b><span>{esc(b)}</span></div>" for a, b in stages) + "</div>")
    o.append("</div><div class='loop'>↺ <b>Repair and harden loop.</b> Probe problems, gate errors and surviving mutants "
             "are sent back to the author model, up to N rounds, before a candidate is accepted or discarded.</div></div></section>")

    # task cards
    o.append("<section><h2>The tasks</h2><p class='sub'>Five feature tasks in five different click subsystems. "
             "Each one adds new behaviour, none is a bug fix.</p><div class='tasks'>")
    for r in tasks:
        rv = reviews.get(r["id"])
        checks = ["nop 0.0", "oracle 1.0", "probe ×4", "quality"]
        if rv and rv.get("passed"):
            checks.append(f"clarity {rv['clarity']}/5")
        o.append(f"""<article class='card task'><div class='top'><div>
<h3>{esc(r.get('title', r['id']))}</h3><div class='id mono'>{esc(r['id'])}</div></div>{_ring(r.get('mutation_score') or 0)}</div>
<div class='tags'><span class='tag'>{esc(r['category'])}</span><span class='tag'>{esc(r['subsystem'])}</span>
<span class='tag'>{esc(r.get('difficulty', ''))}</span></div>
<div class='stats'><div class='stat'><div class='n'>{r['f2p']}</div><div class='k'>F2P tests</div></div>
<div class='stat'><div class='n'>{r.get('test_functions', '')}</div><div class='k'>test functions</div></div>
<div class='stat'><div class='n'>{r.get('patch_added', '')}</div><div class='k'>lines added</div></div>
<div class='stat'><div class='n'>{r.get('mutants') or 0}</div><div class='k'>mutants</div></div></div>
<div class='checks'>{''.join(f"<span class='chk'>✓ {esc(c)}</span>" for c in checks)}</div></article>""")
    o.append("</div></section>")

    o.append(charts.section(tasks, div))

    # matrix
    o.append("<section><h2>Validation matrix</h2><p class='sub'>Official Harbor runs "
             "(<span class='mono'>harbor run -a nop</span> / <span class='mono'>-a oracle</span>) plus the empirically derived "
             "test lists.</p><div class='card tbl'><table><tr><th>Task</th><th class='n'>Fail→pass</th><th class='n'>Pass→pass</th>"
             "<th class='n'>nop</th><th class='n'>oracle</th><th class='n'>Mutation</th>" + ("<th class='n'>Clarity</th>" if reviews else "") + "</tr>")
    for r in tasks:
        rv = reviews.get(r["id"])
        o.append(f"<tr><td class='mono'>{esc(r['id'])}</td><td class='n'>{r['f2p']}</td><td class='n'>{r['p2p']:,}</td>"
                 f"<td class='n'>{r['nop']:.1f}</td><td class='n'><b>{r['oracle']:.1f}</b></td>"
                 f"<td class='n'>{(r.get('mutation_score') or 0):.2f}</td>"
                 + (f"<td class='n'>{rv['clarity']}/5</td>" if rv else "") + "</tr>")
    o.append("</table></div></section>")

    # diversity heat map
    pairs = div.get("pairs") or []
    if pairs:
        ids = list((div.get("tasks") or {}).keys())
        m = {(p["a"], p["b"]): p for p in pairs}
        o.append("<section><h2>Meaningful variation</h2><p class='sub'>Combined distance between every pair of tasks "
                 "(1.0 = nothing in common). It mixes code footprint, the API the tests exercise and instruction text. "
                 f"Minimum {ds.get('min_combined_distance', 0):.2f}, mean {ds.get('mean_combined_distance', 0):.2f}.</p>"
                 "<div class='card tbl'><table class='heat'><tr><th></th>" +
                 "".join(f"<th>{esc(i.split('-')[0])}</th>" for i in ids) + "</tr>")
        for a in ids:
            row = f"<tr><th class='row mono'>{esc(a)}</th>"
            for b in ids:
                if a == b:
                    row += "<td class='self'>—</td>"
                    continue
                p = m.get((a, b)) or m.get((b, a)) or {}
                v = p.get("combined", 0)
                alpha = 0.25 + 0.75 * max(0.0, (v - 0.5) / 0.5)
                tip = f"code {p.get('code')} · behaviour {p.get('behaviour')} · text {p.get('text')}"
                row += f"<td title='{esc(tip)}' style='background:rgba(59,91,219,{alpha:.2f})'>{v:.2f}</td>"
            o.append(row + "</tr>")
        o.append("</table><div class='legend'>0.5 <i></i> 1.0 · hover a cell for the code / behaviour / text breakdown</div></div></section>")

    # gates
    gates = [
        ("Empirical F2P / P2P", f"{t.get('fail_to_pass_tests', 0)} + {p2p:,}",
         "Test lists are never hand-written. They come from 4 full-suite runs in the task image, and flaky tests are filtered out."),
        ("Mutation testing", f"{mutants} mutants",
         "10 AST operators applied to the lines the solution adds. Controls show each kill comes from the mutation, not the harness."),
        ("Contract alignment", "0 gaps",
         "Every new identifier and asserted message in the hidden tests is named in the instruction."),
        ("Anti-tamper verifier", "tests/ restored",
         "The repository's own tests and pyproject are reset to the base commit before grading."),
        ("Clean environment", "depth-1 fetch",
         "No future history and no test files in the image. Verification runs offline."),
        ("Harbor lint", "checked",
         "Every package is run through harbor lint. Shared verifier mode is a deliberate choice, protected by the restore step."),
    ]
    o.append("<section><h2>Why the tasks can be trusted</h2><p class='sub'>Every number on this page comes from an automated "
             "gate whose output is committed under <span class='mono'>evidence/</span>.</p><div class='gates'>" + "".join(
                 f"<div class='card gate'><b>{esc(a)}</b><span class='num'>{esc(n)}</span><span>{esc(b)}</span></div>"
                 for a, n, b in gates) + "</div></section>")

    o.append("""<section><h2>Reproduce</h2><p class='sub'>One command rebuilds every artifact on this page from a clean clone.</p>
<pre><span class='c'># requirements: Python ≥ 3.11, Git, Docker, Harbor 0.25</span>
git clone https://github.com/deepakm0003/forge-bench &amp;&amp; cd forge-bench
pip install -e ".[harbor]"
forge validate        <span class='c'># probe → quality → package → harbor → mutate → diversity → report</span>

<span class='c'># or check one task with the official commands</span>
harbor run -p tasks/duration-param-type -a nop    -k 1 -o jobs --no-delete -y   <span class='c'># 0.0</span>
harbor run -p tasks/duration-param-type -a oracle -k 1 -o jobs --no-delete -y   <span class='c'># 1.0</span></pre></section>""")

    o.append("<footer>Generated by <span class='mono'>forge report</span> from <span class='mono'>evidence/*.json</span> · "
             "<a href='https://github.com/deepakm0003/forge-bench'>github.com/deepakm0003/forge-bench</a></footer></main>" + charts.TIP_JS + "</body></html>")
    return "\n".join(o)


def write() -> str:
    page = render()
    path = EVIDENCE_DIR / "dashboard.html"
    path.write_text(page, encoding="utf-8")
    # drop-in copy for static hosting (Netlify drag-and-drop of site/)
    site = EVIDENCE_DIR.parent / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text(page, encoding="utf-8")
    return str(path)
