"""Local clone + worktree management for the target repository."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .config import WORK_DIR, RepoProfile


def git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", *args], cwd=cwd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def ensure_clone(profile: RepoProfile) -> Path:
    """Clone the repository (once) and make sure base_commit is present."""
    path = WORK_DIR / "repo" / profile.key
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--quiet", "--no-checkout", profile.url, str(path))
        git("config", "core.autocrlf", "false", cwd=path)
    if git("cat-file", "-t", profile.base_commit, cwd=path, check=False).strip() != "commit":
        git("fetch", "--quiet", "origin", profile.base_commit, cwd=path)
    git("checkout", "--quiet", "--detach", profile.base_commit, cwd=path)
    return path


def make_worktree(profile: RepoProfile, name: str) -> Path:
    """A fresh worktree at base_commit for the author stage."""
    clone = ensure_clone(profile)
    wt = WORK_DIR / "worktrees" / name
    if wt.exists():
        git("worktree", "remove", "--force", str(wt), cwd=clone, check=False)
        shutil.rmtree(wt, ignore_errors=True)
    git("worktree", "add", "--quiet", "--detach", str(wt), profile.base_commit, cwd=clone)
    return wt


def diff(worktree: Path, paths: list[str] | None = None) -> str:
    git("add", "-A", "--intent-to-add", ".", cwd=worktree, check=False)
    args = ["diff", "--no-color", "--no-ext-diff"]
    if paths:
        args += ["--", *paths]
    return git(*args, cwd=worktree)
