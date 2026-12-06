"""Host side of mutation testing: stage a spec, run container/mutate.py.

The mutation score answers "do the hidden tests actually pin down the new
behaviour?". A task whose tests let many broken implementations pass is a weak
task, even if nop=0 / oracle=1.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import sandbox
from .config import EVIDENCE_DIR, WORK_DIR, RepoProfile
from .spec import TaskSpec, changed_lines

CONTAINER_SCRIPT = Path(__file__).resolve().parent / "container" / "mutate.py"


def run_mutation(
    spec: TaskSpec, profile: RepoProfile, image: str, max_mutants: int = 80, seed: int = 1
) -> dict:
    work = WORK_DIR / "mutation" / spec.id
    if work.exists():
        shutil.rmtree(work)
    stage, out = work / "stage", work / "out"
    (stage / "feature").mkdir(parents=True)
    out.mkdir()
    for name, src in spec.test_files.items():
        (stage / "feature" / name).write_text(src, encoding="utf-8", newline="\n")
    (stage / "solution.patch").write_text(spec.solution_patch, encoding="utf-8", newline="\n")
    shutil.copy(CONTAINER_SCRIPT, stage / "mutate.py")
    changed = {f: sorted(lines) for f, lines in changed_lines(spec.solution_patch).items()}
    (stage / "changed.json").write_text(json.dumps(changed))

    names = " ".join(f"{profile.test_dir}/{n}" for n in spec.test_files)
    script = f"""
set -e
cd /app
git apply --whitespace=nowarn /stage/solution.patch
cp /stage/feature/*.py {profile.test_dir}/
python /stage/mutate.py --changed /stage/changed.json --out /out/mutation.json \\
    --tests "{names}" --max {max_mutants} --seed {seed} > /out/mutation.log 2>&1 || true
tail -n 3 /out/mutation.log
"""
    # glob in --tests is expanded by mutate.py; pass explicit names joined by space
    script = script.replace(f'--tests "{names}"', f'--tests "{profile.test_dir}/test_forge_*.py"')
    res = sandbox.run_script(image, script, mounts={stage: "/stage:ro", out: "/out"}, timeout=3600)
    try:
        report = json.loads((out / "mutation.json").read_text())
    except (OSError, ValueError):
        report = {"error": res.output[-2000:], "summary": {"score": None}}
    report["task_id"] = spec.id
    report["seconds"] = round(res.seconds, 1)
    dest = EVIDENCE_DIR / "mutation"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"{spec.id}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report
