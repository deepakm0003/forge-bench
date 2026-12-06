"""Static quality gates for a task spec (no Docker needed).

* spec/test alignment - every *new* public identifier the hidden tests rely on
  (absent from the base source) must be named in instruction.md; otherwise the
  agent would have to guess the API.
* exact-string alignment - every error-message string the tests compare
  against must be derivable from the instruction.
* no solution leakage - instruction must not contain the reference code.
* determinism/safety - tests must not sleep, use randomness or the network.
* scope - the patch only touches the library source; new imports respect the
  repository's import policy; the task is a feature (adds behaviour, not just
  removes lines).
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import RepoProfile
from .spec import TaskSpec, patch_files

FORBIDDEN_TEST_CALLS = {"time.sleep", "random.random", "random.choice", "socket.socket",
                        "urllib.request.urlopen", "requests.get", "requests.post"}
# Mirrors click's tests/test_imports.py allow-list (plus typing helpers).
ALLOWED_LIB_IMPORTS = {
    "__future__", "abc", "codecs", "collections", "collections.abc", "configparser",
    "contextlib", "datetime", "enum", "errno", "fcntl", "functools", "gettext", "inspect",
    "io", "itertools", "os", "re", "stat", "struct", "sys", "threading", "types", "typing",
    "uuid", "weakref",
}


@dataclass
class QualityReport:
    task_id: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _base_source_text(repo: Path, profile: RepoProfile) -> str:
    parts = []
    for p in sorted((repo / profile.source_root).rglob("*.py")):
        parts.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def new_identifiers(spec: TaskSpec, base_source: str) -> set[str]:
    """Identifiers used by the tests that do not occur in the base source."""
    found: set[str] = set()
    for src in spec.test_files.values():
        tree = ast.parse(src)
        local_defs = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        local_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        params = {a.arg for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.Lambda)) for a in n.args.args}
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                found.add(node.attr)
            elif isinstance(node, ast.Call):
                found.update(kw.arg for kw in node.keywords if kw.arg)
        found -= local_defs | local_names | params
    ambient = _ambient_names()
    return {name for name in found
            if name not in ambient and not re.search(rf"\b{re.escape(name)}\b", base_source)}


def _ambient_names() -> set[str]:
    """Attribute names of stdlib / pytest objects that tests commonly use."""
    import datetime
    import json as _json
    import os
    import pathlib
    import re as _re

    import pytest

    objs = [pytest, pytest.mark, os, os.path, str, bytes, list, dict, set, tuple, int, float,
            datetime, datetime.timedelta, datetime.datetime, pathlib.Path, _json, _re]
    # pytest.mark.* attributes are created dynamically
    names: set[str] = {"parametrize", "skipif", "xfail", "skip", "usefixtures", "filterwarnings"}
    for o in objs:
        names.update(dir(o))
    return names


def check(spec: TaskSpec, profile: RepoProfile, repo: Path | None) -> QualityReport:
    rep = QualityReport(spec.id)
    instruction = spec.instruction

    # --- structure
    rep.errors += spec.structural_errors()

    # --- scope
    files = patch_files(spec.solution_patch)
    outside = [f for f in files if not f.startswith(profile.source_root + "/")]
    if outside:
        rep.warnings.append(f"patch touches files outside {profile.source_root}: {outside}")
    added = [l[1:] for l in spec.solution_patch.splitlines() if l.startswith("+") and not l.startswith("+++")]
    removed = [l for l in spec.solution_patch.splitlines() if l.startswith("-") and not l.startswith("---")]
    if len(added) < 10:
        rep.errors.append("patch adds fewer than 10 lines - not a substantive feature")
    for line in added:
        m = re.match(r"\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", line)
        if m:
            mod = m.group(1) or m.group(2)
            if not mod.startswith(".") and mod not in ALLOWED_LIB_IMPORTS:
                rep.errors.append(f"solution imports disallowed module {mod!r}")

    # --- alignment
    if repo is not None:
        base = _base_source_text(repo, profile)
        idents = new_identifiers(spec, base)
        missing = sorted(i for i in idents if not re.search(rf"\b{re.escape(i)}\b", instruction))
        rep.stats["new_identifiers"] = sorted(idents)
        if missing:
            rep.errors.append(f"tests use new identifiers not described in instruction.md: {missing}")

    # exact strings the tests assert on, that look like user-facing messages
    asserted = set()
    for src in spec.test_files.values():
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.Assert):
                continue
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    msg = sub.value.strip()
                    if re.match(r"^(Error: )?[A-Z].{12,}[.?]$", msg) and ("'" in msg or "Error" in msg):
                        asserted.add(msg.removeprefix("Error: "))
    unexplained = []
    for msg in sorted(asserted):
        # every message must share its literal skeleton with the instruction
        skeleton = re.split(r"'[^']*'|\d[\d:.,]*", msg)
        words = [w.strip() for w in skeleton if len(w.strip()) >= 6]
        if words and not all(w in instruction for w in words):
            unexplained.append(msg)
    rep.stats["asserted_messages"] = len(asserted)
    if unexplained:
        rep.warnings.append(f"asserted messages not literally in instruction: {unexplained[:5]}")

    # --- leakage
    # Signature / parameter-declaration lines are part of the public API and
    # belong in the instruction; only implementation lines count as leakage.
    signature = re.compile(r"^(def |class |async def |\w+\s*:\s*[^=]+(=.*)?,?$|\)\s*->|[\w.]+,$|\*\*?\w+)")
    leaked = sorted({l.strip() for l in added if len(l.strip()) > 30 and l.strip() in instruction})
    impl_leaks = [l for l in leaked if not signature.match(l)]
    if len(impl_leaks) >= 3:
        rep.errors.append(
            f"instruction leaks {len(impl_leaks)} implementation lines of the reference solution; "
            f"describe the behaviour instead of the code: {impl_leaks[:6]}")
    elif impl_leaks:
        rep.warnings.append(f"instruction repeats implementation line(s): {impl_leaks}")
    rep.stats["signature_lines_in_instruction"] = len(leaked) - len(impl_leaks)

    # --- determinism / safety of tests
    for name, src in spec.test_files.items():
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = ast.unparse(node.func)
                if fn in FORBIDDEN_TEST_CALLS:
                    rep.errors.append(f"{name}: non-deterministic or networked call {fn}()")
        if "isolated_filesystem" in src:
            rep.errors.append(f"{name}: uses deprecated CliRunner.isolated_filesystem (warnings are errors)")

    rep.stats.update({
        "instruction_words": len(instruction.split()),
        "instruction_sections": len(re.findall(r"^## ", instruction, flags=re.M)),
        "patch_files": len(files),
        "patch_added": len(added),
        "patch_removed": len(removed),
        "test_functions": sum(len(re.findall(r"^def test_", s, flags=re.M)) for s in spec.test_files.values()),
    })
    return rep
