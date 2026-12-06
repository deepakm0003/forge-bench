"""Mutation testing of a task's hidden tests - runs *inside* the task image.

Only code added by the reference solution is mutated: we want to know whether
the hidden feature tests pin down the new behaviour, not whether the
pre-existing suite covers old code.

Usage (inside the container)::

    python mutate.py --changed /stage/changed.json --out /out/mutation.json \
        --tests "tests/test_forge_*.py" --max 80 --seed 1

Operators (classic mutation-testing set, AST level):
  CMP   comparison operator swap      ==/!=, </>=, <=/>, in/not in, is/is not
  BOOL  boolean operator swap         and/or
  NOT   remove `not`
  COND  negate an if/while/ternary condition
  CONST constant change               True/False, n -> n+1, "s" -> ""
  RET   return value -> None
  RAISE raise statement -> pass
  CALL  drop a call statement         foo(...) -> pass
  ARITH arithmetic operator swap      + / -, * / /
  LOOP  break <-> continue
"""

from __future__ import annotations

import argparse
import ast
import copy
import glob
import json
import random
import re
import subprocess
import time
from pathlib import Path

CMP_SWAP = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE, ast.GtE: ast.Lt,
    ast.LtE: ast.Gt, ast.Gt: ast.LtE,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}
ARITH_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}


