"""Repository profiles and global paths.

A *profile* captures everything the factory needs to know about a target
repository: where it lives, the pinned base commit, how to build it and how to
run its test-suite.  Adding a new repository means adding a profile - the rest
of the pipeline is repository-agnostic.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPECS_DIR = ROOT / "specs"
TASKS_DIR = ROOT / "tasks"
EVIDENCE_DIR = ROOT / "evidence"
WORK_DIR = Path(os.environ.get("FORGE_WORKDIR", ROOT / ".work"))
VERIFIER_SRC = Path(__file__).resolve().parent / "verifier"


@dataclass(frozen=True)
class RepoProfile:
    key: str
    name: str  # org/name
    url: str
    base_commit: str
    base_tag: str
    language: str
    license: str
    python_image: str
    source_root: str  # package source directory inside the repo
    test_dir: str
    install_cmd: str
    test_runner: str
    pytest_pin: str = "pytest==8.4.1"
    # Files the verifier restores to the base commit before grading, so that an
    # agent cannot game the regression suite by editing existing tests.
    protected_paths: tuple[str, ...] = ("tests", "pyproject.toml")
    # stdlib modules the library is allowed to import (click enforces this in
    # tests/test_imports.py) - surfaced to the generator as a hard constraint.
    constraints: tuple[str, ...] = field(default_factory=tuple)

    @property
    def short_commit(self) -> str:
        return self.base_commit[:12]

    @property
    def image_tag(self) -> str:
        return f"forgebench/{self.key}-base:{self.short_commit}"


CLICK = RepoProfile(
    key="click",
    name="pallets/click",
    url="https://github.com/pallets/click.git",
    base_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
    base_tag="8.5.1",
    language="python",
    license="BSD-3-Clause",
    python_image="python:3.12-slim",
    source_root="src/click",
    test_dir="tests",
    install_cmd="pip install --no-cache-dir -e . pytest==8.4.1",
    test_runner="pytest",
    constraints=(
        "Only import stdlib modules already allowed by tests/test_imports.py "
        "(e.g. os, re, datetime, typing, collections) inside src/click.",
        "Do not change the output of existing to_info_dict() methods; "
        "tests/test_info_dict.py compares them exactly.",
        "Keep all existing public behaviour backwards compatible: new features "
        "must be opt-in.",
    ),
)

PROFILES = {CLICK.key: CLICK}


def get_profile(key: str = "click") -> RepoProfile:
    try:
        return PROFILES[key]
    except KeyError:
        raise SystemExit(f"Unknown repository profile {key!r}; known: {sorted(PROFILES)}")
