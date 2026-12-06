# ForgeBench: technical explanation

## 1. Problem framing

A coding task for agent evaluation is only useful if three things are true:

1. **Valid.** On the untouched repository it scores 0, and with a correct
   implementation it scores 1. A broken implementation must not score 1.
2. **Fair.** Everything the hidden tests check is stated in the instruction,
   so a strong engineer could pass without guessing.
3. **Non-trivial and distinct.** It exercises real internals, and differs
   from the other tasks in behaviour, not just wording.

Most generators check (1) only partly, by running the oracle, and leave (2)
and (3) to luck. ForgeBench checks each property with an automated gate and
keeps the evidence.

## 2. Architecture

```
            ┌──────────── generative stage (model) ────────────┐   ┌──────── deterministic stage (no model) ────────┐
 repo  ──►  mine ──► plan ──► author ──► repair ◄─┐  harden ◄─┐  ──►  probe ─► quality ─► package ─► harbor ─► mutate ─► diversity ─► report
 @commit    AST      LLM +     instruction→        │          │      Docker   static     Harbor     nop/     AST        3-signal    REPORT.md
            surface  max-min   solution→tests      │          │      2x2 runs gates      0.25 pkg   oracle   mutants    distances   summary.json
                     select    (edits | agentic)   │          │
                                   └── gates ──────┴──────────┘
                                        ▼
                                     specs/<id>/   ← committed intermediate representation
```

The **spec** (`specs/<id>/`: `instruction.md`, `solution.patch`,
`tests/*.py`, `spec.toml`) is the hand-off point between the two stages.
Generation is expensive and depends on the model. Everything after the spec
is deterministic and reproducible, so judges can rerun the whole validation
pipeline (`forge validate`) without model access. They can also regenerate
with any backend, or replay a cached run exactly (`--backend replay`).

## 3. Stage details and design decisions

### 3.1 Mining (`surface.py`)
The library source is parsed into a feature surface map: public classes and
functions, constructor options, hook methods (`resolve_*`, `parse_*`,
`format_*`, `make_*`, `convert`, ...), subclass families and test
cross-references. From that, ranked **extension points** are derived:
- class families with three or more subclasses, which suggest a new member;
- classes with eight or more constructor options, which suggest a new option;
- hook methods, which suggest a behaviour change.

For click this yields 148 symbols and 65 extension points. The five shipped
tasks sit on five different top-ranked points: the `ParamType` family,
`Option` options, `Group.resolve_command`, `Context` settings with
`Command.make_context`, and `Group.format_commands`.

### 3.2 Planning (`generate/planner.py`)
The model proposes about 12 candidates as structured JSON. Each has an id,
category, subsystem, the new API names and acceptance criteria. Selection is
then deterministic:
- **Novelty filter.** A candidate is rejected if any `new_api` identifier
  already appears in the base source, so the feature can't already exist
  upstream.
- **Max-min diversity selection.** The pipeline repeatedly picks the
  candidate whose TF-IDF distance to everything already chosen is largest,
  and never takes two with the same (category, subsystem).

### 3.3 Authoring with repair (`generate/author.py`)
Writing the contract first is the key design choice. The instruction is
written before the code and fixes the exact API, the ordering and precedence
rules, and the exact error-message formats. The implementation and the tests
are then both written *against the instruction*.
- **Edit protocol.** For API backends the model returns SEARCH/REPLACE
  blocks, and each must match exactly once. This makes edits to a 3,800-line
  `core.py` reliable. Failures are fed back to the model. The `claude-code`
  backend can instead edit the worktree directly, and the diff is taken
  with git.
- **Repair loop** (up to N rounds). The findings from the quality gate and
  the probe, plus the relevant pytest failure output, go back to the model.
  It must decide whether the implementation, the tests or the instruction is
  wrong. The instruction is the contract and only changes when it is
  ambiguous or contradicts the repository's real behaviour.
- **Harden loop.** Surviving mutants (file, line, operator and source line)
  go back to the model, and the strengthened tests are accepted only if the
  task still passes the probe.

