"""Empirical fail-to-pass / pass-to-pass classification.

For each spec we run the *entire* test-suite (existing tests + hidden feature
tests) N times on the untouched base commit and N times with the reference
solution applied, inside the task's own Docker image.  Test lists are derived
from observed outcomes - never hand-written - which makes them correct by
construction and filters out flaky tests:

* fail_to_pass = feature tests failing in every base run and passing in every
  solution run
* pass_to_pass = existing tests passing in every base run *and* every solution
  run
* a spec is rejected if the solution breaks an existing test (regression), if
  a feature test already passes on the base commit (non-discriminating test),
  or if a feature test does not pass with the reference solution.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import sandbox
from .config import VERIFIER_SRC, WORK_DIR, RepoProfile
from .spec import TaskSpec


@dataclass
class ProbeResult:
    task_id: str
    runs: int
    patch_applied: bool
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)
    weak_feature_tests: list[str] = field(default_factory=list)
    broken_feature_tests: list[str] = field(default_factory=list)
    flaky_feature_tests: list[str] = field(default_factory=list)
    regressions: list[str] = field(default_factory=list)
    flaky_existing: list[str] = field(default_factory=list)
    base_collection_errors: list[str] = field(default_factory=list)
    seconds: float = 0.0
    log_tail: str = ""

    @property
    def valid(self) -> bool:
        return (
            self.patch_applied
            and bool(self.fail_to_pass)
            and not self.regressions
            and not self.broken_feature_tests
            and not self.weak_feature_tests
            and not self.flaky_feature_tests
        )

    def problems(self) -> list[str]:
        out = []
        if not self.patch_applied:
            out.append("solution.patch does not apply to the base commit")
        if not self.fail_to_pass:
            out.append("no fail-to-pass tests")
        for name, items in (
            ("regressions (existing tests broken by the solution)", self.regressions),
            ("feature tests failing with the reference solution", self.broken_feature_tests),
            ("feature tests already passing on the base commit", self.weak_feature_tests),
            ("flaky feature tests", self.flaky_feature_tests),
        ):
            if items:
                out.append(f"{name}: {', '.join(items[:8])}" + (" ..." if len(items) > 8 else ""))
        return out

    def to_json(self) -> dict:
        d = asdict(self)
        d["valid"] = self.valid
        return d

    @classmethod
    def from_json(cls, data: dict) -> "ProbeResult":
        data = {k: v for k, v in data.items() if k != "valid"}
        return cls(**data)


def load_probe(task_id: str) -> ProbeResult | None:
    path = WORK_DIR / "probe" / task_id / "probe.json"
    if not path.exists():
        return None
    return ProbeResult.from_json(json.loads(path.read_text()))


def probe(spec: TaskSpec, profile: RepoProfile, image: str, runs: int = 2) -> ProbeResult:
    work = WORK_DIR / "probe" / spec.id
    if work.exists():
        shutil.rmtree(work)
    stage, out = work / "stage", work / "out"
    (stage / "feature").mkdir(parents=True)
    (stage / "harness").mkdir()
    out.mkdir()
    for name, src in spec.test_files.items():
        (stage / "feature" / name).write_text(src, encoding="utf-8", newline="\n")
    shutil.copy(VERIFIER_SRC / "forge_report.py", stage / "harness")
    (stage / "solution.patch").write_text(spec.solution_patch, encoding="utf-8", newline="\n")

    script = f"""
set -u
cd /app
cp /stage/feature/*.py {profile.test_dir}/
export PYTHONPATH=/stage/harness
t() {{
  FORGE_REPORT=/out/$1.json python -m pytest {profile.test_dir} -p forge_report \\
     -p no:cacheprovider --continue-on-collection-errors -q > /out/$1.log 2>&1
  echo "run $1 exit=$?"
}}
for i in $(seq 1 {runs}); do t base$i; done
if ! git apply --whitespace=nowarn /stage/solution.patch; then echo APPLY_FAILED; exit 3; fi
for i in $(seq 1 {runs}); do t sol$i; done
"""
    res = sandbox.run_script(image, script, mounts={stage: "/stage:ro", out: "/out"})
    result = ProbeResult(spec.id, runs, patch_applied="APPLY_FAILED" not in res.output,
                         seconds=round(res.seconds, 1), log_tail=res.output[-3000:])
    if not result.patch_applied:
        return result

    def load(name: str) -> dict:
        try:
            return json.loads((out / f"{name}.json").read_text())
        except (OSError, ValueError):
            return {"tests": {}, "collection_errors": ["<no report>"]}

    base = [load(f"base{i}") for i in range(1, runs + 1)]
    sol = [load(f"sol{i}") for i in range(1, runs + 1)]
    result.base_collection_errors = sorted({e for r in base for e in r.get("collection_errors", [])})

    feature_prefixes = tuple(f"{profile.test_dir}/{name}::" for name in spec.test_files)
    all_ids = set()
    for r in base + sol:
        all_ids.update(r["tests"])

    def st(report: dict, nid: str) -> str:
        return report["tests"].get(nid, "missing")

    for nid in sorted(all_ids):
        base_pass = [st(r, nid) == "passed" for r in base]
        sol_pass = [st(r, nid) == "passed" for r in sol]
        if nid.startswith(feature_prefixes):
            if any(base_pass):
                result.weak_feature_tests.append(nid)
            elif all(sol_pass):
                result.fail_to_pass.append(nid)
            elif any(sol_pass):
                result.flaky_feature_tests.append(nid)
            else:
                result.broken_feature_tests.append(nid)
        else:
            if all(base_pass) and all(sol_pass):
                result.pass_to_pass.append(nid)
            elif all(base_pass) and not all(sol_pass):
                result.regressions.append(nid)
            elif any(base_pass):
                result.flaky_existing.append(nid)

    (work / "probe.json").write_text(json.dumps(result.to_json(), indent=1))
    return result
