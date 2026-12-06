"""Render evidence/dashboard.html - a self-contained visual summary."""

from __future__ import annotations

import html
import json

from .config import EVIDENCE_DIR


def _load(name):
    try:
        return json.loads((EVIDENCE_DIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1f;--muted:#6b6b70;--line:#e4e4e0;--ok:#1f7a4d;--okbg:#e6f4ec;
--bad:#b42318;--badbg:#fdecea;--accent:#2b59c3}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--card:#1d1d20;--ink:#ededef;--muted:#9a9aa1;--line:#2c2c31;
--ok:#5cc28d;--okbg:#17301f;--bad:#f2786d;--badbg:#3a1a17;--accent:#7d9cf0}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:1100px;margin:0 auto;padding:40px 24px 64px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 12px}
.sub{color:var(--muted);margin:0 0 28px}.mono{font-family:ui-monospace,Consolas,monospace;font-size:13px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.kpi .v{font-size:26px;font-weight:650;font-variant-numeric:tabular-nums}.kpi .l{color:var(--muted);font-size:13px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{padding:9px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);font-weight:600}
td.n{text-align:right;font-variant-numeric:tabular-nums}tr:last-child td{border-bottom:0}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600}
.ok{color:var(--ok);background:var(--okbg)}.bad{color:var(--bad);background:var(--badbg)}
.bar{height:8px;border-radius:4px;background:var(--line);min-width:90px}.bar>i{display:block;height:100%;border-radius:4px;background:var(--ok)}
.heat td{text-align:center;font-variant-numeric:tabular-nums;font-size:13px}
.flow{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.flow span{background:var(--card);border:1px solid var(--line);
border-radius:8px;padding:6px 10px;font-size:13px}.flow b{color:var(--muted);font-weight:400}
footer{margin-top:40px;color:var(--muted);font-size:13px}
"""


def render() -> str:
    s = _load("summary.json") or {"tasks": [], "totals": {}}
    div = _load("diversity.json") or {}
    agents = _load("agent_results.json") or []
    reviews = {}
    rdir = EVIDENCE_DIR / "review"
    if rdir.exists():
        for p in rdir.glob("*.json"):
            d = json.loads(p.read_text(encoding="utf-8"))
            reviews[d["task_id"]] = d
    t = s.get("totals", {})
    ds = div.get("summary") or {}
    esc = html.escape

    kpis = [
        (f"{t.get('harbor_pass', 0)}/{t.get('tasks', 0)}", "tasks pass Harbor nop=0 / oracle=1"),
        (str(t.get("fail_to_pass_tests", "-")), "fail-to-pass hidden tests"),
        (str(s["tasks"][0]["p2p"]) if s["tasks"] else "-", "pass-to-pass regression tests / task"),
        (f"{t.get('mean_mutation_score', 0):.2f}" if t.get("mean_mutation_score") is not None else "-", "mean mutation score"),
        (str(ds.get("min_combined_distance", "-")), "min pairwise task distance"),
    ]
    out = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>ForgeBench results</title><style>{CSS}</style></head><body><main>",
           "<h1>ForgeBench: validation dashboard</h1>",
           f"<p class='sub'>{esc(s.get('repo', ''))} @ <span class='mono'>{esc(s.get('base_commit', ''))}</span> "
           f"(tag {esc(s.get('base_tag', ''))}) · generated {esc(s.get('generated_at', ''))}</p>",
           "<div class='kpis'>" + "".join(f"<div class='kpi'><div class='v'>{esc(v)}</div><div class='l'>{esc(l)}</div></div>" for v, l in kpis) + "</div>",
           "<h2>Pipeline</h2><div class='flow'>" + " <b>→</b> ".join(
               f"<span>{x}</span>" for x in ["mine", "plan", "author", "repair loop", "probe ×2×2", "quality gates",
                                              "LLM clarity review", "Harbor package", "nop / oracle", "mutation", "diversity", "report"]) + "</div>",
           "<h2>Validation matrix</h2><table><tr><th>Task</th><th>Category</th><th class='n'>F2P</th><th class='n'>P2P</th>"
           "<th>nop</th><th>oracle</th><th>Mutation score</th><th>Clarity review</th></tr>"]
    for r in s["tasks"]:
        nop_ok = r["nop"] == 0.0
        orc_ok = r["oracle"] == 1.0
        ms = r.get("mutation_score") or 0
        rv = reviews.get(r["id"])
        rv_cell = (f"<span class='pill {'ok' if rv['passed'] else 'bad'}'>{rv['clarity']}/5</span>" if rv else "-")
        out.append(
            f"<tr><td class='mono'>{esc(r['id'])}</td><td>{esc(r['category'])}</td><td class='n'>{r['f2p']}</td><td class='n'>{r['p2p']}</td>"
            f"<td><span class='pill {'ok' if nop_ok else 'bad'}'>{r['nop']}</span></td>"
            f"<td><span class='pill {'ok' if orc_ok else 'bad'}'>{r['oracle']}</span></td>"
            f"<td><div style='display:flex;gap:8px;align-items:center'><div class='bar'><i style='width:{ms * 100:.0f}%'></i></div>"
            f"<span class='mono'>{ms:.2f} ({r.get('mutants') or 0})</span></div></td><td>{rv_cell}</td></tr>")
    out.append("</table>")

    if agents:
        out.append("<h2>Real agent runs</h2><table><tr><th>Task</th><th>Agent</th><th>Model</th><th class='n'>Reward</th><th>Notes</th></tr>")
        for a in agents:
            out.append(f"<tr><td class='mono'>{esc(a['task_id'])}</td><td>{esc(a['agent'])}</td><td class='mono'>{esc(a.get('model', ''))}</td>"
                       f"<td class='n'>{esc(str(a.get('reward')))}</td><td>{esc(a.get('note', '') or '')}</td></tr>")
        out.append("</table>")

    pairs = div.get("pairs") or []
    if pairs:
        ids = list((div.get("tasks") or {}).keys())
        m = {(p["a"], p["b"]): p["combined"] for p in pairs}
        out.append("<h2>Task variation (combined distance, 1 = disjoint)</h2><table class='heat'><tr><th></th>" +
                   "".join(f"<th>{esc(i.split('-')[0])}</th>" for i in ids) + "</tr>")
        for a in ids:
            row = f"<tr><th class='mono'>{esc(a)}</th>"
            for b in ids:
                if a == b:
                    row += "<td>–</td>"
                    continue
                v = m.get((a, b), m.get((b, a)))
                alpha = 0.15 + 0.6 * (v or 0)
                row += f"<td style='background:rgba(31,122,77,{alpha:.2f})'>{v}</td>"
            out.append(row + "</tr>")
        out.append("</table>")

    out.append("<h2>Surviving mutants (reviewed)</h2><table><tr><th>Task</th><th>Mutant</th></tr>")
    surv = [(r["id"], x) for r in s["tasks"] for x in r.get("survivors", [])]
    out += [f"<tr><td class='mono'>{esc(i)}</td><td class='mono'>{esc(x)}</td></tr>" for i, x in surv] or ["<tr><td colspan=2>none</td></tr>"]
    out.append("</table><footer>Generated by <span class='mono'>forge dashboard</span> from evidence/*.json. "
               "Reproduce with <span class='mono'>forge validate</span>.</footer></main></body></html>")
    return "\n".join(out)


def write() -> str:
    path = EVIDENCE_DIR / "dashboard.html"
    path.write_text(render(), encoding="utf-8")
    return str(path)
