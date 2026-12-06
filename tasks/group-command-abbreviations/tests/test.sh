#!/bin/bash
# ForgeBench verifier for task 'group-command-abbreviations' (pallets/click @ 8.5.1)
#
# 1. Anti-tamper: restore the repository's own test-suite and config to the
#    base commit, so the agent cannot game regression tests by editing them.
# 2. Install the hidden feature tests.
# 3. Run the whole suite once with a node-id exact reporter.
# 4. Grade: any pass_to_pass failure -> 0.0, else share of passing fail_to_pass.
set -uo pipefail
cd /app
mkdir -p /logs/verifier

BASE_COMMIT=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
git checkout -q "$BASE_COMMIT" -- tests pyproject.toml 2>/dev/null || echo "[forge] warning: could not restore protected paths"
git clean -fdq -- tests 2>/dev/null || true

cp /tests/feature/test_*.py tests/

export PYTHONPATH="/tests/harness${PYTHONPATH:+:$PYTHONPATH}"
export FORGE_REPORT=/logs/verifier/report.json
python -m pytest tests -p forge_report -p no:cacheprovider \
    --continue-on-collection-errors -q -rfE > /logs/verifier/pytest.log 2>&1
echo "[forge] pytest exit status: $?"
tail -n 25 /logs/verifier/pytest.log

python /tests/harness/grade.py \
    --report /logs/verifier/report.json \
    --f2p /tests/fail_to_pass.json \
    --p2p /tests/pass_to_pass.json \
    --out-dir /logs/verifier
