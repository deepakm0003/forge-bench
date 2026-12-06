# Submission deck content (paste into the Hack2skill template)

One section per slide. Keep the template's title and team slides; the numbers
come from `evidence/REPORT.md`.

---

## Slide 1: Title
**ForgeBench: a self-validating coding task factory**
Track 1 · Coding Task Factory · pallets/click
Team: Deepak Meena (IIIT Delhi) · github.com/deepakm0003/forge-bench

## Slide 2: Problem
- AI coding benchmarks need fresh, realistic tasks, and writing them by hand
  is slow and doesn't scale.
- Auto-generated tasks often fail without anyone noticing:
  - tests that already pass on the old code;
  - tests that miss broken implementations;
  - instructions that hide requirements;
  - five rewordings of the same feature.
- **Goal:** a pipeline that turns any commit of a real repository into tasks
  that are *proven* valid, fair and distinct.

## Slide 3: Solution overview
- **ForgeBench**: mine, plan, author, then prove, and only then publish.
- The generative stage (LLM) produces a **spec**: instruction, reference
  patch and hidden tests.
- A deterministic stage proves each spec:
  1. an empirical probe in Docker;
  2. static quality gates;
  3. Harbor nop/oracle runs;
  4. mutation testing;
  5. diversity metrics.
- One command to reproduce: `forge validate`.

## Slide 4: Architecture (diagram)
`repo@commit -> mine (AST surface map) -> plan (LLM + max-min diversity) -> author (instruction -> solution -> tests) <-> repair loop -> specs/ -> probe -> quality -> package (Harbor 0.25) -> harbor nop/oracle -> mutation -> diversity -> REPORT.md`

## Slide 5: Five tasks, five subsystems
| Task | Kind | Hard parts |
|---|---|---|
| `click.Duration` type | new value type | unit grammar, `m` vs `ms`, inclusive bounds |
| `requires` / `conflicts_with` | validation rule | ParameterSource semantics, precedence, eager `--help` |
| Subcommand abbreviations | dispatch | exact-match precedence, hidden commands, chain mode, lazy groups |
| `@file` response files | argv preprocessing | recursion, cycle detection, `@@` escape, `--` |
| Help sections | output rendering | ordering policy, empty sections, nested groups |

## Slide 6: Validation results
- **5/5 tasks: nop = 0.0, oracle = 1.0**, using the official Harbor commands.
- **128 fail-to-pass** hidden tests and **2434 pass-to-pass** regression
  tests per task.
- Both test lists are derived empirically from 2 runs on each side, which
  filters out flaky tests.
- Mutation score **0.99 mean**: 4 tasks at 1.00 and 1 at 0.96. The
  survivors are only on unspecified behaviour.
- `harbor lint`: the only finding is the intentional shared verifier, which
  the anti-tamper restore mitigates.

## Slide 7: Proof of meaningful variation
- 5 distinct categories and 5 distinct subsystems.
- Three distance signals per pair: code symbols touched, API exercised by
  the tests, and instruction text (TF-IDF).
- Minimum pairwise combined distance 0.80, mean 0.90; max instruction text similarity 0.25. Insert the matrix from
  REPORT.md.

## Slide 8: The gates caught real bugs
(from `evidence/generation_log.md`)
1. The error hint for an optional argument is `'[SRC]'`, not `'SRC'`.
   The probe found it.
2. click appends "Did you mean…?" to `NoSuchCommand`. The probe found it.
3. A deprecated API plus `filterwarnings=error` made 19 tests error. The
   probe found it.
4. A test already passed on the base commit. The non-discriminating-test gate
   found it.
5–6. Mutants survived (numeric `0`; the `--` token dropped). The tests were
   hardened to kill them.

## Slide 9: Engineering details
- **Contract-first authoring.** The instruction fixes the exact error
  messages, so the tests are fair.
- **Node-id-exact pytest reporter**, giving SWE-bench-style ids without
  JUnit's name mangling.
- **Anti-tamper verifier**: `git checkout <base> -- tests pyproject.toml`
  before grading.
- **Environment hygiene**: depth-1 fetch of the base commit (no future
  history), no test files in the image, offline verification.
- **LLM clarity review**: an independent reviewer sees only the instruction
  and tests, and flags any test a faithful implementation could fail
  (automated "SWE-bench Verified").
- **HTML dashboard** (`evidence/dashboard.html`), generated from the evidence.
- **Third-party agent smoke run**: gemini-cli ran through Harbor against our
  package, and the verifier graded it correctly.
- **Backend-agnostic LLM layer**: Anthropic, OpenAI-compatible, Claude Code
  and replay, with a content-addressed cache.

## Slide 10: Practical impact
- Point it at a new commit and get fresh, contamination-resistant tasks.
- The probe, packaging and Harbor stages already work for any language. Only
  the miner is Python-specific, so zod and jsoncpp are a profile away.
- Every task ships its own evidence (grading.json, mutation report), so
  benchmark maintainers can trust it.

## Slide 11: Tools and models
- Harbor 0.25.0, Docker, pytest 8.4.1, Python 3.12/3.13.
- Claude Opus 5.5 through Claude Code as the generator model (planner and
  author) for the five shipped specs.
- Gemini 3.5 Flash (OpenAI-compatible endpoint) for live pipeline runs, the
  clarity reviewer and the gemini-cli agent run. It is declared in docs/TECHNICAL.md.

## Slide 12: Links
- Repository: https://github.com/deepakm0003/forge-bench
- Report: `evidence/REPORT.md` · Technical document: `docs/TECHNICAL.md`
- Demo video: <add link>
