"""Run the official Harbor validation matrix (nop + oracle) on task packages.

Uses exactly the commands from the hackathon guide::

    harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   # expect 0.0
    harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   # expect 1.0
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

EXPECTED = {"nop": 0.0, "oracle": 1.0}


def harbor_bin() -> str:
    env = os.environ.get("HARBOR_BIN")
    if env:
        return env
    sibling = Path(sys.executable).parent / ("harbor.exe" if os.name == "nt" else "harbor")
    if sibling.exists():
        return str(sibling)
    found = shutil.which("harbor")
    if not found:
        raise SystemExit("harbor CLI not found: pip install 'harbor==0.25.*' or set HARBOR_BIN")
    return found


@dataclass
class HarborResult:
    task_id: str
    agent: str
    reward: float | None
    expected: float
    passed: bool
    exception: str | None
    seconds: float
    job_dir: str
    command: str
    verifier_summary: str = ""

    def to_json(self) -> dict:
        return asdict(self)


def run_agent(task_dir: Path, agent: str, out_dir: Path) -> HarborResult:
    task_dir = Path(task_dir).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    job_name = f"{task_dir.name}__{agent}"
    job_path = out_dir / job_name
    if job_path.exists():
        shutil.rmtree(job_path)
    cmd = [
        harbor_bin(), "run", "-p", str(task_dir), "-a", agent, "-k", "1",
        "-o", str(out_dir), "--no-delete", "-y", "--job-name", job_name, "-q",
    ]
    start = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = round(time.monotonic() - start, 1)
    (out_dir / f"{job_name}.harbor.log").write_text((proc.stdout or "") + (proc.stderr or ""), encoding="utf-8")

    reward, exception, summary = None, None, ""
    trials = [p for p in job_path.glob("*/result.json")]
    if trials:
        data = json.loads(trials[0].read_text(encoding="utf-8"))
        rewards = (data.get("verifier_result") or {}).get("rewards") or {}
        reward = rewards.get("reward")
        exc = data.get("exception_info")
        if exc:
            exception = (exc.get("exception_type") or "") + ": " + (exc.get("exception_message") or "")[:500]
        stdout = trials[0].parent / "verifier" / "test-stdout.txt"
        if stdout.exists():
            summary = "\n".join(l for l in stdout.read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith("[forge]"))
    else:
        exception = f"no trial result (harbor exit {proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}"

    expected = EXPECTED[agent]
    shown = " ".join(c if " " not in c else f'"{c}"' for c in cmd[1:])
    return HarborResult(
        task_id=task_dir.name, agent=agent, reward=reward, expected=expected,
        passed=reward is not None and abs(reward - expected) < 1e-9,
        exception=exception, seconds=seconds, job_dir=str(job_path),
        command="harbor " + shown, verifier_summary=summary,
    )
