"""Planner: propose candidate features from the surface map, then select a
diverse, novel subset deterministically."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..config import RepoProfile
from ..diversity import cosine, tfidf_vectors
from ..spec import ID_RE, TaskSpec
from ..surface import summarize_for_prompt
from .edits import extract_json
from .llm import LLM
from .prompts import PLANNER_PROMPT, PLANNER_SYSTEM


@dataclass
class PlanItem:
    id: str
    title: str
    category: str
    subsystem: str
    summary: str
    new_api: list[str] = field(default_factory=list)
    extension_points: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)

    def render(self) -> str:
        crit = "\n".join(f"  - {c}" for c in self.acceptance_criteria)
        return (f"id: {self.id}\ntitle: {self.title}\ncategory: {self.category}\n"
                f"subsystem: {self.subsystem}\nsummary: {self.summary}\n"
                f"new_api: {', '.join(self.new_api)}\n"
                f"extension_points: {', '.join(self.extension_points)}\n"
                f"acceptance_criteria:\n{crit}")


def propose(llm: LLM, surface: dict, profile: RepoProfile, existing: list[TaskSpec], n: int) -> list[PlanItem]:
    system = PLANNER_SYSTEM.format(
        repo=profile.name, constraints="\n".join(f"- {c}" for c in profile.constraints))
    existing_txt = "\n".join(f"- {s.id} [{s.category} / {s.subsystem}]: {s.summary}" for s in existing) or "(none)"
    prompt = PLANNER_PROMPT.format(surface=summarize_for_prompt(surface), existing=existing_txt, n=n)
    raw = extract_json(llm.complete(system, prompt, tag="plan"))
    items = []
    for d in raw:
        try:
            items.append(PlanItem(**{k: d[k] for k in PlanItem.__dataclass_fields__ if k in d}))
        except TypeError:
            continue
    return items


def novelty_errors(item: PlanItem, base_source: str) -> list[str]:
    """A feature whose 'new' API already exists upstream is not novel."""
    errs = []
    if not ID_RE.match(item.id):
        errs.append(f"bad id {item.id!r}")
    for name in item.new_api:
        ident = re.sub(r"[^\w]", "", name.split("(")[0].split(".")[-1])
        if ident and re.search(rf"\b{re.escape(ident)}\b", base_source):
            errs.append(f"'{ident}' already exists in the base source")
    if len(item.acceptance_criteria) < 3:
        errs.append("fewer than 3 acceptance criteria")
    return errs


def select(items: list[PlanItem], existing: list[TaskSpec], n: int, base_source: str) -> tuple[list[PlanItem], list[dict]]:
    """Greedy max-min selection: novelty filter, then repeatedly pick the
    candidate farthest (TF-IDF) from everything already chosen, never taking
    two with the same (category, subsystem)."""
    rejected = []
    pool = []
    for it in items:
        errs = novelty_errors(it, base_source)
        if errs:
            rejected.append({"id": it.id, "reasons": errs})
        else:
            pool.append(it)
    taken_keys = {(s.category, s.subsystem) for s in existing}
    texts = [s.summary for s in existing] + [f"{p.title} {p.summary} {' '.join(p.acceptance_criteria)}" for p in pool]
    vecs = tfidf_vectors(texts) if texts else []
    ex_vecs, pool_vecs = vecs[: len(existing)], vecs[len(existing):]
    chosen: list[int] = []
    while len(chosen) < n:
        best, best_score = None, -1.0
        for i, it in enumerate(pool):
            if i in chosen or (it.category, it.subsystem) in taken_keys:
                continue
            others = ex_vecs + [pool_vecs[j] for j in chosen]
            score = min((1 - cosine(pool_vecs[i], o) for o in others), default=1.0)
            if score > best_score:
                best, best_score = i, score
        if best is None:
            break
        chosen.append(best)
        taken_keys.add((pool[best].category, pool[best].subsystem))
    for i, it in enumerate(pool):
        if i not in chosen:
            rejected.append({"id": it.id, "reasons": ["not selected (diversity)"]})
    return [pool[i] for i in chosen], rejected


def save_plan(items: list[PlanItem], rejected: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"selected": [it.__dict__ for it in items], "rejected": rejected}, indent=1))


def load_plan(path: Path) -> list[PlanItem]:
    return [PlanItem(**d) for d in json.loads(path.read_text())["selected"]]
