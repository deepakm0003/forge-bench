<div align="center">

# ForgeBench

### A self-validating coding task factory for Harbor

![Harbor](https://img.shields.io/badge/harbor-0.25-3b5bdb)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)
![Tasks](https://img.shields.io/badge/tasks-5%2F5%20harbor--valid-14804a)
![Mutation](https://img.shields.io/badge/mutation%20score-0.99-14804a)
![Clarity](https://img.shields.io/badge/clarity%20review-5%2F5-14804a)
![License](https://img.shields.io/badge/license-MIT-green)

**Innodata AI Hackathon 2026 · Track 1: Coding Task Factory · target repository `pallets/click`**

**[Live dashboard](https://creative-selkie-4bc132.netlify.app)** · **[Demo video](https://drive.google.com/drive/folders/19ElFuSA5HDiBUBxOmVWpHMJWf-WhCY0P?usp=sharing)** · [Deck](docs/ForgeBench_Idea_Submission.pdf) · [Report](evidence/REPORT.md) · [Technical document](docs/TECHNICAL.md) · [Tasks](tasks)

</div>

---

ForgeBench reads a real repository and produces **feature-development tasks** for
evaluating AI coding agents. Each task includes a requirement document, a
reference implementation, hidden tests and a ready-to-run **Harbor 0.25**
package. Nothing ships on trust. Every task is **proven** by execution, by
mutation testing and by an independent clarity review, and all of that
evidence is committed and can be rerun with one command.

100% of tasks pass validation (5/5: nop = 0.0, oracle = 1.0) · 99% mutation kill rate (the hidden tests catch 99% of injected bugs) · 5/5 clarity score from an independent reviewer, with 0 of 90 tests underspecified · 2,434 regression tests guarding every task

## Results at a glance

<div align="center">

| Harbor matrix | Hidden tests | Regression guard | Mutation score | Clarity review | Task variation |
|:---:|:---:|:---:|:---:|:---:|:---:|
| **5 / 5**<br><sub>nop = 0.0 · oracle = 1.0</sub> | **128**<br><sub>fail-to-pass</sub> | **2,434**<br><sub>pass-to-pass per task</sub> | **0.99**<br><sub>4 of 5 tasks at 1.00</sub> | **5.0 / 5**<br><sub>0 of 90 tests underspecified</sub> | **0.90**<br><sub>mean pairwise distance</sub> |

</div>

> Base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (click release `8.5.1`).
> All 2,434 existing tests pass there, inside the task's own Docker image.
> Live dashboard with charts: **https://creative-selkie-4bc132.netlify.app**.

## Architecture

```mermaid
flowchart TB
    R[("pallets/click @ base_commit")]:::repo

    subgraph G["Generate · model-driven"]
        direction LR
        M["Mine<br/>AST surface map<br/>65 extension points"] --> P["Plan<br/>novelty filter +<br/>max-min diversity"] --> A["Author<br/>instruction → patch → tests<br/>contract-first"]
    end

    S[["specs/&lt;id&gt;/ · instruction · patch · tests"]]:::spec

    subgraph V["Prove · deterministic, no model needed"]
        direction LR
        PR["Probe<br/>suite ×2 base, ×2 solution<br/>in Docker"] --> Q["Static gates<br/>alignment · leakage<br/>determinism · scope"] --> CR["Clarity review<br/>independent<br/>LLM judge"] --> MU["Mutation<br/>AST mutants on<br/>added lines"] --> D["Diversity<br/>code · behaviour<br/>· text"]
    end

    subgraph SH["Ship"]
        direction LR
        PK["Harbor package<br/>task.toml · Dockerfile<br/>solution · tests"] --> H["Harbor matrix<br/>nop 0.0 · oracle 1.0"] --> E["Evidence<br/>REPORT · JSON<br/>dashboard"]
    end

    R --> G --> S --> V --> SH
    V -. "findings · surviving mutants → repair / harden" .-> G

    classDef repo fill:#1b2a6b,color:#fff,stroke:#1b2a6b
    classDef spec fill:#fff4e6,stroke:#e8590c,color:#7a2e00
    style G fill:#eef2ff,stroke:#3b5bdb
    style V fill:#e6fcf5,stroke:#0c8599
    style SH fill:#f3f0ff,stroke:#7048e8
```

The **spec** is the hand-off between the two halves. Generation needs a model,
but everything after the spec is deterministic. That means `forge validate`
reproduces every number in this README **without any model access**.

### Inside the verifier (what Harbor runs for each trial)

```mermaid
sequenceDiagram
    autonumber
    participant H as Harbor
    participant C as Task container
    participant T as tests/test.sh
    participant G as grade.py
    H->>C: build image (python:3.12, depth-1 fetch of base_commit)
    H->>C: agent works on /app (nop, oracle or any agent)
    H->>T: copy hidden tests, run verifier
    T->>C: git checkout base -- tests/ pyproject.toml (anti-tamper)
    T->>C: pytest full suite + hidden feature tests (node-id reporter)
    T->>G: report.json + fail_to_pass.json + pass_to_pass.json
    G-->>H: reward.txt = 0 if any P2P breaks, else F2P pass share
```

### How a candidate task earns its place

```mermaid
flowchart TD
    C([candidate from planner]) --> I[write instruction.md: exact API + messages]
    I --> S[reference patch] --> T[hidden tests]
    T --> P{"probe: fails on base,<br/>passes with patch,<br/>no regressions?"}
    P -- no --> F[findings → repair] --> S
    P -- yes --> Q{"static gates +<br/>clarity review?"}
    Q -- no --> F
    Q -- yes --> M{"mutation score<br/>≥ 0.8?"}
    M -- no --> HD["harden tests<br/>against survivors"] --> P
    M -- yes --> D{"distinct from<br/>accepted tasks?"}
    D -- no --> X([discarded])
    D -- yes --> OK([accepted → Harbor package])
    style OK fill:#e3f5ea,stroke:#14804a
```

## The five tasks

| Task | Kind of change | Where in click | F2P | Mutation | Clarity |
|------|----------------|----------------|----:|:-------:|:------:|
| [`duration-param-type`](tasks/duration-param-type/instruction.md) | **New type**: `click.Duration` parses `1h30m`, `500ms`, `2d` into `timedelta`, with inclusive bounds | `types.ParamType` family | 46 | 0.96 | 5/5 |
| [`option-dependency-rules`](tasks/option-dependency-rules/instruction.md) | **Validation**: `Option(requires=…, conflicts_with=…)`, aware of `ParameterSource` (env and prompt count, defaults don't) | `Command.parse_args` | 21 | 1.00 | 5/5 |
| [`group-command-abbreviations`](tasks/group-command-abbreviations/instruction.md) | **Dispatch**: `Group(allow_abbreviations=True)`; unique prefixes resolve, ambiguous ones list candidates | `Group.resolve_command` | 25 | 1.00 | 5/5 |
| [`response-file-arguments`](tasks/response-file-arguments/instruction.md) | **Input preprocessing**: `@file` expansion with nesting, `@@` escapes, `--` terminator, cycle detection | `Context` + `make_context` | 23 | 1.00 | 5/5 |
| [`help-command-sections`](tasks/help-command-sections/instruction.md) | **Help rendering**: `Command(help_section=…)`, `Group(section_order=…)` | `Group.format_commands` | 13 | 1.00 | 5/5 |

Five categories in five subsystems, and a minimum pairwise distance of 0.80.
Each folder follows the Harbor layout:

```
tasks/<id>/
├── instruction.md          requirement document given to the agent
├── task.toml               [metadata] base_commit = 40-char SHA, timeouts, resources
├── environment/Dockerfile  python:3.12-slim + click @ base_commit (no tests baked in)
├── solution/               solve.sh + solution.patch (the oracle)
└── tests/                  test.sh · fail_to_pass.json · pass_to_pass.json · hidden tests · grader
```

## Why the tasks can be trusted

| Gate | What it guarantees |
|------|--------------------|
| **Contract first** | `instruction.md` is written before the code and fixes the exact API, the ordering rules and the error messages. The tests check that contract and nothing else. |
| **Empirical F2P / P2P** | Test lists are never hand-written. Four full-suite runs in the task image classify every test, and flaky tests are removed automatically. |
| **Official Harbor matrix** | `harbor run -a nop` gives **0.0** and `-a oracle` gives **1.0** for every task, using the hackathon guide's exact commands. |
| **Mutation testing** | 10 AST operators mutate only the lines the solution adds. Two control runs show that each kill comes from the mutation, not the harness. |
| **Static gates** | Every new identifier the tests use appears in the instruction. There is no solution leakage. Tests are deterministic and offline. Imports follow click's own policy. |
| **Clarity review** | An independent reviewer model sees only the instruction and the tests, and flags anything a faithful implementation could fail. This automates the "SWE-bench Verified" annotation step. |
| **Diversity** | Three distance signals (code footprint, exercised API, instruction text) reject near-duplicates. |
| **Anti-tamper verifier** | The repository's own `tests/` and `pyproject.toml` are restored to the base commit before grading, so editing the suite earns nothing. |

## Quick start

Requirements: Python ≥ 3.11, Git, Docker (running), Harbor CLI 0.25.x.

```bash
git clone https://github.com/deepakm0003/forge-bench && cd forge-bench
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[harbor]"
forge doctor                     # checks python / git / docker / harbor
forge validate                   # full deterministic pipeline, ~10 min
```

| Stage | Command | Output |
|-------|---------|--------|
| probe | `forge probe` | empirical fail_to_pass / pass_to_pass (2 runs per side, in Docker) |
| quality | `forge quality` | static gates |
| package | `forge package` | Harbor packages → `tasks/<id>/` |
| harbor | `forge harbor` | `harbor run -a nop / -a oracle` per task |
| mutate | `forge mutate` | mutation reports → `evidence/mutation/` |
| review | `forge review` | clarity review → `evidence/review/` (needs a model) |
| diversity | `forge diversity` | pairwise variation metrics |
| report | `forge report` | `REPORT.md`, `summary.json`, **`dashboard.html`** |

Validate one task by hand with the official commands:

```bash
harbor run -p tasks/duration-param-type -a nop    -k 1 -o jobs --no-delete -y   # reward 0.0
harbor run -p tasks/duration-param-type -a oracle -k 1 -o jobs --no-delete -y   # reward 1.0
```

### Generating new tasks

Put credentials in a git-ignored `.env` in the repo root (loaded automatically):

```
FORGE_BACKEND=openai
OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
GEMINI_API_KEY=<your key>
FORGE_MODEL=gemini-3.5-flash
```

```bash
forge mine                                        # feature surface map -> evidence/surface.json
forge generate -n 5                               # plan -> author -> repair -> gates -> specs/
forge validate                                    # package + prove the new specs
```

Backends: `anthropic`, `openai` (any OpenAI-compatible endpoint: OpenAI,
Gemini, OpenRouter, vLLM, Ollama), `claude-code` (headless Claude Code editing
the worktree itself) and `replay` (cache only, so a previous run reproduces
exactly). Every model call is cached in `.work/llm-cache/`.

### Standardised judge environment

```bash
docker build -t forgebench .
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" forgebench validate
```

## Repository layout

```
forgebench/              the pipeline (python package, `forge` CLI)
├── surface.py           AST mining → feature surface map + ranked extension points
├── generate/            planner, author agent, repair/harden loops, LLM backends, edit protocol
├── probe.py             empirical F2P/P2P classification in Docker
├── quality.py           static gates
├── review.py            independent LLM clarity review
├── mutation.py          mutation testing driver (container/mutate.py runs in the sandbox)
├── diversity.py         three-signal variation metrics
├── package.py           Harbor 0.25 emitter
├── harbor_runner.py     nop / oracle matrix
├── dashboard.py         evidence/dashboard.html
└── verifier/            forge_report.py (pytest plugin) + grade.py (reward rules)
specs/                   task specs (source of truth for packaging)
tasks/                   Harbor task packages (sample outputs)
evidence/                dashboard, REPORT.md, summary.json, harbor logs, mutation + review reports
docs/TECHNICAL.md        design decisions, assumptions, models and tools used
tests/                   unit tests for ForgeBench itself
```

## Tools and models

- **Harbor 0.25.0** (task format, nop/oracle agents, `harbor lint`), **Docker**, **pytest 8.4.1**.
- **Claude Opus 5.5** (`claude-opus-5-5`), via Claude Code, was the generator model for the
  five shipped specs (planner and author stages). It also helped build this codebase.
- **Gemini 3.5 Flash** (OpenAI-compatible endpoint) for live pipeline runs and the clarity reviewer.
- Deterministic stages use only the Python standard library plus Click.

See [`docs/TECHNICAL.md`](docs/TECHNICAL.md) for design decisions and
[`evidence/REPORT.md`](evidence/REPORT.md) for the numbers.

## License

MIT, see [LICENSE](LICENSE). The target repository, click, is BSD-3-Clause.
