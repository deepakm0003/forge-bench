"""pytest plugin: write an exact per-test outcome report keyed by node id.

Loaded with ``-p forge_report``.  The report path is taken from the
``FORGE_REPORT`` environment variable.  Unlike JUnit XML, node ids are kept
verbatim, so they can be matched 1:1 against fail_to_pass.json /
pass_to_pass.json (SWE-bench style).

Outcome per test: ``passed`` | ``failed`` | ``skipped``.  A failure in any
phase (setup / call / teardown) marks the test as failed.
"""

from __future__ import annotations

import json
import os

_results: dict[str, str] = {}
_collection_errors: list[str] = []


def pytest_runtest_logreport(report):  # noqa: D103
    nodeid = report.nodeid
    current = _results.get(nodeid)

    if report.failed:
        _results[nodeid] = "failed"
        return

    if current == "failed":
        return

    if report.skipped:
        _results[nodeid] = "skipped"
        return

    if report.when == "call" and report.passed:
        _results[nodeid] = "passed"


def pytest_collectreport(report):  # noqa: D103
    if report.failed:
        _collection_errors.append(report.nodeid)


def pytest_sessionfinish(session, exitstatus):  # noqa: D103
    path = os.environ.get("FORGE_REPORT")
    if not path:
        return
    data = {
        "exitstatus": int(exitstatus),
        "collection_errors": sorted(_collection_errors),
        "tests": dict(sorted(_results.items())),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