def docstring_positions(tree: ast.AST) -> set[tuple[int, int]]:
    """(lineno, col) of every docstring constant - never mutated."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)                     and isinstance(body[0].value.value, str):
                out.add((body[0].lineno, body[0].col_offset))
                out.add((body[0].value.lineno, body[0].value.col_offset))
    return out


def _eligible(node: ast.AST, lines: set[int], skip: set[tuple[int, int]]) -> bool:
    lineno = getattr(node, "lineno", None)
    return lineno in lines and (lineno, getattr(node, "col_offset", -1)) not in skip


class Sites(ast.NodeVisitor):
    """Enumerate mutation sites (in deterministic traversal order)."""

    def __init__(self, lines: set[int], skip: set[tuple[int, int]]):
        self.lines = lines
        self.skip = skip
        self.sites: list[tuple[str, int, str]] = []  # (operator, lineno, description)

    def generic_visit(self, node):
        if _eligible(node, self.lines, self.skip):
            for op, desc in candidate_mutations(node):
                self.sites.append((op, node.lineno, desc))
        super().generic_visit(node)


def candidate_mutations(node: ast.AST) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(node, ast.Compare):
        for i, op in enumerate(node.ops):
            if type(op) in CMP_SWAP:
                out.append(("CMP", f"{type(op).__name__}->{CMP_SWAP[type(op)].__name__} [{i}]"))
    elif isinstance(node, ast.BoolOp):
        out.append(("BOOL", f"{type(node.op).__name__} swap"))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        out.append(("NOT", "drop not"))
    elif isinstance(node, (ast.If, ast.While, ast.IfExp)):
        out.append(("COND", "negate condition"))
    elif isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool):
            out.append(("CONST", f"{v}->{not v}"))
        elif isinstance(v, int):
            out.append(("CONST", f"{v}->{v + 1}"))
        elif isinstance(v, str) and v:
            out.append(("CONST", f"{v[:20]!r}->''"))
    elif isinstance(node, ast.Return) and node.value is not None and not (
        isinstance(node.value, ast.Constant) and node.value.value is None
    ):
        out.append(("RET", "return None"))
    elif isinstance(node, ast.Raise):
        out.append(("RAISE", "raise -> pass"))
    elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        out.append(("CALL", "drop call statement"))
    elif isinstance(node, ast.BinOp) and type(node.op) in ARITH_SWAP:
        out.append(("ARITH", f"{type(node.op).__name__}->{ARITH_SWAP[type(node.op)].__name__}"))
    elif isinstance(node, ast.Break):
        out.append(("LOOP", "break->continue"))
    elif isinstance(node, ast.Continue):
        out.append(("LOOP", "continue->break"))
    return out


class Apply(ast.NodeTransformer):
    """Apply the k-th site of `Sites` traversal order."""

    def __init__(self, lines: set[int], skip: set[tuple[int, int]], target: int):
        self.lines = lines
        self.skip = skip
        self.target = target
        self.counter = 0
        self.applied: str | None = None

    def generic_visit(self, node):
        replacement = None
        if _eligible(node, self.lines, self.skip):
            for idx, (op, desc) in enumerate(candidate_mutations(node)):
                if self.counter == self.target:
                    replacement = mutate(node, op, desc)
                    self.applied = f"{op} {desc}"
                self.counter += 1
        if replacement is not None:
            return replacement
        return super().generic_visit(node)


def mutate(node: ast.AST, op: str, desc: str) -> ast.AST:
    node = copy.deepcopy(node)
    if op == "CMP":
        i = int(re.search(r"\[(\d+)\]", desc).group(1))
        node.ops[i] = CMP_SWAP[type(node.ops[i])]()
        return node
    if op == "BOOL":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        return node
    if op == "NOT":
        return node.operand
    if op == "COND":
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
        return node
    if op == "CONST":
        v = node.value
        if isinstance(v, bool):
            node.value = not v
        elif isinstance(v, int):
            node.value = v + 1
        else:
            node.value = ""
        return node
    if op == "RET":
        node.value = ast.Constant(value=None)
        return node
    if op in ("RAISE", "CALL"):
        return ast.Pass()
    if op == "ARITH":
        node.op = ARITH_SWAP[type(node.op)]()
        return node
    if op == "LOOP":
        return ast.Continue() if isinstance(node, ast.Break) else ast.Break()
    raise ValueError(op)


def run_tests(tests: list[str], timeout: int) -> tuple[str, str]:
    cmd = ["python", "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", "-rf", *tests]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", ""
    if proc.returncode == 0:
        return "survived", ""
    failed = re.findall(r"^FAILED (\S+)", proc.stdout, flags=re.M)
    if failed:
        return "killed", failed[0]
    return "killed", (proc.stdout.strip().splitlines() or ["error"])[-1][:200]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tests", required=True)
    ap.add_argument("--max", type=int, default=80)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()

    tests = sorted(glob.glob(args.tests))
    changed = {k: set(v) for k, v in json.loads(Path(args.changed).read_text()).items()}
    changed = {k: v for k, v in changed.items() if k.endswith(".py") and v}

    report = {"tests": tests, "files": sorted(changed), "control": {}, "mutants": []}

    # Control 1: the reference solution passes the hidden tests.
    status, _ = run_tests(tests, args.timeout)
    report["control"]["solution_passes"] = status == "survived"

    # Enumerate all sites over all files, then sample deterministically.
    all_sites = []
    for path, lines in sorted(changed.items()):
        tree = ast.parse(Path(path).read_text())
        visitor = Sites(lines, docstring_positions(tree))
        visitor.visit(tree)
        for k, (op, lineno, desc) in enumerate(visitor.sites):
            all_sites.append((path, k, op, lineno, desc))
    report["total_sites"] = len(all_sites)
    rng = random.Random(args.seed)
    chosen = all_sites if len(all_sites) <= args.max else sorted(
        rng.sample(all_sites, args.max), key=lambda s: (s[0], s[1])
    )

    originals = {p: Path(p).read_text() for p in changed}

    # Control 2: ast.unparse round-trip of every mutated file is behaviour
    # preserving (so a kill is caused by the mutation, not by unparsing).
    for path, src in originals.items():
        Path(path).write_text(ast.unparse(ast.parse(src)))
    status, _ = run_tests(tests, args.timeout)
    report["control"]["unparse_roundtrip_passes"] = status == "survived"
    for path, src in originals.items():
        Path(path).write_text(src)

    for i, (path, k, op, lineno, desc) in enumerate(chosen):
        tree = ast.parse(originals[path])
        applier = Apply(changed[path], docstring_positions(tree), k)
        new_tree = ast.fix_missing_locations(applier.visit(tree))
        try:
            code = ast.unparse(new_tree)
            compile(code, path, "exec")
        except Exception as exc:  # pragma: no cover - invalid mutant
            report["mutants"].append({"id": i, "file": path, "line": lineno, "operator": op,
                                      "description": desc, "outcome": "invalid", "detail": str(exc)})
            continue
        Path(path).write_text(code)
        start = time.monotonic()
        outcome, detail = run_tests(tests, args.timeout)
        Path(path).write_text(originals[path])
        report["mutants"].append({
            "id": i, "file": path, "line": lineno, "operator": op, "description": desc,
            "outcome": outcome, "killed_by": detail, "seconds": round(time.monotonic() - start, 2),
            "source_line": originals[path].splitlines()[lineno - 1].strip()[:160],
        })
        print(f"[{i + 1}/{len(chosen)}] {path}:{lineno} {op} {desc} -> {outcome}", flush=True)

    valid = [m for m in report["mutants"] if m["outcome"] in ("killed", "survived", "timeout")]
    killed = [m for m in valid if m["outcome"] in ("killed", "timeout")]
    report["summary"] = {
        "mutants": len(valid),
        "killed": len(killed),
        "survived": len(valid) - len(killed),
        "score": round(len(killed) / len(valid), 4) if valid else None,
    }
    Path(args.out).write_text(json.dumps(report, indent=1))
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
