"""`forge` - ForgeBench command line interface (built with Click, naturally).

Typical use::

    forge doctor                    # check Docker / harbor / git
    forge validate                  # deterministic: probe -> quality -> package
                                    #   -> harbor nop/oracle -> mutation -> diversity -> report
    forge generate -n 5 --backend anthropic   # generative: mine -> plan -> author (+repair)
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import click

from . import __version__
from .config import EVIDENCE_DIR, TASKS_DIR, WORK_DIR, get_profile
from .spec import TaskSpec, all_specs


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Load KEY=VALUE lines from a local, git-ignored .env (never overrides)."""
    import os
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _specs(ids: tuple[str, ...]) -> list[TaskSpec]:
    specs = all_specs()
    if ids:
        specs = [s for s in specs if s.id in ids]
        missing = set(ids) - {s.id for s in specs}
        if missing:
            raise click.ClickException(f"unknown task ids: {sorted(missing)}")
    return specs


def _image(profile) -> str:
    from . import sandbox
    click.echo(f"building base image {profile.image_tag} ...")
    return sandbox.build_base_image(profile)


def _write(name: str, data) -> Path:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE_DIR / name
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return path


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="forgebench")
@click.option("--repo", "repo_key", default="click", show_default=True, help="Repository profile.")
@click.pass_context
def main(ctx, repo_key):
    """ForgeBench - a self-validating coding task factory for Harbor."""
    _load_dotenv()
    ctx.obj = get_profile(repo_key)


# ---------------------------------------------------------------- doctor
@main.command()
@click.pass_obj
def doctor(profile):
    """Check the local environment."""
    from . import sandbox
    from .harbor_runner import harbor_bin

    ok = True

    def line(name, good, detail=""):
        nonlocal ok
        ok &= good
        click.echo(f"  [{'ok' if good else 'FAIL'}] {name} {detail}")

    line("python", sys.version_info >= (3, 11), sys.version.split()[0])
    line("git", shutil.which("git") is not None)
    line("docker daemon", sandbox.docker_available())
    try:
        hb = harbor_bin()
        ver = subprocess.run([hb, "--version"], capture_output=True, text=True).stdout.strip()
        line("harbor", ver.startswith("0.25"), ver)
    except SystemExit as exc:
        line("harbor", False, str(exc))
    click.echo(f"  repo profile: {profile.name} @ {profile.base_commit} ({profile.base_tag})")
    if not ok:
        raise SystemExit(1)


# ------------------------------------------------------------ generative
@main.command()
@click.pass_obj
def mine(profile):
    """Mine the repository into a feature surface map (evidence/surface.json)."""
    from . import repo, surface
    path = repo.ensure_clone(profile)
    data = surface.mine(path, profile)
    surface.save(data, EVIDENCE_DIR / "surface.json")
    click.echo(f"{data['n_symbols']} public symbols, {len(data['extension_points'])} extension points, "
               f"{data['source_loc']} LOC -> evidence/surface.json")
    for p in data["extension_points"][:10]:
        click.echo(f"  [{p['kind']}] {p['anchor']}: {p['evidence']}")


@main.command()
@click.option("-n", "count", default=5, show_default=True, help="Number of tasks to generate.")
@click.option("--candidates", default=12, show_default=True, help="Feature proposals to request.")
@click.option("--backend", type=click.Choice(["anthropic", "openai", "claude-code", "replay"]), default=None,
              help="Model backend (default: $FORGE_BACKEND or anthropic).")
@click.option("--model", default=None, help="Model name (default per backend).")
@click.option("--max-rounds", default=3, show_default=True, help="Repair rounds per task.")
@click.pass_obj
def generate(profile, count, candidates, backend, model, max_rounds):
    """Generate new task specs: mine -> plan -> author with repair loop."""
    from . import repo, surface
    from .generate.author import author
    from .generate.llm import make_llm
    from .generate.planner import propose, save_plan, select
    from .quality import _base_source_text

    llm = make_llm(backend, model)
    click.echo(f"backend={llm.backend} model={llm.model}")
    clone = repo.ensure_clone(profile)
    surf = surface.mine(clone, profile)
    existing = all_specs()
    items = propose(llm, surf, profile, existing, candidates)
    chosen, rejected = select(items, existing, count, _base_source_text(clone, profile))
    save_plan(chosen, rejected, WORK_DIR / "plan.json")
    click.echo(f"planner: {len(items)} proposals -> {len(chosen)} selected, {len(rejected)} rejected")
    image = _image(profile)
    accepted = list(existing)
    made = 0
    for item in chosen:
        click.echo(f"authoring {item.id} ...")
        try:
            spec, _log = author(item, profile, llm, image, accepted, max_rounds=max_rounds)
        except Exception as exc:  # one bad candidate must not abort the batch
            click.echo(f"  [{item.id}] rejected: {type(exc).__name__}: {exc}")
            spec = None
        if spec:
            accepted.append(spec)
            made += 1
    click.echo(f"generated {made}/{len(chosen)} specs (model calls {llm.calls}, cache hits {llm.cache_hits})")


