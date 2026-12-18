"""Experiment E1 (CALIPER_04): grammar + schema-enforced decoding vs free-form CadQuery, same model, same task text."""
# usage, on the GX10 with llama-server up (bash scripts/start_qwen.sh):
#   python eval/e1.py --tasks 01,03,04,06 --seeds 0,1,2
#   python eval/e1.py --recheck-freeform     (re-check saved free-form geometry with the current checks, no LLM)
# rows go to eval/results/runs.jsonl next to run_eval.py's; rerunning skips attempts already there

import argparse
import asyncio
import json
import os
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# keep the top level light: spawned check workers re-run it before their thread caps are set
TASKS_DIR = ROOT / "eval" / "fit_tasks"
RUNS = ROOT / "eval" / "results" / "runs.jsonl"
CONDITIONS = ("grammar", "freeform")
FREEFORM_CHECKS = "all that don't need params, on the one design (no sweep)"
SWEEP_K = 64
MAX_TOKENS = 3000
TEMPERATURE = 0.7

# first failing check (search/fitness.py names) -> CALIPER_04 §5 tag
TAGS = {
    "valid_solid": "compile",
    "bed_fit": "bed",
    "collision": "collision",
    "clearance": "clearance",
    "supported": "unsupported",
    "orientation": "orientation",
    "retained": "unretained",
    "ports_open": "port_blocked",
    "stable": "unstable",
    "printable": "overhang",
    "timeout": "timeout",
    "error": "error",
}


def task_ids(spec: str) -> list[str]:
    """'all', or a comma list of task names or numbers ('03,04')."""
    names = sorted(p.stem for p in TASKS_DIR.glob("*.json"))
    if spec == "all":
        return names
    picked = []
    for item in spec.split(","):
        hits = [n for n in names if n == item or n.split("_", 1)[0] == item.zfill(2)]
        if not hits:
            raise SystemExit(f"no fit task matches {item!r} (have: {', '.join(names)})")
        picked += hits
    return picked


def key(row: dict) -> tuple:
    # the same key as run_eval.row_key
    return row["experiment"], row["condition"], row["task"], row["seed"]


def read_done(path: Path) -> set[tuple]:
    done = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                done.add(key(json.loads(line)))
            except (ValueError, KeyError, TypeError):
                # a line cut short by a crash: that attempt runs again
                continue
    return done


