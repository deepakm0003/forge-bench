# Generation & repair log

Every issue found by the automated gates while producing the sample tasks, and
how it was resolved. "auto" = caught by a pipeline gate; the fix was fed back to
the author stage.

| # | Task | Gate | Finding | Resolution |
|---|------|------|---------|------------|
| 1 | option-dependency-rules | probe (solution run) | `test_requires_an_argument_uses_its_error_hint` failed with the reference solution: an *optional* argument's `get_error_hint()` is `'[SRC]'`, not `'SRC'`. Test and instruction both had the wrong expectation. | Test expectation and instruction example corrected to `'[SRC]'`; re-probe passed. |
| 2 | group-command-abbreviations | probe (solution run) | Two tests asserted the *exact* last line `Error: No such command 'lis'.`, but Click's existing `NoSuchCommand` appends a difflib suggestion (`Did you mean 'list'?`) - an upstream behaviour the test author did not account for. | Assertions relaxed to a prefix match; instruction now states the existing error (including suggestion) is raised unchanged. Re-probe passed. |
| 3 | response-file-arguments | probe (solution run) | 19 feature tests errored with `DeprecationWarning: 'isolated_filesystem' is deprecated` - Click 8.5 deprecated `CliRunner.isolated_filesystem()` and the repo runs pytest with `filterwarnings = error`. A repository-specific constraint invisible from the API surface. | Tests rewritten to use `tmp_path` + `monkeypatch.chdir`; constraint added to the generator's repo profile ("never use deprecated APIs; warnings are errors"). Re-probe passed. |
| 4 | response-file-arguments | probe (base run) - non-discriminating test gate | `test_disabled_by_default` passed on the untouched base commit (it only asserted unchanged behaviour), so it could not distinguish a solved task from an unsolved one and would have made the nop reward > 0. | Test now also asserts the new `ctx.response_file_prefix` attribute is `None` by default, making it fail-to-pass. Re-probe passed. |
| 5 | duration-param-type | mutation testing | Mutant `value >= 0` -> `value >= 1` (numeric input) survived: no test converted `0` or a fractional number of seconds, although the instruction specifies both. | Added `convert(0)` and `convert(0.5)` assertions (spec-backed). Remaining survivors are on unspecified behaviour only (`__repr__`, wording of the `min > max` ValueError). |
| 6 | response-file-arguments | mutation testing | Mutant dropping `result.append(token)` for the `--` terminator survived: tests only used non-option tokens after `--`, so losing `--` was unobservable. | Added `test_double_dash_itself_reaches_the_parser` (`@a.txt` containing `--` then `-v` must yield positional `-v`). |

## Live generation run (Gemini `gemini-3.5-flash`, OpenAI-compatible backend)

| # | Stage | Finding | Resolution |
|---|-------|---------|------------|
| 7 | author / implement | First live run rejected `help-formatter-table` after 4 rounds with 0 fail-to-pass tests. Diagnosis: Gemini's hidden reasoning consumed the output budget, the response was **truncated** mid-REPLACE block, the parser found 0 edits and this was silently counted as "0 errors". | `finish_reason == "length"` now raises; `max_tokens` 32k; Gemini `reasoning_effort=low`; "no edit blocks parsed" is an explicit finding fed to the repair loop. |
| 8 | author / repair | In repair rounds the model answered with an XML-style `<file>/<search>/<replace>` edit format the parser did not accept. | Parser accepts both formats; repair prompt restates the exact block format. One failing candidate no longer aborts a batch. |
