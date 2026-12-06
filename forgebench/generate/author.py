"""Author agent: turn a PlanItem into a validated TaskSpec.

    plan item
      -> instruction.md        (contract first: the spec drives code and tests)
      -> reference solution    (SEARCH/REPLACE edits, or agentic claude-code)
      -> hidden tests          (written against the instruction)
      -> gates: quality (static) + probe (Docker, base vs solution, x2)
      -> repair loop           (findings + pytest log fed back, <= max_rounds)
      -> mutation gate         (survivors fed back to harden the tests)
      -> diversity gate        (reject if too close to an accepted task)
      -> specs/<id>/           (with provenance: backend, model, rounds)

Every model call is cached (see llm.py), so a run can be replayed exactly.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import probe as probe_mod
from .. import quality, repo
from ..config import WORK_DIR, RepoProfile
from ..diversity import is_too_similar
from ..mutation import run_mutation
from ..spec import TaskSpec
from .edits import apply_edits, extract_fenced, extract_section, parse_edits
from .llm import LLM, LLMError
from .planner import PlanItem
from .prompts import (AUTHOR_SYSTEM, HARDEN_PROMPT, IMPLEMENT_PROMPT, INSTRUCTION_PROMPT,
                      REPAIR_PROMPT, TESTS_PROMPT)


@dataclass
class AuthorLog:
    task_id: str
    events: list[dict] = field(default_factory=list)

    def add(self, stage: str, **data) -> None:
        self.events.append({"stage": stage, **data})
        print(f"  [{self.task_id}] {stage}: " + ", ".join(f"{k}={v}" for k, v in data.items() if k != "detail"), flush=True)


def gather_context(worktree: Path, profile: RepoProfile, anchors: list[str], budget: int = 60000) -> str:
    """Source excerpts for the symbols named in the plan's extension points."""
    names = {a.split(".")[-1].split("(")[0] for a in anchors} | {a.split(".")[0] for a in anchors}
    chunks, used = [], 0
    for path in sorted((worktree / profile.source_root).rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        lines = text.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names:
                seg = "\n".join(lines[node.lineno - 1: node.end_lineno])
                if len(seg) > 12000:  # big classes: signature + method list only
                    methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef)]
                    seg = "\n".join(lines[node.lineno - 1: node.lineno + 40]) + f"\n    # ... methods: {methods}"
                block = f"# {path.relative_to(worktree).as_posix()} (lines {node.lineno}-{node.end_lineno})\n{seg}"
                if used + len(block) > budget:
                    break
                chunks.append(block)
                used += len(block)
    return "\n\n".join(chunks) or "(no matching symbols found)"


def _probe_log(task_id: str, limit: int = 6000) -> str:
    log = WORK_DIR / "probe" / task_id / "out" / "sol1.log"
    if not log.exists():
        return ""
    text = log.read_text(encoding="utf-8", errors="replace")
    i = text.find("= FAILURES =")
    return (text[i:] if i >= 0 else text)[-limit:]