### 3.4 Probe (`probe.py`): empirical test lists
The full suite plus the hidden tests runs **2× on the base commit and 2×
with the solution**, in the exact Docker image Harbor uses. A small pytest
plugin (`verifier/forge_report.py`) records each outcome by exact node id.
JUnit's class-name mangling would make SWE-bench-style ids ambiguous, so it
isn't used.
- `fail_to_pass`: hidden tests that fail in every base run and pass in every
  solution run.
- `pass_to_pass`: existing tests that pass in all four runs. This filters
  flaky tests by construction.
- **Rejection reasons**: the patch doesn't apply; the solution breaks an
  existing test; a hidden test already passes on the base commit (it doesn't
  discriminate); a hidden test fails or flakes with the solution.

During development the probe found the image lacked `less`, which made
24 pager tests fail on the base commit. `less` was added to the
environment, so **all 2434 existing tests pass at the base commit**, as the
spec requires.

### 3.5 Quality gates (`quality.py`)
- **Spec/test alignment.** Every identifier the tests use that is absent from
  the base source (`Duration`, `allow_abbreviations`, `response_file_prefix`,
  ...) must be named in `instruction.md`.
- **Message alignment.** The literal parts of every error message the tests
  assert must appear in the instruction.
- **No leakage.** The instruction must not contain lines of the solution.
- **Determinism.** Tests may not use `sleep`, randomness, sockets or
  deprecated APIs. click runs pytest with `filterwarnings = error`.
- **Scope.** The patch only touches `src/click`, adds at least 10 lines, and
  its new imports follow click's `test_imports.py` allow-list.

### 3.6 Harbor packaging (`package.py`) and verifier
- `environment/Dockerfile` fetches **only** the base commit (depth 1, so no
  future history leaks), installs the package and pytest, and contains no
  task files. `harbor lint` raises no `agent-image-test-leak` finding.
- `tests/test.sh` runs these steps:
  1. **Anti-tamper:** `git checkout <base> -- tests pyproject.toml` and
     `git clean tests/`.
  2. Copy in the hidden tests.
  3. Run the suite once with the node-id reporter.
  4. Run `grade.py` with the spec's reward rules: any regression failure
     gives 0.0; otherwise the reward is the share of feature tests passing.
     Harbor gets `reward.txt`, and `grading.json` holds the full breakdown.
- **Verifier mode.** `environment_mode = "shared"` is declared on purpose.
  A SWE-style verifier has to grade the agent's modified repository, and
  the anti-tamper step offsets the risk of sharing a sandbox. This is the only
  `harbor lint` finding.
- `task.toml` records `[metadata] base_commit` (all 40 characters), the
  repository, tag, licence, category, subsystem, the F2P/P2P counts and a
  SHA-256 of the spec for provenance.

### 3.7 Mutation testing (`container/mutate.py`)
This runs inside the task image. Only the **lines the solution adds** are
mutated, because the question is whether the hidden tests pin down the
new behaviour.
- **Operators:** comparison swap, `and`/`or`, drop `not`, negate a condition,
  constant changes, `return None`, `raise` → `pass`, drop a call statement,
  arithmetic swap, `break`/`continue`. Docstrings are excluded.
- **Two controls:** the reference solution passes, and an `ast.unparse`
  round-trip of the mutated files passes. Together they show a kill is
  caused by the mutation and not by the harness.
- Sampling is deterministic (seed and cap).

Results: duration **0.96**, the other four **1.00**. The three duration
survivors are on behaviour the instruction deliberately leaves unspecified
(`__repr__`, and the wording of the `min > max` `ValueError`). Two real gaps
the mutants exposed were fixed: numeric `0` input, and the `--` token
reaching the parser.

### 3.8 Variation metrics (`diversity.py`)
Three independent distances are computed for each task pair, each in [0, 1]:
- **code**: Jaccard distance over the symbols the patch touches, with each
  hunk mapped to its innermost enclosing function in the base AST;
- **behaviour**: Jaccard distance over the public API the hidden tests use;
- **text**: TF-IDF cosine distance between the instructions.

The pipeline also requires distinct (category, subsystem) labels. The same
metric serves as the generator's rejection gate (`is_too_similar`).

