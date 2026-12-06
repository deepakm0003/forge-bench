"""Docker sandbox used by the probe and mutation stages.

The *same* Dockerfile that is shipped in every task's ``environment/`` is built
once as a base image and reused, so the empirical fail-to-pass / pass-to-pass
classification is computed in exactly the environment Harbor will use.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .config import WORK_DIR, RepoProfile


def render_dockerfile(profile: RepoProfile) -> str:
    return f"""\
# ForgeBench task environment - {profile.name} @ {profile.base_tag}
# Builds the repository at the pinned base commit; no task-specific files
# (tests or solutions) are ever copied into this image.
FROM {profile.python_image}

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PIP_DISABLE_PIP_VERSION_CHECK=1 \\
    PIP_NO_CACHE_DIR=1

RUN apt-get update \\
 && apt-get install -y --no-install-recommends git ca-certificates less \\
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git init -q . \\
 && git remote add origin {profile.url} \\
 && git fetch -q --depth 1 origin {profile.base_commit} \\
 && git checkout -q {profile.base_commit} \\
 && git config user.email "forge@localhost" \\
 && git config user.name "forge"

RUN {profile.install_cmd}
"""


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    proc = subprocess.run(["docker", "info"], capture_output=True, text=True)
    return proc.returncode == 0


def build_base_image(profile: RepoProfile, *, quiet: bool = True) -> str:
    """Build (or reuse from cache) the base image for a profile."""
    ctx = WORK_DIR / "image" / profile.key
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "Dockerfile").write_text(render_dockerfile(profile), newline="\n")
    cmd = ["docker", "build", "-t", profile.image_tag, str(ctx)]
    if quiet:
        cmd.insert(2, "-q")
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"docker build failed:\n{proc.stdout}\n{proc.stderr}")
    return profile.image_tag


@dataclass
class RunResult:
    returncode: int
    output: str
    seconds: float


def run_script(
    image: str,
    script: str,
    *,
    mounts: dict[Path, str] | None = None,
    timeout: int = 1800,
    network: bool = False,
) -> RunResult:
    """Run a bash script inside a throw-away container."""
    mounts = mounts or {}
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        script_path = Path(tmp) / "run.sh"
        script_path.write_text(script, newline="\n")
        cmd = ["docker", "run", "--rm"]
        if not network:
            cmd += ["--network", "none"]
        cmd += ["-v", f"{Path(tmp).resolve()}:/forge-run:ro"]
        for host, target in mounts.items():
            cmd += ["-v", f"{Path(host).resolve()}:{target}"]
        cmd += [image, "bash", "/forge-run/run.sh"]
        start = time.monotonic()
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace",
            )
            out = (proc.stdout or "") + (proc.stderr or "")
            rc = proc.returncode
        except subprocess.TimeoutExpired as exc:
            out = f"TIMEOUT after {timeout}s\n{exc.stdout or ''}"
            rc = 124
        return RunResult(rc, out, time.monotonic() - start)
