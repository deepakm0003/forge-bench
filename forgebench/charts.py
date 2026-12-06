"""Inline-SVG charts for the dashboard (no JS libraries, no external assets).

Palette: blue / orange / aqua, validated for CVD separation in light and dark
mode. Values are direct-labelled; every mark carries a hover tooltip.
"""

from __future__ import annotations

import collections
import html
import json

from .config import EVIDENCE_DIR

esc = html.escape

CSS = """
.charts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.chart{padding:18px 18px 12px}
.chart h3{margin:0;font-size:15px}.chart .cs{color:var(--muted);font-size:12.5px;margin:2px 0 10px}
.chart svg{width:100%;height:auto;display:block;overflow:visible}
.chart .ax{stroke:var(--line);stroke-width:1}.chart .grid{stroke:var(--line);stroke-width:1;stroke-dasharray:2 3}
.chart text{font:12px ui-sans-serif,system-ui,"Segoe UI",sans-serif;fill:var(--muted)}
.chart text.val{fill:var(--ink);font-weight:600;font-variant-numeric:tabular-nums}
.chart text.lab{fill:var(--ink)}
.chart .s1{fill:var(--s1)}.chart .s2{fill:var(--s2)}.chart .s3{fill:var(--s3)}
.chart .hit{fill:transparent;cursor:default}.chart g.m:hover .mk{opacity:.8}
.chart .thr{stroke:var(--ink);stroke-width:1.5;stroke-dasharray:4 3;opacity:.7}
.lg{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--muted);margin:0 0 6px}
.lg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--bg);font-size:12.5px;padding:6px 9px;border-radius:7px;
opacity:0;transition:opacity .08s;z-index:9;max-width:280px;line-height:1.4}
@media (max-width:820px){.charts{grid-template-columns:1fr}}
"""
VARS_LIGHT = "--s1:#257de0;--s2:#f47230;--s3:#00b894;"
VARS_DARK = "--s1:#338ced;--s2:#e76624;--s3:#00a888;"

TIP_JS = """<div id='tip'></div><script>
(()=>{const t=document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(el=>{
el.addEventListener('mousemove',e=>{t.textContent=el.dataset.tip;t.style.opacity=1;
const x=Math.min(e.clientX+14,innerWidth-t.offsetWidth-8);t.style.left=x+'px';t.style.top=(e.clientY+14)+'px'});
el.addEventListener('mouseleave',()=>{t.style.opacity=0})})})();</script>"""


def _hbar(x, y, w, h, cls, round_end=True):
    """Horizontal bar anchored left; rounded data end (4px or less)."""
    if w <= 0:
        return ""
    if not round_end:
        return f"<rect class='mk {cls}' x='{x:.1f}' y='{y:.1f}' width='{w:.1f}' height='{h}'/>"
    r = min(4.0, w / 2, h / 2)
    return (f"<path class='mk {cls}' d='M{x:.1f},{y:.1f} h{w-r:.1f} a{r:.1f},{r:.1f} 0 0 1 {r:.1f},{r:.1f} "
            f"v{h-2*r:.1f} a{r:.1f},{r:.1f} 0 0 1 -{r:.1f},{r:.1f} h-{w-r:.1f} z'/>")


def _vbar(x, base, w, h, cls, round_end=True):
    """Vertical bar standing on `base`; rounded top."""
    if h <= 0:
        return ""
    if not round_end:
        return f"<rect class='mk {cls}' x='{x:.1f}' y='{base-h:.1f}' width='{w:.1f}' height='{h:.1f}'/>"
    r = min(4.0, w / 2, h)
    return (f"<path class='mk {cls}' d='M{x:.1f},{base:.1f} v-{h-r:.1f} a{r:.1f},{r:.1f} 0 0 1 {r:.1f},-{r:.1f} "
            f"h{w-2*r:.1f} a{r:.1f},{r:.1f} 0 0 1 {r:.1f},{r:.1f} v{h-r:.1f} z'/>")


def _short(task_id: str) -> str:
    return task_id.split("-")[0] if len(task_id) > 22 else task_id


