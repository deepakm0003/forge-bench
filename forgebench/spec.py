"""TaskSpec - the intermediate representation between generation and packaging.

A spec is the *only* thing the generative stage produces.  Everything after it
(probing, packaging, Harbor validation, mutation testing, diversity analysis)
is deterministic, so specs are committed and judges can re-run the whole
validation pipeline without any model access.

Layout of ``specs/<id>/``::

    spec.toml          metadata + provenance
    instruction.md     requirement document shown to the agent
    solution.patch     reference implementation (git diff against base_commit)
    tests/*.py         hidden feature tests, copied into the repo's tests/ dir
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .config import SPECS_DIR

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")


@dataclass
class TaskSpec:
    id: str
    title: str
    summary: str
    category: str  # e.g. "new-type", "validation-rule", "dispatch", "input-preprocessing", "help-output"
    subsystem: str  # the area of the codebase the feature lives in
    difficulty: str
    tags: list[str]
    instruction: str
    solution_patch: str
    test_files: dict[str, str]  # filename -> source
    provenance: dict[str, str] = field(default_factory=dict)
    root: Path | None = None

    # ------------------------------------------------------------------ io
    @classmethod
    def load(cls, path: Path | str) -> "TaskSpec":
        root = Path(path)
        if not root.is_dir():
            root = SPECS_DIR / str(path)
        meta = tomllib.loads((root / "spec.toml").read_text(encoding="utf-8"))
        task = meta["task"]
        tests = {
            p.name: p.read_text(encoding="utf-8")
            for p in sorted((root / "tests").glob("*.py"))
        }
        return cls(
            id=task["id"],
            title=task["title"],
            summary=task["summary"],
            category=task["category"],
            subsystem=task["subsystem"],
            difficulty=task.get("difficulty", "medium"),
            tags=list(task.get("tags", [])),
            instruction=(root / "instruction.md").read_text(encoding="utf-8"),
            solution_patch=(root / "solution.patch").read_text(encoding="utf-8"),
            test_files=tests,
            provenance=dict(meta.get("provenance", {})),
            root=root,
        )

    def save(self, root: Path | None = None) -> Path:
        root = root or (SPECS_DIR / self.id)
        (root / "tests").mkdir(parents=True, exist_ok=True)
        lines = ["[task]"]
        for key in ("id", "title", "summary", "category", "subsystem", "difficulty"):
            lines.append(f"{key} = {_toml_str(getattr(self, key))}")
        lines.append("tags = [" + ", ".join(_toml_str(t) for t in self.tags) + "]")
        if self.provenance:
            lines += ["", "[provenance]"]
            for k, v in sorted(self.provenance.items()):
                lines.append(f"{k} = {_toml_str(str(v))}")
        (root / "spec.toml").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        (root / "instruction.md").write_text(self.instruction, encoding="utf-8", newline="\n")
        (root / "solution.patch").write_text(self.solution_patch, encoding="utf-8", newline="\n")
        for name, src in self.test_files.items():
            (root / "tests" / name).write_text(src, encoding="utf-8", newline="\n")
        self.root = root
        return root

    # ----------------------------------------------------------- checks
    def structural_errors(self) -> list[str]:
        errs = []
        if not ID_RE.match(self.id):
            errs.append(f"invalid id {self.id!r}")
        if not self.instruction.strip():
            errs.append("empty instruction")
        if "diff --git" not in self.solution_patch:
            errs.append("solution.patch is not a git diff")
        if not self.test_files:
            errs.append("no feature tests")
        for name in self.test_files:
            if not (name.startswith("test_") and name.endswith(".py")):
                errs.append(f"test file {name!r} must match test_*.py")
        for path in patch_files(self.solution_patch):
            if path.startswith("tests/"):
                errs.append(f"solution must not modify tests ({path})")
        return errs


def patch_files(patch: str) -> list[str]:
    return re.findall(r"^\+\+\+ b/(\S+)", patch, flags=re.M)


def changed_lines(patch: str) -> dict[str, set[int]]:
    """Map file -> set of line numbers (in the *new* file) added by the patch."""
    result: dict[str, set[int]] = {}
    current: str | None = None
    new_line = 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
            if current:
                result.setdefault(current, set())
            continue
        if line.startswith("--- "):
            continue
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if m:
            new_line = int(m.group(1))
            continue
        if current is None:
            continue
        if line.startswith("+"):
            result[current].add(new_line)
            new_line += 1
        elif line.startswith("-"):
            pass
        elif line.startswith("\\"):
            pass
        else:
            new_line += 1
    return result


def all_specs() -> list[TaskSpec]:
    return [TaskSpec.load(p) for p in sorted(SPECS_DIR.iterdir()) if (p / "spec.toml").exists()]


def _toml_str(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'
