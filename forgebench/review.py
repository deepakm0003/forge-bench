"""LLM review of requirement clarity (automated "SWE-bench Verified" check).

SWE-bench Verified had humans label whether an issue is specified well enough
to be solvable. ForgeBench automates the same question with an independent
model call: given ONLY instruction.md and the hidden tests, is every behaviour
the tests assert derivable from the instruction?

Output per task (evidence/review/<id>.json):
  * clarity score 1-5 (5 = an expert could pass all tests from the text alone)
  * per-test verdict: "specified" | "underspecified" with a reason
  * concrete ambiguities, if any

Gate: a task passes when clarity >= 4 and no test is underspecified.
The reviewer is a *different role* from the author and sees no solution code.
"""

from __future__ import annotations

import json
import re

from .config import EVIDENCE_DIR
from .generate.edits import extract_json
from .generate.llm import LLM
from .spec import TaskSpec

SYSTEM = """\
You are a strict benchmark reviewer. You audit coding tasks for evaluating AI
agents. A task is FAIR only if a skilled engineer who reads nothing but the
instruction could implement the feature and pass every hidden test without
guessing (exact names, signatures, error messages, ordering rules, defaults).
You never see the reference solution. Be precise and conservative: flag a test
as underspecified only if a reasonable implementation that follows the
instruction could fail it."""

PROMPT = """\
<instruction>
{instruction}
</instruction>

<hidden_tests>
{tests}
</hidden_tests>

Review every test function listed here: {names}

Respond with ONLY a JSON object:
{{
  "clarity": <integer 1-5>,
  "tests": [{{"name": "<test function>", "verdict": "specified" | "underspecified", "reason": "<short, only if underspecified>"}}],
  "ambiguities": ["<concrete ambiguity in the instruction>", ...],
  "summary": "<one sentence>"
}}
"""


def review(spec: TaskSpec, llm: LLM) -> dict:
    names = []
    for src in spec.test_files.values():
        names += re.findall(r"^def (test_\w+)", src, flags=re.M)
    tests = "\n\n".join(f"# {n}\n{src}" for n, src in spec.test_files.items())
    raw = llm.complete(SYSTEM, PROMPT.format(instruction=spec.instruction, tests=tests,
                                             names=", ".join(names)), tag=f"{spec.id}:review")
    data = extract_json(raw)
    verdicts = data.get("tests", [])
    under = [t for t in verdicts if str(t.get("verdict", "")).lower() == "underspecified"]
    result = {
        "task_id": spec.id,
        "reviewer": f"{llm.backend}:{llm.model}",
        "clarity": data.get("clarity"),
        "tests_reviewed": len(verdicts),
        "tests_total": len(names),
        "underspecified": under,
        "ambiguities": data.get("ambiguities", []),
        "summary": data.get("summary", ""),
    }
    result["passed"] = bool(isinstance(result["clarity"], int) and result["clarity"] >= 4 and not under)
    dest = EVIDENCE_DIR / "review"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"{spec.id}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result