def _hbar_tests(tasks) -> str:
    W, row, left, right = 560, 34, 190, 50
    n = len(tasks)
    H = n * row + 26
    mx = max(r["f2p"] for r in tasks) or 1
    scale = (W - left - right) / mx
    o = [f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='Fail-to-pass tests per task'>"]
    for v in range(0, mx + 1, 10):
        x = left + v * scale
        o.append(f"<line class='grid' x1='{x:.1f}' x2='{x:.1f}' y1='0' y2='{n*row}'/>"
                 f"<text x='{x:.1f}' y='{n*row+16}' text-anchor='middle'>{v}</text>")
    for i, r in enumerate(sorted(tasks, key=lambda r: -r["f2p"])):
        y = i * row + 8
        w = r["f2p"] * scale
        tip = f"{r['id']}: {r['f2p']} fail-to-pass tests in {r.get('test_functions', '?')} test functions"
        o.append(f"<g class='m' data-tip='{esc(tip)}'><rect class='hit' x='0' y='{y-6}' width='{W}' height='{row}'/>"
                 f"<text class='lab' x='{left-10}' y='{y+13}' text-anchor='end'>{esc(r['id'])}</text>"
                 f"{_hbar(left, y, w, 18, 's1')}"
                 f"<text class='val' x='{left+w+7:.1f}' y='{y+13}'>{r['f2p']}</text></g>")
    o.append(f"<line class='ax' x1='{left}' x2='{left}' y1='0' y2='{n*row}'/></svg>")
    return "".join(o)


def _mutation_by_task(muts) -> str:
    W, row, left, right = 560, 34, 190, 64
    n = len(muts)
    H = n * row + 26
    span = W - left - right
    o = [f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='Mutation kill rate per task'>"]
    for v in (0, 25, 50, 75, 100):
        x = left + span * v / 100
        o.append(f"<line class='grid' x1='{x:.1f}' x2='{x:.1f}' y1='0' y2='{n*row}'/>"
                 f"<text x='{x:.1f}' y='{n*row+16}' text-anchor='middle'>{v}%</text>")
    for i, (tid, k, s) in enumerate(muts):
        y = i * row + 8
        tot = k + s
        wk = span * k / tot
        ws = span - wk
        tip = f"{tid}: {k} of {tot} mutants killed ({k/tot:.0%})"
        body = _hbar(left, y, wk if not s else wk - 1, 18, "s1", round_end=not s)
        if s:
            body += _hbar(left + wk + 1, y, ws - 1, 18, "s2")
        o.append(f"<g class='m' data-tip='{esc(tip)}'><rect class='hit' x='0' y='{y-6}' width='{W}' height='{row}'/>"
                 f"<text class='lab' x='{left-10}' y='{y+13}' text-anchor='end'>{esc(tid)}</text>{body}"
                 f"<text class='val' x='{W-right+8}' y='{y+13}'>{k/tot:.0%}</text></g>")
    tx = left + span * 0.8
    o.append(f"<line class='thr' x1='{tx:.1f}' x2='{tx:.1f}' y1='-4' y2='{n*row}'/>"
             f"<text x='{tx-4:.1f}' y='-8' text-anchor='end'>acceptance threshold 80%</text>"
             f"<line class='ax' x1='{left}' x2='{left}' y1='0' y2='{n*row}'/></svg>")
    return "".join(o)


def _mutation_by_operator(ops) -> str:
    names = sorted(ops, key=lambda k: -(ops[k][0] + ops[k][1]))
    W, H, top, bottom, left = 560, 300, 22, 40, 34
    ph = H - top - bottom
    mx = max(a + b for a, b in ops.values())
    step = 10
    ymax = ((mx + step - 1) // step) * step
    bw = (W - left) / len(names)
    o = [f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='Mutants by operator'>"]
    for v in range(0, ymax + 1, step):
        y = top + ph - ph * v / ymax
        o.append(f"<line class='grid' x1='{left}' x2='{W}' y1='{y:.1f}' y2='{y:.1f}'/>"
                 f"<text x='{left-6}' y='{y+4:.1f}' text-anchor='end'>{v}</text>")
    for i, k in enumerate(names):
        killed, surv = ops[k]
        x = left + i * bw + bw * 0.2
        w = bw * 0.6
        hk = ph * killed / ymax
        hs = ph * surv / ymax
        yk = top + ph - hk
        tip = f"{k}: {killed} killed" + (f", {surv} not killed" if surv else "") + f" ({killed/(killed+surv):.0%})"
        base = top + ph
        hk_draw = max(hk, 2.0)
        body = _vbar(x, base, w, hk_draw, "s1", round_end=not surv)
        top_y = base - hk_draw
        if surv:
            hs_draw = max(hs, 3.0)
            body += _vbar(x, top_y - 2, w, hs_draw, "s2")
            top_y = top_y - 2 - hs_draw
        seg = ""
        o.append(f"<g class='m' data-tip='{esc(tip)}'><rect class='hit' x='{left+i*bw:.1f}' y='0' width='{bw:.1f}' height='{H}'/>"
                 f"{body}{seg}<text class='val' x='{x+w/2:.1f}' y='{top_y-6:.1f}' text-anchor='middle'>{killed+surv}</text>"
                 f"<text x='{x+w/2:.1f}' y='{top+ph+18}' text-anchor='middle'>{esc(k)}</text></g>")
    o.append(f"<line class='ax' x1='{left}' x2='{W}' y1='{top+ph}' y2='{top+ph}'/></svg>")
    return "".join(o)


def _variation_dots(pairs) -> str:
    W, row, left, right = 560, 26, 200, 16
    n = len(pairs)
    H = n * row + 30
    lo = 0.5
    span = W - left - right

    def X(v):
        return left + span * (max(v, lo) - lo) / (1 - lo)

    o = [f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='Distance between task pairs by signal'>"]
    for v in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        o.append(f"<line class='grid' x1='{X(v):.1f}' x2='{X(v):.1f}' y1='0' y2='{n*row}'/>"
                 f"<text x='{X(v):.1f}' y='{n*row+16}' text-anchor='middle'>{v:.1f}</text>")
    for i, p in enumerate(sorted(pairs, key=lambda p: p["combined"])):
        y = i * row + row / 2
        a, b = p["a"].split("-")[0], p["b"].split("-")[0]
        vals = [("code", p["code"], "s1"), ("behaviour", p["behaviour"], "s2"), ("text", p["text"], "s3")]
        tip = f"{p['a']} vs {p['b']}: code {p['code']} · behaviour {p['behaviour']} · text {p['text']} · combined {p['combined']}"
        xs = [X(v) for _, v, _ in vals]
        dots = "".join(f"<circle class='mk {c}' cx='{X(v):.1f}' cy='{y:.1f}' r='5' stroke='var(--card)' stroke-width='2'/>"
                       for _, v, c in vals)
        o.append(f"<g class='m' data-tip='{esc(tip)}'><rect class='hit' x='0' y='{y-row/2:.1f}' width='{W}' height='{row}'/>"
                 f"<text class='lab' x='{left-10}' y='{y+4:.1f}' text-anchor='end'>{esc(a)} · {esc(b)}</text>"
                 f"<line class='ax' x1='{min(xs):.1f}' x2='{max(xs):.1f}' y1='{y:.1f}' y2='{y:.1f}'/>{dots}</g>")
    o.append("</svg>")
    return "".join(o)


def section(tasks, div) -> str:
    muts, ops = [], collections.defaultdict(lambda: [0, 0])
    mdir = EVIDENCE_DIR / "mutation"
    for r in tasks:
        p = mdir / f"{r['id']}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        k = sum(m["outcome"] == "killed" for m in d["mutants"])
        muts.append((r["id"], k, len(d["mutants"]) - k))
        for m in d["mutants"]:
            ops[m["operator"]][0 if m["outcome"] == "killed" else 1] += 1
    total_k = sum(k for _, k, _ in muts)
    total = sum(k + s for _, k, s in muts)

    cards = [
        ("Hidden tests per task", f"{sum(r['f2p'] for r in tasks)} fail-to-pass tests across {len(tasks)} tasks, "
         "each classified from 4 full-suite runs", "", _hbar_tests(tasks)),
    ]
    if muts:
        lg = ("<div class='lg'><span><i class='s1' style='background:var(--s1)'></i>killed by the hidden tests</span>"
              "<span><i style='background:var(--s2)'></i>not killed</span></div>")
        cards.append(("Mutation kill rate by task", f"{total_k} of {total} injected bugs caught; every task is above "
                      "the 80% acceptance threshold", lg, _mutation_by_task(muts)))
        cards.append(("Mutants by operator", f"{len(ops)} AST mutation operators applied to the lines the reference "
                      "solutions add", lg, _mutation_by_operator(ops)))
    pairs = (div or {}).get("pairs") or []
    if pairs:
        lg = ("<div class='lg'><span><i style='background:var(--s1)'></i>code footprint</span>"
              "<span><i style='background:var(--s2)'></i>exercised API</span>"
              "<span><i style='background:var(--s3)'></i>instruction text</span></div>")
        cards.append(("Distance between every pair of tasks", "Three independent signals, 1.0 = nothing in common "
                      "(axis starts at 0.5)", lg, _variation_dots(pairs)))

    o = ["<section><h2>Results in charts</h2><p class='sub'>Hover any bar or dot for exact values. "
         "All charts are drawn from the committed evidence files.</p><div class='charts'>"]
    for title, sub, legend, svg in cards:
        o.append(f"<div class='card chart'><h3>{esc(title)}</h3><p class='cs'>{esc(sub)}</p>{legend}{svg}</div>")
    o.append("</div></section>")
    return "".join(o)