### 3.9 LLM clarity review (`review.py`, `forge review`)
SWE-bench Verified used human annotators to decide whether an issue was
specified well enough to solve. ForgeBench automates that check. A separate
reviewer call sees **only** `instruction.md` and the hidden tests, never the
solution. For every test function it answers: could a reasonable
implementation that follows the instruction fail this test? It returns a
clarity score from 1 to 5, a verdict per test and a list of concrete
ambiguities, all written to `evidence/review/<id>.json`. A task passes when
clarity is at least 4 and no test is flagged as underspecified. This is the
semantic counterpart of the static identifier and message alignment gates.

### 3.10 Results dashboard (`dashboard.py`)
`forge report` also renders `evidence/dashboard.html`, a self-contained page
with no external assets. It shows the KPIs, the validation matrix (nop,
oracle, mutation score, clarity), any real agent runs, a pairwise variation
heat map and the reviewed surviving mutants.

## 4. How the five tasks differ

| | duration | option rules | abbreviations | response files | help sections |
|-|-|-|-|-|-|
| kind of change | new value type | cross-parameter validation | command dispatch | argv preprocessing | output rendering |
| code touched | `types.py` | `Option.__init__`, `Command.parse_args` | `Group.__init__`, `resolve_command` | `Context.__init__`, `make_context` | `Command.__init__`, `Group.format_commands` |
| hard parts | regex grammar (unit order, `m` vs `ms`), bounds, info dict | `ParameterSource` semantics, declaration-order precedence, eager `--help`, resilient parsing | exact-match precedence, hidden commands, normalisation, chain mode, lazy groups | recursion and cycles, `@@` escape, `--` terminator, expand-once-at-root | ordering policy, empty sections, nested groups, `CommandCollection` |
| failure mode tested | parsing | rule interaction | ambiguity | file system and state | layout |

## 5. Assumptions
- A task "starts from a real commit where all existing tests pass". The base
  is the `8.5.1` release tag, and the probe confirms 2434/2434 tests pass in
  the task image.
- **Features must not exist upstream.** This is checked against the base
  source (the novelty filter) and by inspecting click's code. All five
  features are absent at 8.5.1.
- **Verification runs offline.** pytest is baked into the image, and test.sh
  does no network access or runtime installs.
- **Pass-to-pass is the entire existing suite**, minus nothing. Since every
  test passes at base, no test is excluded.

## 6. Reused components
- **Harbor 0.25:** task format, `nop` and `oracle` agents, `harbor lint`.
- **pytest:** the plugin hooks behind the node-id reporter.
- **Python `ast`:** mining, mutation and analysis.
- **Click** (the target repository) is also used to build ForgeBench's own
  CLI.

## 7. Models and tools (declared)
- **Claude Opus 5.5** (`claude-opus-5-5`), through **Claude Code**, was the
  generator model for the five shipped specs. It played the planner and
  author roles described above (instruction, reference patch, hidden tests,
  repairs) and also helped build ForgeBench's code.
- Every gate failure during generation, and how it was fixed, is logged in
  `evidence/generation_log.md`. Six findings were caught automatically, and
  none of the shipped artifacts were edited outside the gates.
- The pipeline's model layer is backend-agnostic (`anthropic`,
  OpenAI-compatible, `claude-code`, `replay`), with a content-addressed cache
  for reproducibility.

## 7a. Real agent run (attempted)
`help-command-sections` was run through Harbor with the stock `gemini-cli`
agent (v0.72.0, `gemini-3.5-flash`), using
`harbor run -p tasks/help-command-sections -a gemini-cli -m gemini/gemini-3.5-flash`.
After 83 s the agent was stopped by the Gemini free tier's
`ApiRateLimitError`. Harbor's verifier still ran on the untouched worktree
and scored it **0.0**: all 13 F2P tests failed and P2P stayed intact. This
shows the package works end to end with a third-party agent. It is not a
difficulty measurement (`evidence/agent_results.json`).

## 8. Limitations and next steps
- The surface miner is Python-specific. Support for zod (TypeScript) and
  jsoncpp (C++) would need a tree-sitter front end and a profile per
  repository. The probe, packaging and Harbor stages are already
  language-agnostic.
- Equivalent mutants are reviewed by hand (listed in the report). An LLM
  judge could label them automatically.
- Difficulty calibration needs paid-tier agent runs (`-a claude-code`,
  `-a codex`, `-a gemini-cli`), with k attempts per task. The free tier rate
  limit stopped the one run we tried (section 7a).