def _eta(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s"


async def run_jobs(
    jobs: list[dict], attempt: Callable[[dict], Awaitable[dict]], runs_path: Path, concurrency: int
) -> int:
    """Run every job not already in runs_path, appending each row as soon as it's done; returns rows written."""
    done = read_done(runs_path)
    todo = [j for j in jobs if key(j) not in done]
    print(f"{len(jobs)} attempts, {len(jobs) - len(todo)} already in {runs_path.name}, {len(todo)} to run")
    runs_path.parent.mkdir(parents=True, exist_ok=True)
    # a line cut short by a crash has no newline; end it so the next row starts on its own line
    if runs_path.exists() and runs_path.stat().st_size and not runs_path.read_bytes().endswith(b"\n"):
        with runs_path.open("a", encoding="utf-8") as f:
            f.write("\n")
    gate = asyncio.Semaphore(concurrency)
    t0 = time.perf_counter()
    written = 0

    async def one(job: dict) -> None:
        nonlocal written
        async with gate:
            row = await attempt(job)
        with runs_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        written += 1
        eta = (time.perf_counter() - t0) / written * (len(todo) - written)
        print(
            f"[{written}/{len(todo)}] {job['task']} s{job['seed']} {job['condition']}: "
            f"valid {row.get('valid_solid')}, pass {row.get('passes_all_checks')}, "
            f"{row.get('tokens_out')} tok, {row.get('seconds') or 0:.0f} s"
            f"{', ' + row['fail_tag'] if row.get('fail_tag') else ''} | ETA {_eta(eta)}",
            flush=True,
        )

    # one failure (e.g. llama-server down) cancels the rest; rows already written stay
    async with asyncio.TaskGroup() as tg:
        for job in todo:
            tg.create_task(one(job))
    return written


class E1:
    """One design attempt per job: the LLM writes a design, then our own code builds and checks it."""

    def __init__(self, pool) -> None:
        self.pool = pool
        # one geometry job at a time, so check timings aren't squeezed by each other
        self.geo = asyncio.Lock()
        self.cache: dict[str, tuple] = {}
        self.out = ROOT / os.getenv("ARTIFACT_DIR", "artifacts") / "e1"

    def task(self, task_id: str) -> tuple:
        from twins.models import ConstraintSheet, load_twin

        if task_id not in self.cache:
            data = json.loads((TASKS_DIR / f"{task_id}.json").read_text(encoding="utf-8"))
            self.cache[task_id] = data["request"], load_twin(data["device_id"]), ConstraintSheet.model_validate(data["sheet"])
        return self.cache[task_id]

    async def __call__(self, job: dict) -> dict:
        row = {
            **job,
            "run_id": f"{job['experiment']}-{job['condition']}-{job['task']}-s{job['seed']}",
            "model": os.getenv("MODEL_NAME", "qwen3.6"),
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "valid_solid": False,
            "passes_all_checks": False,
            "basic_ok": False,
            "tokens_in": 0,
            "tokens_out": 0,
            "retries": 0,
            "llm_seconds": 0.0,
            "geometry_seconds": 0.0,
            "fail_tag": None,
            "error": None,
        }
        run = self.grammar if job["condition"] == "grammar" else self.freeform
        await run(job, row, *self.task(job["task"]))
        row["seconds"] = round(row["llm_seconds"] + row["geometry_seconds"], 2)
        row["usage"] = {
            "calls": row["retries"] + 1 if row["llm_seconds"] else 0,
            "retries": row["retries"],
            "prompt_tokens": row["tokens_in"],
            "completion_tokens": row["tokens_out"],
            "seconds": row["llm_seconds"],
        }
        return _shared(row)

    async def grammar(self, job: dict, row: dict, request: str, twin, sheet) -> None:
        from agents.freeform import task_brief
        from grammar.fixup import tidy_template
        from grammar.schema import DesignTemplate
        from eval.sandbox import basic_ok
        from llm.client import LLMError, LLMServerError, chat_json
        from search.fitness import first_failure
        from search.sweep import sweep

        row["checks"] = f"all, defaults + {SWEEP_K} sweep samples"
        messages = [{"role": "system", "content": grammar_system()}, {"role": "user", "content": task_brief(request, twin, sheet)}]
        try:
            template, info = await chat_json(
                messages, DesignTemplate, temperature=TEMPERATURE, max_tokens=MAX_TOKENS, fixup=tidy_template, seed=job["seed"]
            )
        except LLMServerError:
            raise
        except LLMError as e:
            _usage(row, e.info)
            row["fail_tag"], row["error"] = "schema_retry", str(e)[:400]
            return
        _usage(row, info)
        row["fixed"] = info["fixed"]
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / f"{job['task']}_s{job['seed']}_grammar.json").write_text(template.model_dump_json(indent=1), encoding="utf-8")

        async with self.geo:
            t0 = time.perf_counter()
            result = await asyncio.to_thread(sweep, template, twin, sheet, self.pool, k=SWEEP_K, seed=job["seed"], timeout_s=10)
            row["geometry_seconds"] = round(time.perf_counter() - t0, 2)
        # the sweep hands back a new pool if a worker crashed
        self.pool = result.pool
        defaults = result.samples[0].report
        row["valid_solid"] = defaults.valid_solid
        # valid solid, bed fit and no collision on the design as written
        row["basic_ok"] = basic_ok(defaults)
        row["passes_defaults"] = defaults.passed
        row["passes_all_checks"] = result.n_passed > 0
        row["n_passed"] = result.n_passed
        if not row["passes_all_checks"]:
            best = first_failure(result.best_report)
            row["fail_tag"], row["error"] = TAGS.get(best.check, best.check), best.reason[:400]

    async def freeform(self, job: dict, row: dict, request: str, twin, sheet) -> None:
        from agents.freeform import write_code
        from checks.pool import check_many
        from eval.sandbox import check_freeform, device_pose, run_freeform

        row["checks"] = FREEFORM_CHECKS
        code, info, problem = await write_code(request, twin, sheet, TEMPERATURE, MAX_TOKENS, seed=job["seed"])
        _usage(row, info)
        if code is None:
            row["fail_tag"], row["error"] = "schema_retry", problem
            return

        async with self.geo:
            t0 = time.perf_counter()
            run_dir = self.out / f"{job['task']}_s{job['seed']}_freeform"
            stl, error = await asyncio.to_thread(run_freeform, code, 20, run_dir)
            if stl is not None:
                job_args = (str(stl.with_suffix(".brep")), device_pose(stl), twin, sheet)
                report = (await asyncio.to_thread(check_many, self.pool, [job_args], 30, check_freeform))[0]
            row["geometry_seconds"] = round(time.perf_counter() - t0, 2)
        if stl is None:
            row["fail_tag"] = "timeout" if error.startswith("timeout") else "compile"
            row["error"] = error
            return
        _apply_freeform(row, report)


