"""Mine the target repository into a *feature surface map*.

The map tells the planner where realistic features can be added and how well
each area is tested.  It is computed statically (AST + test cross-reference),
so it is cheap, deterministic and repository-agnostic for Python projects.

For every public class / function in the library source we record:
  * kind, module, line span, docstring summary
  * constructor keyword arguments (configuration surface)
  * method names and *hook methods* (resolve_*, parse_*, format_*, make_*,
    convert, process_*, invoke, get_*) - natural extension points
  * subclass relations (e.g. the ParamType family)
  * test references: how many test files / lines mention the symbol

and derive *extension points* - ranked places where a new feature fits
(new subclass of a family, new constructor option, new hook behaviour).
"""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from pathlib import Path

from .config import RepoProfile

HOOK_RE = re.compile(r"^(resolve|parse|format|make|convert|process|invoke|get|handle|shell_complete|list)_?")


def _doc1(node) -> str:
    doc = ast.get_docstring(node) or ""
    return doc.strip().split("\n\n")[0].replace("\n", " ")[:200]


def _kwargs(fn: ast.FunctionDef) -> list[str]:
    args = [a.arg for a in fn.args.args[1:]] + [a.arg for a in fn.args.kwonlyargs]
    return [a for a in args if not a.startswith("_")]


def mine(repo: Path, profile: RepoProfile) -> dict:
    src_root = repo / profile.source_root
    tests_text = {
        p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8", errors="replace")
        for p in (repo / profile.test_dir).rglob("test_*.py")
    }
    symbols = []
    subclasses: dict[str, list[str]] = defaultdict(list)
    loc = 0
    for path in sorted(src_root.rglob("*.py")):
        rel = path.relative_to(repo).as_posix()
        text = path.read_text(encoding="utf-8")
        loc += text.count("\n")
        tree = ast.parse(text)
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                bases = [ast.unparse(b) for b in node.bases]
                for b in bases:
                    subclasses[b.split("[")[0]].append(node.name)
                methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                init = next((m for m in methods if m.name == "__init__"), None)
                symbols.append({
                    "name": node.name, "kind": "class", "module": rel,
                    "lines": [node.lineno, node.end_lineno], "doc": _doc1(node),
                    "bases": bases,
                    "init_kwargs": _kwargs(init) if init else [],
                    "methods": [m.name for m in methods if not m.name.startswith("__")],
                    "hooks": [m.name for m in methods if HOOK_RE.match(m.name)],
                })
            elif isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                symbols.append({
                    "name": node.name, "kind": "function", "module": rel,
                    "lines": [node.lineno, node.end_lineno], "doc": _doc1(node),
                    "kwargs": _kwargs(node) if node.args.args else [a.arg for a in node.args.kwonlyargs],
                })

    for sym in symbols:
        pat = re.compile(rf"\b{re.escape(sym['name'])}\b")
        files = [f for f, t in tests_text.items() if pat.search(t)]
        sym["test_files"] = len(files)
        sym["test_mentions"] = sum(len(pat.findall(tests_text[f])) for f in files)

    by_name = {s["name"]: s for s in symbols}
    points = []
    # 1. families: base classes with >= 3 concrete subclasses -> "new member" features
    for base, subs in subclasses.items():
        if len(subs) >= 3 and base in by_name:
            points.append({
                "kind": "new-subclass", "anchor": base, "module": by_name[base]["module"],
                "evidence": f"{len(subs)} existing subclasses: {', '.join(sorted(subs)[:8])}",
                "score": len(subs),
            })
    # 2. configuration surfaces: classes with many constructor options -> "new option"
    for s in symbols:
        if s["kind"] == "class" and len(s.get("init_kwargs", [])) >= 8:
            points.append({
                "kind": "new-constructor-option", "anchor": s["name"], "module": s["module"],
                "evidence": f"{len(s['init_kwargs'])} kwargs, e.g. {', '.join(s['init_kwargs'][:6])}",
                "score": len(s["init_kwargs"]) + s["test_files"],
            })
    # 3. behavioural hooks -> "change/extend behaviour"
    for s in symbols:
        if s["kind"] == "class":
            for hook in s.get("hooks", []):
                if hook.split("_")[0] in ("resolve", "parse", "format", "make", "convert", "invoke"):
                    points.append({
                        "kind": "behaviour-hook", "anchor": f"{s['name']}.{hook}", "module": s["module"],
                        "evidence": f"hook method on {s['name']} ({s['test_files']} test files reference the class)",
                        "score": s["test_files"],
                    })
    points.sort(key=lambda p: -p["score"])
    return {
        "repo": profile.name,
        "base_commit": profile.base_commit,
        "source_loc": loc,
        "n_symbols": len(symbols),
        "n_test_files": len(tests_text),
        "symbols": symbols,
        "families": {k: sorted(v) for k, v in subclasses.items() if len(v) >= 2},
        "extension_points": points,
    }


def summarize_for_prompt(surface: dict, max_points: int = 40) -> str:
    """Compact text rendering of the surface map for LLM prompts."""
    lines = [f"Repository {surface['repo']} @ {surface['base_commit'][:12]} "
             f"({surface['source_loc']} LOC, {surface['n_symbols']} public symbols, "
             f"{surface['n_test_files']} test files)", "", "Extension points (ranked):"]
    for p in surface["extension_points"][:max_points]:
        lines.append(f"- [{p['kind']}] {p['anchor']} ({p['module']}): {p['evidence']}")
    lines += ["", "Public classes:"]
    for s in surface["symbols"]:
        if s["kind"] == "class":
            kw = ", ".join(s.get("init_kwargs", [])[:12])
            lines.append(f"- {s['name']}({kw}) in {s['module']} - {s['doc'][:100]}")
    return "\n".join(lines)


def save(surface: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(surface, indent=1), encoding="utf-8")
