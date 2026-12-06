"""Unit tests for ForgeBench's deterministic components (no Docker needed)."""

import ast
import json
import sys
from pathlib import Path

import pytest

from forgebench.config import CLICK
from forgebench.diversity import analyse, jaccard_distance, tfidf_vectors, cosine
from forgebench.generate.edits import apply_edits, extract_json, extract_section, parse_edits
from forgebench.generate.planner import PlanItem, novelty_errors, select
from forgebench.package import render_task_toml, render_test_sh
from forgebench.probe import ProbeResult
from forgebench.spec import TaskSpec, all_specs, changed_lines, patch_files
from forgebench.verifier.grade import grade

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "forgebench" / "container"))
import mutate  # noqa: E402


# ------------------------------------------------------------------ grading
def test_grade_all_pass():
    r = grade({"tests": {"f1": "passed", "f2": "passed", "p1": "passed"}}, ["f1", "f2"], ["p1"])
    assert r["reward"] == 1.0


def test_grade_partial_feature_credit():
    r = grade({"tests": {"f1": "passed", "f2": "failed", "f3": "passed", "f4": "skipped", "p1": "passed"}},
              ["f1", "f2", "f3", "f4"], ["p1"])
    assert r["reward"] == 0.5


def test_grade_regression_zeroes_reward():
    r = grade({"tests": {"f1": "passed", "p1": "failed"}}, ["f1"], ["p1"])
    assert r["reward"] == 0.0
    assert r["pass_to_pass"]["failing"] == {"p1": "failed"}


def test_grade_missing_tests_count_as_failing():
    r = grade({"tests": {"p1": "passed"}}, ["f1"], ["p1", "p2"])
    assert r["reward"] == 0.0
    assert r["pass_to_pass"]["failing"] == {"p2": "missing"}


# --------------------------------------------------------------- patch utils
PATCH = """diff --git a/src/x.py b/src/x.py
index 1..2 100644
--- a/src/x.py
+++ b/src/x.py
@@ -1,3 +1,4 @@ def f():
 a = 1
+b = 2
 c = 3
-d = 4
+d = 5
"""


def test_changed_lines_and_files():
    assert patch_files(PATCH) == ["src/x.py"]
    assert changed_lines(PATCH) == {"src/x.py": {2, 4}}


# ------------------------------------------------------------------- edits
def test_edit_blocks_apply_and_reject(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text("x = 1\ny = 2\ny = 2\n")
    text = (
        "FILE: src/m.py\n<<<<<<< SEARCH\nx = 1\n=======\nx = 10\n>>>>>>> REPLACE\n"
        "FILE: src/m.py\n<<<<<<< SEARCH\ny = 2\n=======\ny = 3\n>>>>>>> REPLACE\n"
        "FILE: tests/t.py\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n"
    )
    edits = parse_edits(text)
    assert len(edits) == 3
    errors = apply_edits(tmp_path, edits, "src")
    assert (tmp_path / "src" / "m.py").read_text().startswith("x = 10\n")
    assert len(errors) == 2  # ambiguous match + outside allowed prefix
    assert "matched 2 times" in errors[0]


def test_extract_helpers():
    assert extract_json('blah ```json\n[{"a": 1}]\n``` tail') == [{"a": 1}]
    assert extract_section("<tests>\ncode\n</tests>", "tests") == "code\n"
    assert extract_section("nothing", "tests") is None


# ----------------------------------------------------------------- planner
def _item(i, cat, sub, api=("brand_new_thing",)):
    return PlanItem(id=f"feat-{i}", title=f"Feature {i}", category=cat, subsystem=sub,
                    summary=f"summary words {i} " * 3, new_api=list(api),
                    acceptance_criteria=["a", "b", "c"])


def test_novelty_rejects_existing_api():
    assert novelty_errors(_item(1, "x", "y", ["DateTime"]), "class DateTime: pass")
    assert not novelty_errors(_item(1, "x", "y"), "class DateTime: pass")


def test_select_enforces_distinct_category_subsystem():
    items = [_item(1, "new-type", "types"), _item(2, "new-type", "types"), _item(3, "dispatch", "core")]
    chosen, rejected = select(items, [], 3, "")
    assert {(c.category, c.subsystem) for c in chosen} == {("new-type", "types"), ("dispatch", "core")}
    assert any(r["id"] in ("feat-1", "feat-2") for r in rejected)


# --------------------------------------------------------------- diversity
def test_distance_primitives():
    assert jaccard_distance({1, 2}, {1, 2}) == 0.0
    assert jaccard_distance({1}, {2}) == 1.0
    a, b, c = tfidf_vectors(["parse duration units", "parse duration units", "help sections order"])
    assert cosine(a, b) == pytest.approx(1.0)
    assert cosine(a, c) < 0.2


def test_shipped_specs_are_diverse():
    specs = all_specs()
    data = analyse(specs)
    assert data["summary"]["distinct_categories"] == len(specs)
    assert data["summary"]["min_combined_distance"] > 0.5


# ------------------------------------------------------------------ mutate
def test_mutation_sites_skip_docstrings_and_respect_lines():
    src = 'def f(x):\n    """Doc."""\n    if x == 1:\n        return True\n    return False\n'
    tree = ast.parse(src)
    sites = mutate.Sites({1, 2, 3, 4}, mutate.docstring_positions(tree))
    sites.visit(tree)
    ops = [s[0] for s in sites.sites]
    assert "CMP" in ops and "COND" in ops and "RET" in ops
    assert not any(s[1] == 2 for s in sites.sites)  # docstring line untouched
    assert not any(s[1] == 5 for s in sites.sites)  # line 5 not in the changed set


def test_mutation_apply_changes_semantics():
    src = "def f(x):\n    return x >= 0\n"
    sites = mutate.Sites({2}, set())
    sites.visit(ast.parse(src))
    k = [s[0] for s in sites.sites].index("CMP")
    applied = mutate.Apply({2}, set(), k).visit(ast.parse(src))
    ns = {}
    exec(compile(ast.fix_missing_locations(applied), "m", "exec"), ns)
    assert ns["f"](0) is False  # >= became <


# --------------------------------------------------------------- packaging
def test_task_toml_has_full_base_commit_and_known_sections():
    import tomllib
    spec = all_specs()[0]
    probe = ProbeResult(spec.id, 2, True, fail_to_pass=["a"], pass_to_pass=["b"])
    data = tomllib.loads(render_task_toml(spec, CLICK, probe))
    assert len(data["metadata"]["base_commit"]) == 40
    assert data["metadata"]["base_commit"] == CLICK.base_commit
    assert set(data) <= {"schema_version", "task", "metadata", "verifier", "agent", "environment"}
    assert data["task"]["name"].startswith("forgebench/")


def test_test_sh_restores_protected_paths():
    sh = render_test_sh(all_specs()[0], CLICK)
    assert f"git checkout -q \"$BASE_COMMIT\" -- tests pyproject.toml" in sh
    assert "/logs/verifier" in sh


@pytest.mark.parametrize("spec", all_specs(), ids=lambda s: s.id)
def test_shipped_specs_are_structurally_valid(spec):
    assert spec.structural_errors() == []
    assert all(not f.startswith("tests/") for f in patch_files(spec.solution_patch))