def _apply_freeform(row: dict, report) -> None:
    """Fill a free-form row from check_freeform's report."""
    from eval.sandbox import NO_POSE, basic_ok
    from search.fitness import first_failure

    row["valid_solid"] = report.valid_solid
    row["basic_ok"] = basic_ok(report)
    row["passes_all_checks"] = report.passed
    row["fail_tag"] = row["error"] = None
    if report.passed:
        return
    if NO_POSE in report.reasons:
        # first_failure can't name this one: the checks that ran all passed
        row["fail_tag"], row["error"] = "no_pose", "; ".join(report.reasons)[:400]
        return
    ff = first_failure(report)
    row["fail_tag"], row["error"] = TAGS.get(ff.check, ff.check), ff.reason[:400]


def _shared(row: dict) -> dict:
    # the fields run_eval.py rows have too, so one reader handles both
    row["solved"] = row["passes_all_checks"]
    row["time_to_first_pass_s"] = row["seconds"] if row["solved"] else None
    row["best_failing_check"] = row["fail_tag"]
    row["best_failing_reason"] = row["error"]
    return row


def recheck_freeform(runs_path: Path, workers: int) -> int:
    """Re-run check_freeform on the saved geometry of E1 free-form rows and rewrite them in place; no LLM calls."""
    from checks.pool import check_many, make_pool
    from eval.sandbox import check_freeform, device_pose

    original = runs_path.read_bytes()
    lines = original.decode("utf-8").splitlines(keepends=True)
    jobs, where = [], []
    e1 = E1(None)
    for i, line in enumerate(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or (row.get("experiment"), row.get("condition")) != ("E1", "freeform"):
            continue
        brep = e1.out / f"{row['task']}_s{row['seed']}_freeform" / "result.brep"
        # rows with no geometry (no code, a crash, a timeout) fail before these checks, so they stay as they are
        if not brep.is_file():
            continue
        _, twin, sheet = e1.task(row["task"])
        jobs.append((str(brep), device_pose(brep.with_suffix(".stl")), twin, sheet))
        where.append((i, row))
    if not jobs:
        print("no saved free-form geometry to re-check")
        return 0

    pool = make_pool(min(workers, len(jobs)))
    try:
        reports = check_many(pool, jobs, 60, check_freeform)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    stamp = datetime.now().isoformat(timespec="seconds")
    for (i, row), report in zip(where, reports):
        before = (row["valid_solid"], row["basic_ok"], row["passes_all_checks"], row["fail_tag"])
        _apply_freeform(row, report)
        row["checks"], row["rechecked_at"] = FREEFORM_CHECKS, stamp
        lines[i] = json.dumps(_shared(row)) + "\n"
        after = (row["valid_solid"], row["basic_ok"], row["passes_all_checks"], row["fail_tag"])
        print(f"{row['task']} s{row['seed']}: (valid, basic, pass, tag) {before} -> {after}")

    # keep anything another process appended while the checks ran
    current = runs_path.read_bytes()
    if not current.startswith(original):
        print(f"{runs_path} changed under us (not just appended to); nothing written, run it again")
        return 1
    tmp = runs_path.with_suffix(".jsonl.tmp")
    tmp.write_bytes("".join(lines).encode("utf-8") + current[len(original):])
    os.replace(tmp, runs_path)
    print(f"rewrote {len(where)} free-form rows in {runs_path}")
    return 0


def _usage(row: dict, info: dict) -> None:
    row["tokens_in"], row["tokens_out"] = info["tokens_in"], info["tokens_out"]
    row["retries"], row["llm_seconds"] = info["retries"], round(info["seconds"], 2)


def grammar_system() -> str:
    """The grammar-mode system prompt: the same conventions as free-form, then the grammar instead of CadQuery."""
    from agents.freeform import CONVENTIONS

    example = json.dumps(json.loads((ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json").read_text(encoding="utf-8")))
    return f"""You design 3D-printable parts that hold a real device. You answer with ONE DesignTemplate as JSON: a
parametric design in a CAD grammar that code builds with CadQuery.

{CONVENTIONS}

A DesignTemplate has:
- strategy: one short line;
- params: 1 to 8 of {{name, min, max, default, unit "mm" or "deg"}} with min <= default <= max;
- device_pose {{at, rotate_deg}}: where the device sits;
- ops: 1 to 25 ops built in order, each with its own unique id;
- output: the id of the op that is the finished part (exactly one solid).
A value is a number or an expression string using + - * / ( ), min(), max(), $param, @dev.x / @dev.y / @dev.z
(the device's size) and @clear (the sheet's clearance_mm).
Ops:
- box {{id, size, at, centered}}: centered true -> `at` is the box center; false -> `at` is its min corner.
- cylinder {{id, radius, height, axis, at}}: `at` is the center.
- polygon_extrude {{id, plane, points, height, at}}: points [u, v] use the plane's two axes in XYZ order, extruded
  by height along the remaining axis in its + direction, then moved by `at`.
- hole {{id, target, at, radius, depth, axis}}: cuts a cylinder centered at `at` out of target.
- union / cut / intersect {{id, a, b}}: cut is a minus b; pieces must overlap to fuse into one solid.
- fillet / chamfer {{id, target, selector, radius}}; shell {{id, target, selector, thickness}}.
- translate {{id, target, vector}}; rotate {{id, target, axis, deg}} around a world axis through the origin;
  mirror {{id, target, plane}}.
target, a and b must name an EARLIER op.

Example, for a different device and request:
{example}"""


async def amain(args: argparse.Namespace) -> int:
    import httpx

    from checks.pool import make_pool
    from eval.run_eval import git_commit
    from llm.client import LLMServerError, base_url

    tasks = task_ids(args.tasks)
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    commit = git_commit()
    # conditions side by side per task and seed, so both see the same server load and a partial run stays paired
    jobs = [
        {"experiment": "E1", "condition": c, "task": t, "seed": s, "concurrency": args.concurrency, "commit": commit}
        for s in seeds
        for t in tasks
        for c in CONDITIONS
    ]
    if args.dry_run:
        done = read_done(args.out)
        print(f"{len(jobs)} attempts, {sum(key(j) in done for j in jobs)} already in {args.out.name}")
        return 0
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            (await client.get(f"{base_url()}/v1/models")).raise_for_status()
    except httpx.HTTPError as e:
        print(f"not starting: llama-server at {base_url()} didn't answer: {type(e).__name__}")
        return 2

    runner = E1(make_pool(args.workers))
    stopped = None
    try:
        written = await run_jobs(jobs, runner, args.out, args.concurrency)
    except* LLMServerError as eg:
        stopped = eg.exceptions[0]
    finally:
        runner.pool.shutdown(wait=True, cancel_futures=True)
    if stopped:
        print(f"stopped: {stopped}\nrows written so far are kept; rerun the same command to resume")
        return 1
    print(f"done: {written} new rows in {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    from checks.pool import N_WORKERS

    ap = argparse.ArgumentParser(description="E1: grammar vs free-form CadQuery, one design attempt each.")
    ap.add_argument("--tasks", default="all", help="'all' or a comma list of names or numbers, e.g. 01,03")
    ap.add_argument("--seeds", default="0,1,2", help="comma separated, like run_eval.py")
    ap.add_argument("--concurrency", type=int, default=4, help="attempts generating at once")
    ap.add_argument("--workers", type=int, default=N_WORKERS, help="check worker processes")
    ap.add_argument("--out", type=Path, default=RUNS)
    ap.add_argument("--dry-run", action="store_true", help="count what would run, run nothing")
    ap.add_argument("--recheck-freeform", action="store_true", help="re-check saved free-form geometry, no LLM calls")
    args = ap.parse_args(argv)
    if args.recheck_freeform:
        return recheck_freeform(args.out, args.workers)
    return asyncio.run(amain(args))


if __name__ == "__main__":
    sys.exit(main())
