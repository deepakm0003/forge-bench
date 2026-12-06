"""Quantify that tasks are *substantively* different, not reworded.

Three independent distance signals per task pair (each in [0, 1]):

* code     - Jaccard distance of the code symbols the reference solution
             touches (enclosing function/class of every hunk + new symbols).
* behaviour- Jaccard distance of the public API exercised by the hidden tests
             (click.* attributes, keyword arguments, attributes accessed).
* text     - TF-IDF cosine distance of the instruction documents.

plus the categorical (category, subsystem) labels.  The combined distance is
the mean of the three numeric signals.  The factory's planner uses the same
metric to reject a candidate that is too close to an accepted task.
"""

from __future__ import annotations

import ast
import math
import re
from collections import Counter
from itertools import combinations
from pathlib import Path

from .spec import TaskSpec

STOP = set(
    "the a an and or of to in is are be for with on as by it this that from at not no if "
    "must should can may any all each its their them they when then than so such use used "
    "using into also only other same new existing click".split()
)


# ----------------------------------------------------------------- signals
def code_symbols(spec: TaskSpec, repo: Path | None = None) -> set[str]:
    """Symbols touched by the patch: hunk context labels and added defs/classes,
    refined with the base file AST when the base repository is available."""
    symbols: set[str] = set()
    current_file = None
    for line in spec.solution_patch.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            continue
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@\s*(.*)$", line)
        if m and current_file:
            old_start, old_len, label = int(m.group(1)), int(m.group(2) or 1), m.group(3)
            enclosing = _enclosing(repo, current_file, old_start, old_start + old_len) if repo else None
            if enclosing:
                symbols.update(f"{current_file}:{e}" for e in enclosing)
            elif label:
                name = re.findall(r"(?:def|class)\s+(\w+)", label)
                symbols.add(f"{current_file}:{name[-1] if name else label.strip()}")
            continue
        dm = re.match(r"^\+\s*(?:async\s+)?(?:def|class)\s+(\w+)", line)
        if dm and current_file:
            symbols.add(f"{current_file}:{dm.group(1)}")
    return symbols


_AST_CACHE: dict[Path, list[tuple[int, int, str]]] = {}


def _enclosing(repo: Path, rel: str, start: int, end: int) -> list[str]:
    path = repo / rel
    if not path.exists():
        return []
    if path not in _AST_CACHE:
        spans = []
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def walk(node, prefix=""):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    q = f"{prefix}{child.name}"
                    spans.append((child.lineno, child.end_lineno or child.lineno, q))
                    walk(child, q + ".")

        walk(tree)
        _AST_CACHE[path] = spans
    hits = [(s, e, q) for s, e, q in _AST_CACHE[path] if s <= end and e >= start]
    if not hits:
        return ["<module>"]
    # innermost spans only
    inner = [h for h in hits if not any(o != h and o[0] >= h[0] and o[1] <= h[1] for o in hits)]
    return sorted({q for _, _, q in inner})


def api_surface(spec: TaskSpec) -> set[str]:
    names: set[str] = set()
    for src in spec.test_files.values():
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                base = node.value
                if isinstance(base, ast.Name) and base.id == "click":
                    names.add(f"click.{node.attr}")
                elif isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name) and base.value.id == "click":
                    names.add(f"click.{base.attr}.{node.attr}")
                else:
                    names.add(f".{node.attr}")
            elif isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg:
                        names.add(f"kw:{kw.arg}")
    # drop generic test plumbing
    noise = {".output", ".exit_code", ".invoke", ".value", ".message", ".splitlines", ".strip",
             ".startswith", ".endswith", ".index", ".append", ".command", ".group", "kw:input"}
    return names - noise


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z_]{3,}", text.lower()) if t not in STOP]


def tfidf_vectors(docs: list[str]) -> list[dict[str, float]]:
    toks = [Counter(_tokens(d)) for d in docs]
    n = len(docs)
    df = Counter(t for c in toks for t in c)
    vecs = []
    for c in toks:
        total = sum(c.values()) or 1
        v = {t: (cnt / total) * (math.log((1 + n) / (1 + df[t])) + 1) for t, cnt in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({t: x / norm for t, x in v.items()})
    return vecs


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    return sum(v * b.get(k, 0.0) for k, v in a.items())


def jaccard_distance(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    return 1.0 - len(a & b) / len(a | b)


# ----------------------------------------------------------------- matrix
def analyse(specs: list[TaskSpec], repo: Path | None = None) -> dict:
    ids = [s.id for s in specs]
    code = {s.id: code_symbols(s, repo) for s in specs}
    api = {s.id: api_surface(s) for s in specs}
    vecs = dict(zip(ids, tfidf_vectors([s.instruction for s in specs])))

    pairs = []
    for a, b in combinations(specs, 2):
        d_code = jaccard_distance(code[a.id], code[b.id])
        d_api = jaccard_distance(api[a.id], api[b.id])
        d_text = 1.0 - cosine(vecs[a.id], vecs[b.id])
        pairs.append({
            "a": a.id, "b": b.id,
            "code": round(d_code, 3), "behaviour": round(d_api, 3), "text": round(d_text, 3),
            "combined": round((d_code + d_api + d_text) / 3, 3),
            "shared_symbols": sorted(code[a.id] & code[b.id]),
            "same_category": a.category == b.category,
            "same_subsystem": a.subsystem == b.subsystem,
        })
    combined = [p["combined"] for p in pairs]
    return {
        "tasks": {
            s.id: {
                "category": s.category, "subsystem": s.subsystem,
                "code_symbols": sorted(code[s.id]), "api_surface": sorted(api[s.id]),
            }
            for s in specs
        },
        "pairs": pairs,
        "summary": {
            "n_tasks": len(specs),
            "distinct_categories": len({s.category for s in specs}),
            "distinct_subsystems": len({s.subsystem for s in specs}),
            "min_combined_distance": min(combined) if combined else None,
            "mean_combined_distance": round(sum(combined) / len(combined), 3) if combined else None,
            "max_text_similarity": round(1 - min(p["text"] for p in pairs), 3) if pairs else None,
        },
    }


def is_too_similar(candidate: TaskSpec, accepted: list[TaskSpec], threshold: float = 0.55,
                   repo: Path | None = None) -> tuple[bool, str]:
    """Gate used by the generator: reject a candidate whose combined distance
    to any accepted task is below `threshold`, or that duplicates a category
    *and* subsystem."""
    for other in accepted:
        result = analyse([candidate, other], repo)["pairs"][0]
        if result["combined"] < threshold:
            return True, f"too close to {other.id} (combined distance {result['combined']})"
        if result["same_category"] and result["same_subsystem"]:
            return True, f"same category and subsystem as {other.id}"
    return False, ""
