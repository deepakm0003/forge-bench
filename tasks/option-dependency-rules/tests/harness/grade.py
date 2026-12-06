"""Compute the Harbor reward from a forge_report.json.

Reward rules (hackathon spec):
  * any pass_to_pass (regression) test not passing  -> 0.0
  * otherwise -> share of fail_to_pass (feature) tests that pass
    (1.0 when all feature tests pass)

Writes ``reward.txt`` (single float) and ``grading.json`` (full breakdown) to
the output directory.  Uses only the standard library so it runs in the task
image without extra dependencies.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def grade(report: dict, f2p: list[str], p2p: list[str]) -> dict:
    tests = report.get("tests", {})

    def status(nodeid: str) -> str:
        return tests.get(nodeid, "missing")

    p2p_failing = [t for t in p2p if status(t) != "passed"]
    f2p_passing = [t for t in f2p if status(t) == "passed"]
    f2p_failing = [t for t in f2p if status(t) != "passed"]

    if p2p_failing:
        reward = 0.0
    elif not f2p:
        reward = 0.0
    else:
        reward = round(len(f2p_passing) / len(f2p), 4)

    return {
        "reward": reward,
        "fail_to_pass": {
            "total": len(f2p),
            "passed": len(f2p_passing),
            "failing": {t: status(t) for t in f2p_failing},
        },
        "pass_to_pass": {
            "total": len(p2p),
            "passed": len(p2p) - len(p2p_failing),
            "failing": {t: status(t) for t in p2p_failing},
        },
        "collection_errors": report.get("collection_errors", []),
        "pytest_exitstatus": report.get("exitstatus"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True)
    ap.add_argument("--f2p", required=True)
    ap.add_argument("--p2p", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    f2p = json.loads(Path(args.f2p).read_text())
    p2p = json.loads(Path(args.p2p).read_text())

    try:
        report = json.loads(Path(args.report).read_text())
    except (OSError, ValueError):
        # pytest never produced a report (e.g. the package no longer imports):
        # every test counts as failing.
        report = {"tests": {}, "collection_errors": ["<no report>"], "exitstatus": None}

    result = grade(report, f2p, p2p)
    (out / "grading.json").write_text(json.dumps(result, indent=1))
    (out / "reward.txt").write_text(f"{result['reward']}\n")

    print(
        f"[forge] feature tests {result['fail_to_pass']['passed']}/{result['fail_to_pass']['total']}"
        f" | regression tests {result['pass_to_pass']['passed']}/{result['pass_to_pass']['total']}"
        f" | reward {result['reward']}"
    )
    for t, s in list(result["fail_to_pass"]["failing"].items())[:20]:
        print(f"[forge]   feature   {s:8} {t}")
    for t, s in list(result["pass_to_pass"]["failing"].items())[:20]:
        print(f"[forge]   regression {s:8} {t}")


if __name__ == "__main__":
    main()
