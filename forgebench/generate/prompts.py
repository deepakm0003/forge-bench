"""Prompt templates for the planner and author agents.

The prompts encode the task-quality rubric the deterministic gates later
enforce, so most candidates pass first time and repair rounds stay short.
"""

from __future__ import annotations

PLANNER_SYSTEM = """\
You are a senior maintainer of {repo} designing realistic FEATURE requests that
a strong engineer could implement in 1-3 hours. You produce benchmark tasks
for evaluating AI coding agents, so every task must be precisely specifiable
and verifiable by deterministic hidden tests.

Hard rules for every proposal:
- New functionality or a change of existing behaviour - never a bug fix.
- Opt-in and backwards compatible: existing behaviour and tests stay valid.
- Must NOT already exist in the repository (check the API surface given).
- Testable offline and deterministically: no network, no timing, no randomness.
- Touches real internals (parsing, dispatch, formatting, validation ...), not a
  trivial alias or a one-line flag.
- Each proposal must differ from every other (and from the existing tasks) in
  behaviour, rules or interactions - not just naming. Use different
  subsystems and different kinds of change.
{constraints}
"""

PLANNER_PROMPT = """\
{surface}

Existing accepted tasks (do NOT propose anything similar):
{existing}

Propose {n} candidate features. Respond with ONLY a JSON list; each item:
{{
  "id": "kebab-case-id",
  "title": "imperative title",
  "category": "one of: new-type | validation-rule | dispatch | input-preprocessing | help-output | context-setting | completion | testing-utility | output-formatting | other",
  "subsystem": "dotted area, e.g. core.group-resolution",
  "summary": "two sentences: what the user gets and why it is realistic",
  "new_api": ["names of NEW public identifiers / keyword arguments introduced"],
  "extension_points": ["Class.method or module symbols the implementation touches"],
  "acceptance_criteria": ["precise, testable behaviours incl. edge cases and exact error messages"]
}}
"""

AUTHOR_SYSTEM = """\
You are an expert {language} engineer contributing to {repo} at commit
{base_commit} (tag {base_tag}). You write production-quality code that follows
the project's existing style, typing and docstring conventions.
Repository constraints:
{constraints}
"""

INSTRUCTION_PROMPT = """\
Write the requirement document (instruction.md) for this feature task. It is
the ONLY thing the engineer implementing it will see, and hidden tests will
check exactly what it specifies.

Feature plan:
{plan}

Relevant source excerpts:
{context}

Requirements for the document:
- Start with a '# Title' and 2-4 sentences of motivation.
- '## Public API': exact names, signatures, defaults, where they live, how
  they are exported, attribute names and stored types.
- '## Behaviour' sections with numbered, unambiguous rules incl. ordering,
  precedence and edge cases.
- '## Errors': the exception type and the EXACT message format for every
  error, with a concrete example.
- '## Notes': backwards compatibility; keep the existing test-suite passing.
- Do not include implementation code (signatures and small usage examples are
  fine). Do not mention hidden tests.
Return only the markdown inside <instruction></instruction> tags.
"""

IMPLEMENT_PROMPT = """\
Implement the following feature in the repository.

<instruction>
{instruction}
</instruction>

Current source of the files you will most likely change:
{context}

Return ONLY SEARCH/REPLACE edit blocks in this exact format (SEARCH must copy
existing lines exactly and match exactly once; use several small blocks):

FILE: {source_root}/<file>.py
<<<<<<< SEARCH
<existing lines>
=======
<new lines>
>>>>>>> REPLACE

Do not modify tests. Follow the project's style (type hints, docstrings with
versionadded/versionchanged notes, gettext `_()` for user-facing messages).
"""

TESTS_PROMPT = """\
Write the hidden pytest test module for this feature. Tests must verify the
behaviour specified in the instruction - nothing more - so that ANY correct
implementation passes and incorrect ones fail.

<instruction>
{instruction}
</instruction>

Reference implementation (for orientation only; do not test private details):
```diff
{diff}
```

Rules:
- One module named `{test_name}`; import the library normally
  (e.g. `import click`, `from click.testing import CliRunner`).
- Access new APIs inside test functions (not at import time) so each test
  fails individually on the unmodified repository.
- Every test must FAIL on the unmodified repository and PASS with a correct
  implementation. Do not add tests for behaviour that already exists.
- Cover every rule, edge case, precedence/ordering rule and the exact error
  messages from the instruction. Prefer parametrization for tables of cases.
- Deterministic and offline: no sleep, randomness, network or wall-clock.
- The repository runs pytest with warnings as errors: never use deprecated
  APIs (e.g. CliRunner.isolated_filesystem - use tmp_path + monkeypatch.chdir).
Return only the module inside a single ```python fenced block.
"""

REPAIR_PROMPT = """\
The task candidate failed automated validation. Fix it.

<instruction>
{instruction}
</instruction>

Current reference implementation diff:
```diff
{diff}
```

Current hidden tests ({test_name}):
```python
{tests}
```

Validation findings:
{findings}

Relevant pytest output:
```
{log}
```

Decide for EACH finding whether the implementation, the tests or the
instruction is wrong. The instruction is the contract: only change it when it
is ambiguous or contradicts the repository's actual behaviour.
Respond with any of these sections (omit the ones you do not change):
<edits>
FILE: {source_root}/<file>.py
<<<<<<< SEARCH
<existing lines copied exactly from the CURRENT source>
=======
<new lines>
>>>>>>> REPLACE
</edits>
<tests> the complete corrected test module </tests>
<instruction> the complete corrected instruction </instruction>
<rationale> one paragraph </rationale>
"""

HARDEN_PROMPT = """\
Mutation testing shows the hidden tests do not detect these deliberately
broken variants of the reference implementation (each line is
`file:line operator description | original source line`):

{survivors}

<instruction>
{instruction}
</instruction>

Current hidden tests:
```python
{tests}
```

Add or strengthen tests so that every survivor that violates behaviour
specified in the instruction is detected. Ignore survivors that only change
unspecified behaviour (docstrings, __repr__, unspecified message wording).
Return the complete test module in a single ```python fenced block.
"""
