# ForgeBench validation report

Repository **pallets/click** @ `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag 8.5.1)  
Generated 2026-12-06T04:15:45+00:00 by forgebench 1.0.0 on Windows-11-10.0.26300-SP0

**5/5 tasks pass the Harbor validation matrix** (nop = 0.0, oracle = 1.0) · 128 fail-to-pass tests · mean mutation score **0.99**

## Validation matrix

| Task | Category | F2P | P2P | nop | oracle | Mutation score | Quality |
|------|----------|----:|----:|----:|-------:|---------------:|---------|
| `duration-param-type` | new-type | 46 | 2434 | 0.0 | 1.0 | 0.96 (68 mutants) | pass |
| `group-command-abbreviations` | dispatch | 25 | 2434 | 0.0 | 1.0 | 1.00 (26 mutants) | pass |
| `help-command-sections` | help-output | 13 | 2434 | 0.0 | 1.0 | 1.00 (13 mutants) | pass |
| `option-dependency-rules` | validation-rule | 21 | 2434 | 0.0 | 1.0 | 1.00 (30 mutants) | pass |
| `response-file-arguments` | input-preprocessing | 23 | 2434 | 0.0 | 1.0 | 1.00 (46 mutants) | pass |

Expected: nop reward 0.0 (feature tests fail, regression tests pass), oracle reward 1.0.

## Harbor commands executed

- `harbor run -p tasks/duration-param-type -a nop -k 1 -o jobs --no-delete -y` -> reward **0.0** (ok, 36.1s)
- `harbor run -p tasks/duration-param-type -a oracle -k 1 -o jobs --no-delete -y` -> reward **1.0** (ok, 38.4s)
- `harbor run -p tasks/group-command-abbreviations -a nop -k 1 -o jobs --no-delete -y` -> reward **0.0** (ok, 37.4s)
- `harbor run -p tasks/group-command-abbreviations -a oracle -k 1 -o jobs --no-delete -y` -> reward **1.0** (ok, 38.6s)
- `harbor run -p tasks/help-command-sections -a nop -k 1 -o jobs --no-delete -y` -> reward **0.0** (ok, 38.4s)
- `harbor run -p tasks/help-command-sections -a oracle -k 1 -o jobs --no-delete -y` -> reward **1.0** (ok, 38.6s)
- `harbor run -p tasks/option-dependency-rules -a nop -k 1 -o jobs --no-delete -y` -> reward **0.0** (ok, 38.6s)
- `harbor run -p tasks/option-dependency-rules -a oracle -k 1 -o jobs --no-delete -y` -> reward **1.0** (ok, 39.2s)
- `harbor run -p tasks/response-file-arguments -a nop -k 1 -o jobs --no-delete -y` -> reward **0.0** (ok, 32.6s)
- `harbor run -p tasks/response-file-arguments -a oracle -k 1 -o jobs --no-delete -y` -> reward **1.0** (ok, 33.1s)

## Task variation

5 distinct categories, 5 distinct subsystems. Pairwise combined distance: min **0.802**, mean **0.902** (0 = identical, 1 = disjoint). Max instruction text similarity 0.247.

| Pair | code | behaviour | text | combined | shared symbols |
|------|-----:|----------:|-----:|---------:|----------------|
| duration-param-type / group-command-abbreviations | 1.0 | 0.917 | 0.95 | 0.956 | - |
| duration-param-type / help-command-sections | 1.0 | 0.975 | 0.945 | 0.973 | - |
| duration-param-type / option-dependency-rules | 1.0 | 0.8 | 0.936 | 0.912 | - |
| duration-param-type / response-file-arguments | 1.0 | 0.94 | 0.94 | 0.96 | - |
| group-command-abbreviations / help-command-sections | 0.8 | 0.853 | 0.753 | 0.802 | Group, Group.__init__ |
| group-command-abbreviations / option-dependency-rules | 1.0 | 0.791 | 0.867 | 0.886 | - |
| group-command-abbreviations / response-file-arguments | 1.0 | 0.756 | 0.789 | 0.848 | - |
| help-command-sections / option-dependency-rules | 0.929 | 0.949 | 0.891 | 0.923 | Command |
| help-command-sections / response-file-arguments | 0.923 | 0.919 | 0.912 | 0.918 | Command |
| option-dependency-rules / response-file-arguments | 0.846 | 0.795 | 0.877 | 0.839 | Command, Context.get_parameter_source |

## Surviving mutants (reviewed)

- `duration-param-type` L640 CONST "'min' must not be gr"->''
- `duration-param-type` L711 RET return None
- `duration-param-type` L711 CONST 'Duration'->''

See `evidence/generation_log.md` for every gate failure and fix during generation.