# --------------------------------------------------------- deterministic
@main.command()
@click.argument("ids", nargs=-1)
@click.option("--runs", default=2, show_default=True, help="Repetitions per side (flake filter).")
@click.option("-j", "--jobs", default=3, show_default=True)
@click.pass_obj
def probe(profile, ids, runs, jobs):
    """Derive fail_to_pass / pass_to_pass empirically in Docker."""
    from .probe import probe as run_probe
    image = _image(profile)
    specs = _specs(ids)
    results = {}
    with ThreadPoolExecutor(jobs) as ex:
        for s, r in zip(specs, ex.map(lambda s: run_probe(s, profile, image, runs), specs)):
            results[s.id] = r.to_json()
            status = "valid" if r.valid else "INVALID"
            click.echo(f"  {s.id:32} {status:8} f2p={len(r.fail_to_pass):3} p2p={len(r.pass_to_pass)} "
                       f"({r.seconds}s) {'; '.join(r.problems())}")
    previous = {}
    if (EVIDENCE_DIR / "probe_results.json").exists():
        previous = json.loads((EVIDENCE_DIR / "probe_results.json").read_text())
    previous.update({k: {kk: vv for kk, vv in v.items() if kk != "log_tail"} for k, v in results.items()})
    _write("probe_results.json", previous)
    if not all(r["valid"] for r in results.values()):
        raise SystemExit(1)


@main.command("quality")
@click.argument("ids", nargs=-1)
@click.pass_obj
def quality_cmd(profile, ids):
    """Static quality gates (alignment, leakage, determinism, scope)."""
    from . import quality, repo
    clone = repo.ensure_clone(profile)
    out = {}
    for s in _specs(ids):
        q = quality.check(s, profile, clone)
        out[s.id] = {"ok": q.ok, "errors": q.errors, "warnings": q.warnings, "stats": q.stats}
        click.echo(f"  {s.id:32} {'pass' if q.ok else 'FAIL'}  {q.stats.get('test_functions')} tests, "
                   f"+{q.stats.get('patch_added')}/-{q.stats.get('patch_removed')} lines")
        for e in q.errors:
            click.echo(f"      error: {e}")
        for w in q.warnings:
            click.echo(f"      warn:  {w}")
    _write("quality.json", out)
    if not all(v["ok"] for v in out.values()):
        raise SystemExit(1)


@main.command()
@click.argument("ids", nargs=-1)
@click.pass_obj
def package(profile, ids):
    """Emit Harbor task packages into tasks/ (requires a valid probe)."""
    from .package import build_package
    from .probe import load_probe
    for s in _specs(ids):
        p = load_probe(s.id)
        if p is None:
            raise click.ClickException(f"{s.id}: no probe result - run `forge probe` first")
        path = build_package(s, profile, p)
        click.echo(f"  {s.id:32} -> {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}")


@main.command()
@click.argument("ids", nargs=-1)
@click.option("--agents", default="nop,oracle", show_default=True)
@click.option("-j", "--jobs", default=4, show_default=True)
@click.option("-o", "--out", "out_dir", default="jobs", show_default=True, type=click.Path())
@click.pass_obj
def harbor(profile, ids, agents, jobs, out_dir):
    """Run the Harbor validation matrix (nop expects 0.0, oracle 1.0)."""
    from .harbor_runner import run_agent
    specs = _specs(ids)
    combos = [(s.id, a) for s in specs for a in agents.split(",")]
    results = []
    with ThreadPoolExecutor(jobs) as ex:
        futs = [ex.submit(run_agent, TASKS_DIR / tid, a, Path(out_dir)) for tid, a in combos]
        for f in futs:
            r = f.result()
            results.append(r.to_json())
            click.echo(f"  {r.task_id:32} {r.agent:7} reward={r.reward} expected={r.expected} "
                       f"{'ok' if r.passed else 'MISMATCH'} ({r.seconds}s){' ' + r.exception if r.exception else ''}")
    previous = []
    if (EVIDENCE_DIR / "harbor_results.json").exists():
        previous = [r for r in json.loads((EVIDENCE_DIR / "harbor_results.json").read_text())
                    if (r["task_id"], r["agent"]) not in set(combos)]
    _write("harbor_results.json", sorted(previous + results, key=lambda r: (r["task_id"], r["agent"])))
    _collect_harbor_logs(results)
    if not all(r["passed"] for r in results):
        raise SystemExit(1)


