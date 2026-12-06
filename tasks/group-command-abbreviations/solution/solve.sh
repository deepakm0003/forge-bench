#!/bin/bash
# Reference solution: apply the patch produced by the ForgeBench author stage.
set -euo pipefail
cd /app
git apply --whitespace=nowarn /solution/solution.patch
git status --short
