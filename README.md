# ForgeBench

[![CI](https://github.com/deepakm0003/forge-bench/actions/workflows/ci.yml/badge.svg)](https://github.com/deepakm0003/forge-bench/actions/workflows/ci.yml) ![Harbor](https://img.shields.io/badge/harbor-0.25-blue) ![License](https://img.shields.io/badge/license-MIT-green)

**A self-validating coding task factory for Harbor.**
ForgeBench reads a real repository and produces realistic feature-development
tasks for evaluating AI coding agents. Each task comes with a requirement
document, a reference implementation, hidden tests and a Harbor 0.25 package.
No task is published until it passes a series of automated gates, and every
claim about it is backed by evidence you can rerun.

> Innodata AI Hackathon 2026 · Track 1 (Coding Task Factory) · repository: **pallets/click**
> @ `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (release tag `8.5.1`, where all 2434 existing tests pass)

| | |
|---|---|
| Tasks shipped | 5 feature tasks in 5 different subsystems ([`tasks/`](tasks)) |
| Harbor matrix | every task: **nop = 0.0**, **oracle = 1.0** ([`evidence/REPORT.md`](evidence/REPORT.md)) |
| Hidden tests | 128 fail-to-pass tests · 2434 pass-to-pass regression tests per task, derived empirically |
| Test strength | mutation score **0.99 mean** (4 tasks at 1.00) over the code the solution adds |
| Variation | minimum pairwise combined distance 0.80, mean 0.90 (code, behaviour and text signals) |
| Dashboard | [`evidence/dashboard.html`](evidence/dashboard.html), one self-contained page with every metric |
| Third-party agent | `gemini-cli` ran through Harbor on our package and was graded end to end ([`evidence/agent_results.json`](evidence/agent_results.json)) |

## Why it is different

Most task generators stop at "the oracle passes". ForgeBench treats each task
as a claim to be proven, and puts every candidate through these gates:

1. **Contract first.** `instruction.md` is written before the code and fixes
   the exact API, the ordering rules and the error-message formats. The hidden
   tests check exactly that contract.
2. **Empirical test lists.** `fail_to_pass` and `pass_to_pass` are never
   written by hand. The probe runs the full suite twice on the base commit and
   twice with the solution, inside the task's own Docker image, then classifies
   each test from what it observed. Flaky tests are filtered out, and
   regressions or non-discriminating tests reject the task.
3. **Official Harbor matrix.** `harbor run -a nop` must give 0.0 and
   `-a oracle` must give 1.0, using the commands from the hackathon guide.
4. **Mutation testing.** Only the lines the reference solution adds are
   mutated with AST operators. If a broken implementation passes the hidden
   tests, the tests get hardened (see [`evidence/generation_log.md`](evidence/generation_log.md)).
   Two control runs check the mutation harness itself: the solution must pass,
   and an `ast.unparse` round-trip must not change the result.
5. **Static quality gates.** Every new identifier the tests use must appear
   in the instruction. The instruction must not leak solution code. Tests may
   not sleep, use randomness or touch the network. Imports must follow click's
   import policy. Harbor's own `harbor lint` is run too.
6. **Diversity gate.** Each candidate is measured against the accepted tasks
   on code footprint, the API its tests exercise and instruction text, and is
   rejected if it is too close to one of them.
7. **LLM clarity review.** A separate reviewer model sees only the
   instruction and the hidden tests, never the solution. It flags any test
   that a faithful implementation could still fail (`forge review`), which
   automates the "SWE-bench Verified" annotation step.
8. **Anti-tamper verifier.** Before grading, `tests/test.sh` restores the
   repository's own `tests/` and `pyproject.toml` to the base commit, so an
   agent cannot pass by editing the regression suite.

## Quick start

Requirements: Python ≥ 3.11, Git, Docker (running) and the Harbor CLI 0.25.x.

```bash
git clone https://github.com/deepakm0003/forge-bench && cd forge-bench
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[harbor]"
forge doctor                     # checks python / git / docker / harbor
forge validate                   # full deterministic pipeline, ~10 min
```

`forge validate` runs these stages and writes everything to `evidence/`:

```
probe      empirical fail_to_pass / pass_to_pass in Docker (2 runs per side)
quality    static gates
package    Harbor packages -> tasks/<id>/
harbor     harbor run -a nop / -a oracle for every task (expects 0.0 / 1.0)
mutate     mutation testing of hidden tests
diversity  pairwise variation metrics
report     evidence/REPORT.md + summary.json + dashboard.html (visual summary)
```

Validate a single task by hand with the official commands:

```bash
harbor run -p tasks/duration-param-type -a nop    -k 1 -o jobs --no-delete -y   # reward 0.0
harbor run -p tasks/duration-param-type -a oracle -k 1 -o jobs --no-delete -y   # reward 1.0
```

### Generating new tasks

Put credentials in a git-ignored `.env` file in the repo root (loaded automatically), e.g. for Gemini:

```
FORGE_BACKEND=openai
OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
GEMINI_API_KEY=<your key>
FORGE_MODEL=gemini-3.5-flash
```

```bash
export ANTHROPIC_API_KEY=...                      # or use .env as above
forge mine                                        # feature surface map -> evidence/surface.json
forge generate -n 5 --backend anthropic           # plan -> author -> repair -> gates -> specs/
forge validate                                    # package + prove the new specs
```

Supported backends: `anthropic`, `openai` (any OpenAI-compatible endpoint:
OpenAI, Gemini, OpenRouter, vLLM, Ollama), `claude-code` (headless Claude Code,
which can edit the worktree itself), and `replay` (cache only, so a previous
generation run reproduces exactly). Every model call is cached in
`.work/llm-cache/`.

### Running in a container (standardised judge environment)

```bash
docker build -t forgebench .
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" forgebench validate
```

The repository is mounted at the same absolute path, so the sandbox can
bind-mount staging folders through the host Docker daemon.

## The five tasks

| Task | Kind of change | Where in click | F2P tests |
|------|----------------|----------------|----------:|
| [`duration-param-type`](tasks/duration-param-type/instruction.md) | **new type**: `click.Duration` parses `1h30m`, `500ms`, `2d` into `timedelta`, with inclusive bounds | `types.ParamType` family | 46 |
| [`option-dependency-rules`](tasks/option-dependency-rules/instruction.md) | **validation rule**: `Option(requires=…, conflicts_with=…)` using `ParameterSource` (env and prompt count, defaults don't) | `Command.parse_args` post-processing | 21 |
| [`group-command-abbreviations`](tasks/group-command-abbreviations/instruction.md) | **dispatch**: `Group(allow_abbreviations=True)`, unique prefixes resolve, ambiguous ones list candidates | `Group.resolve_command` | 25 |
| [`response-file-arguments`](tasks/response-file-arguments/instruction.md) | **input preprocessing**: `@file` expansion with nesting, `@@` escapes, `--` terminator, cycle detection | `Context` + `Command.make_context` | 23 |
| [`help-command-sections`](tasks/help-command-sections/instruction.md) | **help output**: `Command(help_section=…)`, `Group(section_order=…)` | `Group.format_commands` | 13 |

Each folder follows the Harbor layout: `instruction.md`, `task.toml` (with
`[metadata] base_commit`), `environment/Dockerfile`, `solution/`
(`solve.sh` + `solution.patch`) and `tests/` (`test.sh`, `fail_to_pass.json`,
`pass_to_pass.json`, the hidden feature tests and the grading harness).

## Repository layout

```
forgebench/            the pipeline (python package, `forge` CLI)
  surface.py           AST mining -> feature surface map + ranked extension points
  generate/            planner, author agent, repair/harden loops, LLM backends, edit protocol
  probe.py             empirical F2P/P2P classification in Docker
  quality.py           static gates          diversity.py   variation metrics
  package.py           Harbor emitter        harbor_runner.py  nop/oracle matrix
  mutation.py, container/mutate.py           mutation testing
  verifier/            forge_report.py (pytest plugin) + grade.py (reward rules)
specs/                 generated task specs (source of truth for packaging)
tasks/                 Harbor task packages (sample outputs)
evidence/              REPORT.md, summary.json, harbor logs, mutation reports, generation log
docs/TECHNICAL.md      design decisions, assumptions, models and tools used
tests/                 unit tests for ForgeBench itself
```

## Tools and models declared

- **Harbor 0.25.0** (task format, nop/oracle agents, `harbor lint`), **Docker**, **pytest 8.4.1**.
- **Claude Opus 5.5** (`claude-opus-5-5`), used through Claude Code, served
  as the generator model for the five shipped specs (planner and author
  stages). It also helped build this codebase.
- **Gemini 3.5 Flash** (OpenAI-compatible endpoint) for live generation
  runs, the clarity reviewer and the `gemini-cli` agent run.
- No other models. Deterministic stages use only the Python standard library
  plus Click.

See [`docs/TECHNICAL.md`](docs/TECHNICAL.md) for design decisions, and
[`evidence/REPORT.md`](evidence/REPORT.md) for the numbers.