def _collect_harbor_logs(results: list[dict]) -> None:
    dest = EVIDENCE_DIR / "harbor"
    dest.mkdir(parents=True, exist_ok=True)
    for r in results:
        job = Path(r["job_dir"])
        for trial in job.glob("*/"):
            for name in ("verifier/test-stdout.txt", "verifier/grading.json", "result.json"):
                src = trial / name
                if src.exists():
                    shutil.copy(src, dest / f"{r['task_id']}__{r['agent']}__{src.name}")


@main.command()
@click.argument("ids", nargs=-1)
@click.option("--max-mutants", default=80, show_default=True)
@click.option("-j", "--jobs", default=3, show_default=True)
@click.pass_obj
def mutate(profile, ids, max_mutants, jobs):
    """Mutation-test the hidden tests against the reference solution."""
    from .mutation import run_mutation
    image = _image(profile)
    specs = _specs(ids)
    with ThreadPoolExecutor(jobs) as ex:
        for s, r in zip(specs, ex.map(lambda s: run_mutation(s, profile, image, max_mutants), specs)):
            sm = r.get("summary", {})
            click.echo(f"  {s.id:32} score={sm.get('score')} killed={sm.get('killed')}/{sm.get('mutants')} "
                       f"controls={r.get('control')}")


@main.command()
@click.argument("ids", nargs=-1)
@click.option("--backend", default=None, help="Model backend for the reviewer.")
@click.option("--model", default=None, help="Reviewer model.")
@click.pass_obj
def review(profile, ids, backend, model):
    """LLM review: is every hidden test derivable from the instruction?"""
    from .generate.llm import make_llm
    from .review import review as run_review
    llm = make_llm(backend, model)
    failed = False
    for s in _specs(ids):
        r = run_review(s, llm)
        failed |= not r["passed"]
        click.echo(f"  {s.id:32} clarity={r['clarity']}/5 underspecified={len(r['underspecified'])}"
                   f"/{r['tests_total']} {'pass' if r['passed'] else 'FLAG'}")
        for u in r["underspecified"]:
            click.echo(f"      - {u.get('name')}: {u.get('reason')}")
    if failed:
        raise SystemExit(1)


@main.command()
@click.pass_obj
def diversity(profile):
    """Pairwise task variation metrics (evidence/diversity.json)."""
    from . import repo
    from .diversity import analyse
    data = analyse(all_specs(), repo.ensure_clone(profile))
    _write("diversity.json", data)
    s = data["summary"]
    click.echo(f"  {s['n_tasks']} tasks, {s['distinct_categories']} categories, {s['distinct_subsystems']} subsystems, "
               f"min combined distance {s['min_combined_distance']}, mean {s['mean_combined_distance']}")


@main.command()
@click.pass_obj
def report(profile):
    """Aggregate evidence into evidence/REPORT.md."""
    from .report import build_report
    from .dashboard import write as write_dashboard
    s = build_report(all_specs(), profile)
    write_dashboard()
    t = s["totals"]
    click.echo(f"  {t['harbor_pass']}/{t['tasks']} harbor-valid, mean mutation score {t['mean_mutation_score']}"
               f" -> evidence/REPORT.md, evidence/dashboard.html")


@main.command()
@click.argument("ids", nargs=-1)
@click.option("--skip-harbor", is_flag=True, help="Skip the (slowest) Harbor stage.")
@click.option("--skip-mutation", is_flag=True)
@click.pass_context
def validate(ctx, ids, skip_harbor, skip_mutation):
    """Run the full deterministic pipeline end-to-end."""
    start = time.monotonic()
    steps = [("probe", probe, {"ids": ids}), ("quality", quality_cmd, {"ids": ids}),
             ("package", package, {"ids": ids})]
    if not skip_harbor:
        steps.append(("harbor", harbor, {"ids": ids}))
    if not skip_mutation:
        steps.append(("mutate", mutate, {"ids": ids}))
    steps += [("diversity", diversity, {}), ("report", report, {})]
    failed = []
    for name, cmd, kwargs in steps:
        click.secho(f"== {name}", bold=True)
        try:
            ctx.invoke(cmd, **kwargs)
        except SystemExit as exc:
            if exc.code:
                failed.append(name)
    click.secho(f"done in {time.monotonic() - start:.0f}s" + (f"; failed stages: {failed}" if failed else "; all stages passed"),
                fg="red" if failed else "green", bold=True)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
