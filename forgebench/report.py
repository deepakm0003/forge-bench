"""Aggregate all evidence into evidence/summary.json and evidence/REPORT.md."""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone

from . import __version__
from .config import EVIDENCE_DIR, RepoProfile
from .spec import TaskSpec


def _load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build_report(specs: list[TaskSpec], profile: RepoProfile) -> dict:
    harbor = _load(EVIDENCE_DIR / "harbor_results.json") or []
    probes = _load(EVIDENCE_DIR / "probe_results.json") or {}
    quality = _load(EVIDENCE_DIR / "quality.json") or {}
    diversity = _load(EVIDENCE_DIR / "diversity.json") or {}

    rows = []
    for s in specs:
        h = {r["agent"]: r for r in harbor if r["task_id"] == s.id}
        m = _load(EVIDENCE_DIR / "mutation" / f"{s.id}.json") or {}
        p = probes.get(s.id, {})
        q = quality.get(s.id, {})
        rows.append({
            "id": s.id, "title": s.title, "category": s.category, "subsystem": s.subsystem,
            "difficulty": s.difficulty,
            "f2p": len(p.get("fail_to_pass", [])), "p2p": len(p.get("pass_to_pass", [])),
            "probe_valid": p.get("valid"),
            "nop": (h.get("nop") or {}).get("reward"), "oracle": (h.get("oracle") or {}).get("reward"),
            "harbor_ok": all((h.get(a) or {}).get("passed") for a in ("nop", "oracle")) if h else None,
            "mutation_score": (m.get("summary") or {}).get("score"),
            "mutants": (m.get("summary") or {}).get("mutants"),
            "survivors": [f"L{x['line']} {x['operator']} {x['description']}" for x in m.get("mutants", [])
                          if x["outcome"] == "survived"],
            "quality_ok": q.get("ok"), "quality_warnings": q.get("warnings", []),
            "patch_added": (q.get("stats") or {}).get("patch_added"),
            "test_functions": (q.get("stats") or {}).get("test_functions"),
            "instruction_words": (q.get("stats") or {}).get("instruction_words"),
        })
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "forgebench_version": __version__,
        "platform": platform.platform(),
        "repo": profile.name, "base_commit": profile.base_commit, "base_tag": profile.base_tag,
        "tasks": rows,
        "totals": {
            "tasks": len(rows),
            "harbor_pass": sum(1 for r in rows if r["harbor_ok"]),
            "mean_mutation_score": round(sum(r["mutation_score"] or 0 for r in rows) / len(rows), 4) if rows else None,
            "fail_to_pass_tests": sum(r["f2p"] for r in rows),
        },
        "diversity": diversity.get("summary"),
    }
    (EVIDENCE_DIR / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (EVIDENCE_DIR / "REPORT.md").write_text(render_markdown(summary, diversity, harbor), encoding="utf-8")
    return summary


def _fmt(v, digits=2):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def render_markdown(summary: dict, diversity: dict, harbor: list) -> str:
    t = summary["totals"]
    out = [
        "# ForgeBench validation report", "",
        f"Repository **{summary['repo']}** @ `{summary['base_commit']}` (tag {summary['base_tag']})  ",
        f"Generated {summary['generated_at']} by forgebench {summary['forgebench_version']} on {summary['platform']}", "",
        f"**{t['harbor_pass']}/{t['tasks']} tasks pass the Harbor validation matrix** "
        f"(nop = 0.0, oracle = 1.0) · {t['fail_to_pass_tests']} fail-to-pass tests · "
        f"mean mutation score **{_fmt(t['mean_mutation_score'])}**", "",
        "## Validation matrix", "",
        "| Task | Category | F2P | P2P | nop | oracle | Mutation score | Quality |",
        "|------|----------|----:|----:|----:|-------:|---------------:|---------|",
    ]
    for r in summary["tasks"]:
        out.append(
            f"| `{r['id']}` | {r['category']} | {r['f2p']} | {r['p2p']} | {_fmt(r['nop'], 1)} | "
            f"{_fmt(r['oracle'], 1)} | {_fmt(r['mutation_score'])} ({r['mutants'] or 0} mutants) | "
            f"{'pass' if r['quality_ok'] else 'FAIL' if r['quality_ok'] is False else '-'} |"
        )
    out += ["", "Expected: nop reward 0.0 (feature tests fail, regression tests pass), oracle reward 1.0.", ""]
    if harbor:
        out += ["## Harbor commands executed", ""]
        for h in harbor:
            out.append(f"- `harbor run -p tasks/{h['task_id']} -a {h['agent']} -k 1 -o jobs --no-delete -y` -> reward **{h['reward']}** "
                       f"({'ok' if h['passed'] else 'MISMATCH'}, {h['seconds']}s)")
        out.append("")
    if diversity.get("pairs"):
        d = diversity["summary"]
        out += ["## Task variation", "",
                f"{d['distinct_categories']} distinct categories, {d['distinct_subsystems']} distinct subsystems. "
                f"Pairwise combined distance: min **{d['min_combined_distance']}**, mean **{d['mean_combined_distance']}** "
                f"(0 = identical, 1 = disjoint). Max instruction text similarity {d['max_text_similarity']}.", "",
                "| Pair | code | behaviour | text | combined | shared symbols |",
                "|------|-----:|----------:|-----:|---------:|----------------|"]
        for p in diversity["pairs"]:
            shared = ", ".join(x.split(":")[-1] for x in p["shared_symbols"]) or "-"
            out.append(f"| {p['a']} / {p['b']} | {p['code']} | {p['behaviour']} | {p['text']} | {p['combined']} | {shared} |")
        out.append("")
    out += ["## Surviving mutants (reviewed)", ""]
    any_surv = False
    for r in summary["tasks"]:
        for s in r["survivors"]:
            any_surv = True
            out.append(f"- `{r['id']}` {s}")
    if not any_surv:
        out.append("- none")
    out += ["", "See `evidence/generation_log.md` for every gate failure and fix during generation.", ""]
    return "\n".join(out)
