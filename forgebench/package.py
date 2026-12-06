"""Emit Harbor 0.25 task packages from validated specs.

Package layout (one folder per task)::

    instruction.md               the only file the evaluated agent sees
    task.toml                    metadata incl. 40-char base_commit
    environment/Dockerfile       repo @ base_commit, deps pre-installed, no network needed
    solution/solve.sh            applies solution.patch (used by the oracle agent)
    solution/solution.patch
    tests/test.sh                anti-tamper restore -> run suite -> grade
    tests/fail_to_pass.json      SWE-bench style, derived empirically by the probe
    tests/pass_to_pass.json
    tests/feature/test_*.py      hidden feature tests
    tests/harness/forge_report.py, grade.py
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from . import __version__
from .config import TASKS_DIR, VERIFIER_SRC, RepoProfile
from .probe import ProbeResult
from .sandbox import render_dockerfile
from .spec import TaskSpec


def _toml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    s = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{s}"'


def spec_digest(spec: TaskSpec) -> str:
    h = hashlib.sha256()
    h.update(spec.instruction.encode())
    h.update(spec.solution_patch.encode())
    for name in sorted(spec.test_files):
        h.update(name.encode())
        h.update(spec.test_files[name].encode())
    return h.hexdigest()


def render_task_toml(spec: TaskSpec, profile: RepoProfile, probe: ProbeResult) -> str:
    meta = {
        "repo": profile.name,
        "repo_url": profile.url.removesuffix(".git"),
        "base_commit": profile.base_commit,
        "base_tag": profile.base_tag,
        "language": profile.language,
        "test_runner": profile.test_runner,
        "license": profile.license,
        "task_type": "feature",
        "category": spec.category,
        "subsystem": spec.subsystem,
        "difficulty": spec.difficulty,
        "tags": spec.tags,
        "fail_to_pass_count": len(probe.fail_to_pass),
        "pass_to_pass_count": len(probe.pass_to_pass),
        "generator": f"forgebench {__version__}",
        "spec_sha256": spec_digest(spec),
    }
    lines = [
        'schema_version = "1.4"',
        "",
        "[task]",
        f"name = {_toml('forgebench/' + profile.key + '-' + spec.id)}",
        'version = "1.0.0"',
        f"description = {_toml(spec.title + ' - ' + spec.summary)}",
        f"keywords = {_toml([profile.key, profile.language, 'feature', spec.category])}",
        "",
        "[metadata]",
    ]
    lines += [f"{k} = {_toml(v)}" for k, v in meta.items()]
    lines += [
        "",
        "[verifier]",
        "timeout_sec = 900.0",
        "# SWE-style task: the verifier must grade the agent's modified repository,",
        "# so it shares the agent sandbox. tests/test.sh restores the protected",
        "# test-suite paths to base_commit before grading (anti-tamper).",
        'environment_mode = "shared"',
        "",
        "[agent]",
        "timeout_sec = 3600.0",
        "",
        "[environment]",
        "build_timeout_sec = 900.0",
        "cpus = 2",
        "memory_mb = 4096",
        "",
    ]
    return "\n".join(lines)


def render_test_sh(spec: TaskSpec, profile: RepoProfile) -> str:
    protected = " ".join(profile.protected_paths)
    return f"""#!/bin/bash
# ForgeBench verifier for task '{spec.id}' ({profile.name} @ {profile.base_tag})
#
# 1. Anti-tamper: restore the repository's own test-suite and config to the
#    base commit, so the agent cannot game regression tests by editing them.
# 2. Install the hidden feature tests.
# 3. Run the whole suite once with a node-id exact reporter.
# 4. Grade: any pass_to_pass failure -> 0.0, else share of passing fail_to_pass.
set -uo pipefail
cd /app
mkdir -p /logs/verifier

BASE_COMMIT={profile.base_commit}
git checkout -q "$BASE_COMMIT" -- {protected} 2>/dev/null || echo "[forge] warning: could not restore protected paths"
git clean -fdq -- {profile.test_dir} 2>/dev/null || true

cp /tests/feature/test_*.py {profile.test_dir}/

export PYTHONPATH="/tests/harness${{PYTHONPATH:+:$PYTHONPATH}}"
export FORGE_REPORT=/logs/verifier/report.json
python -m pytest {profile.test_dir} -p forge_report -p no:cacheprovider \\
    --continue-on-collection-errors -q -rfE > /logs/verifier/pytest.log 2>&1
echo "[forge] pytest exit status: $?"
tail -n 25 /logs/verifier/pytest.log

python /tests/harness/grade.py \\
    --report /logs/verifier/report.json \\
    --f2p /tests/fail_to_pass.json \\
    --p2p /tests/pass_to_pass.json \\
    --out-dir /logs/verifier
"""


SOLVE_SH = """#!/bin/bash
# Reference solution: apply the patch produced by the ForgeBench author stage.
set -euo pipefail
cd /app
git apply --whitespace=nowarn /solution/solution.patch
git status --short
"""


def build_package(
    spec: TaskSpec, profile: RepoProfile, probe: ProbeResult, out_root: Path = TASKS_DIR
) -> Path:
    if not probe.valid:
        raise ValueError(f"refusing to package invalid spec {spec.id}: {probe.problems()}")
    root = out_root / spec.id
    if root.exists():
        shutil.rmtree(root)
    (root / "environment").mkdir(parents=True)
    (root / "solution").mkdir()
    (root / "tests" / "feature").mkdir(parents=True)
    (root / "tests" / "harness").mkdir()

    def write(rel: str, text: str) -> None:
        (root / rel).write_text(text, encoding="utf-8", newline="\n")

    write("instruction.md", spec.instruction)
    write("task.toml", render_task_toml(spec, profile, probe))
    write("environment/Dockerfile", render_dockerfile(profile))
    write("solution/solve.sh", SOLVE_SH)
    write("solution/solution.patch", spec.solution_patch)
    write("tests/test.sh", render_test_sh(spec, profile))
    write("tests/fail_to_pass.json", json.dumps(probe.fail_to_pass, indent=1) + "\n")
    write("tests/pass_to_pass.json", json.dumps(probe.pass_to_pass, indent=1) + "\n")
    for name, src in spec.test_files.items():
        write(f"tests/feature/{name}", src)
    for helper in ("forge_report.py", "grade.py"):
        shutil.copy(VERIFIER_SRC / helper, root / "tests" / "harness" / helper)
    return root