def author(item: PlanItem, profile: RepoProfile, llm: LLM, image: str, accepted: list[TaskSpec],
           max_rounds: int = 3, mutation_threshold: float = 0.8) -> tuple[TaskSpec | None, AuthorLog]:
    log = AuthorLog(item.id)
    wt = repo.make_worktree(profile, item.id)
    clone = repo.ensure_clone(profile)
    system = AUTHOR_SYSTEM.format(language=profile.language, repo=profile.name,
                                  base_commit=profile.base_commit, base_tag=profile.base_tag,
                                  constraints="\n".join(f"- {c}" for c in profile.constraints))
    context = gather_context(wt, profile, item.extension_points)
    test_name = f"test_forge_{item.id.replace('-', '_')}.py"

    # 1. instruction (the contract)
    out = llm.complete(system, INSTRUCTION_PROMPT.format(plan=item.render(), context=context), tag=f"{item.id}:instruction")
    instruction = extract_section(out, "instruction") or out
    log.add("instruction", words=len(instruction.split()))

    # 2. reference implementation
    edit_errors: list[str] = []
    if llm.backend == "claude-code":
        llm.agentic_edit(wt, f"Implement this feature in the repository (do not touch tests/):\n\n{instruction}",
                         tag=f"{item.id}:implement")
    else:
        out = llm.complete(system, IMPLEMENT_PROMPT.format(instruction=instruction, context=context,
                                                           source_root=profile.source_root), tag=f"{item.id}:implement")
        edits = parse_edits(out)
        edit_errors = apply_edits(wt, edits, profile.source_root)
        if not edits:
            edit_errors.append("no SEARCH/REPLACE edit blocks could be parsed from the implementation response")
        log.add("implement", edits=len(edits), edit_errors=len(edit_errors), detail=edit_errors)
    diff = repo.diff(wt, [profile.source_root])

    # 3. hidden tests
    out = llm.complete(system, TESTS_PROMPT.format(instruction=instruction, diff=diff, test_name=test_name),
                       tag=f"{item.id}:tests")
    tests = (extract_fenced(out, "python") or [out])[0]

    def build() -> TaskSpec:
        return TaskSpec(id=item.id, title=item.title, summary=item.summary, category=item.category,
                        subsystem=item.subsystem, difficulty="medium", tags=[item.category],
                        instruction=instruction, solution_patch=repo.diff(wt, [profile.source_root]),
                        test_files={test_name: tests},
                        provenance={"generator": "forgebench.generate", "backend": llm.backend, "model": llm.model})

    # 4. validate / repair loop
    spec = build()
    for round_no in range(max_rounds + 1):
        q = quality.check(spec, profile, clone)
        pr = probe_mod.probe(spec, profile, image) if not spec.structural_errors() else None
        findings = edit_errors + q.errors + (pr.problems() if pr else ["structural errors - cannot probe"])
        log.add("validate", round=round_no, quality_errors=len(q.errors),
                probe_valid=bool(pr and pr.valid), f2p=len(pr.fail_to_pass) if pr else 0)
        if not findings:
            break
        if round_no == max_rounds:
            log.add("rejected", reason="validation failed after max repair rounds", detail=findings)
            return None, log
        try:
            out = llm.complete(system, REPAIR_PROMPT.format(
                instruction=instruction, diff=spec.solution_patch, test_name=test_name, tests=tests,
                findings="\n".join(f"- {f}" for f in findings), log=_probe_log(item.id),
                source_root=profile.source_root), tag=f"{item.id}:repair{round_no}")
        except LLMError as exc:
            edit_errors = [f"previous repair response was unusable: {exc}"]
            log.add("repair-error", detail=str(exc))
            continue
        edit_errors = []
        if (edits_txt := extract_section(out, "edits")):
            parsed = parse_edits(edits_txt)
            edit_errors = apply_edits(wt, parsed, profile.source_root)
            if not parsed:
                edit_errors.append("the <edits> section contained no parseable SEARCH/REPLACE blocks")
            log.add("repair-edits", edits=len(parsed), errors=len(edit_errors), detail=edit_errors)
        if (new_tests := extract_section(out, "tests")):
            tests = (extract_fenced(new_tests, "python") or [new_tests])[0]
        if (new_instr := extract_section(out, "instruction")):
            instruction = new_instr
        spec = build()

    # 5. mutation gate (harden tests with surviving mutants)
    m = run_mutation(spec, profile, image)
    score = (m.get("summary") or {}).get("score")
    log.add("mutation", score=score)
    if score is not None and score < mutation_threshold:
        surv = [f"{x['file']}:{x['line']} {x['operator']} {x['description']} | {x.get('source_line', '')}"
                for x in m.get("mutants", []) if x["outcome"] == "survived"]
        out = llm.complete(system, HARDEN_PROMPT.format(survivors="\n".join(surv), instruction=instruction,
                                                        tests=tests), tag=f"{item.id}:harden")
        hardened = (extract_fenced(out, "python") or [None])[0]
        if hardened:
            candidate = build()
            candidate.test_files = {test_name: hardened}
            pr = probe_mod.probe(candidate, profile, image)
            if pr.valid:
                tests, spec = hardened, candidate
                log.add("harden", accepted=True, score=run_mutation(spec, profile, image)["summary"]["score"])
            else:
                log.add("harden", accepted=False, detail=pr.problems())

    # 6. diversity gate
    too_close, why = is_too_similar(spec, accepted, repo=clone)
    if too_close:
        log.add("rejected", reason=why)
        return None, log

    spec.provenance["repair_rounds"] = str(sum(1 for e in log.events if e["stage"] == "validate") - 1)
    spec.save()
    run_dir = WORK_DIR / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f"{item.id}.json").write_text(json.dumps(log.events, indent=1, default=str))
    log.add("accepted", path=str(spec.root))
    return spec, log
