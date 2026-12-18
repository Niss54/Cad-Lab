"""Evaluation runner for the design-fix loop: L1 and L1N1 (loop off/on), E3 (designers), E2 (sweep off/on),
L1v2/L1n1v2 (the same loop off/on with the new repair fixes), L5 (the v4 loop off/on, 1 and 4 designers) and
E4 (GPU and CPU work overlapped vs in turns) -> runs.jsonl."""
# usage: python eval/run_eval.py --dry-run
#        python eval/run_eval.py --only L1 --tasks 06_gx10_tray --seeds 0 --budget 60

import argparse
import asyncio
import contextlib
import functools
import json
import logging
import math
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

# keep the top level light: spawned pool workers re-run it before their thread caps are set
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TASK_DIR = ROOT / "eval" / "fit_tasks"
RUNS = ROOT / "eval" / "results" / "runs.jsonl"
ARTIFACTS = ROOT / "artifacts" / "eval"
log = logging.getLogger("caliper.eval")

# run_design's repair options, passed explicitly in every run and written into its row. OLD_LOOP is the loop
# before them (Qwen's patches only, set_param allowed), so rows from before they existed stay comparable;
# V2_LOOP is what L1v2/L1n1v2 ran with; V3_LOOP adds the bridge and the structural escalation; V4_LOOP adds
# the pose fix, so it has everything
LOOP_FLAGS = ("no_set_param", "sweep_fixes", "seat_fix", "collision_report", "bridge_fix", "escalate", "pose_fix")
OLD_LOOP = dict.fromkeys(LOOP_FLAGS, False)
V2_LOOP = {**OLD_LOOP, "no_set_param": True, "sweep_fixes": True, "seat_fix": True, "collision_report": True}
V3_LOOP = {**V2_LOOP, "bridge_fix": True, "escalate": True}
V4_LOOP = dict.fromkeys(LOOP_FLAGS, True)
# in the order they run, so the most important data lands first
EXPERIMENTS = {
    "L1": [
        ("loop_off", {"n": 4, "max_iters": 1, "k": 64, **OLD_LOOP}),
        ("loop_on", {"n": 4, "max_iters": 4, "k": 64, **OLD_LOOP}),
    ],
    "E3": [
        ("n1", {"n": 1, "max_iters": 4, "k": 64, **OLD_LOOP}),
        ("n4", {"n": 4, "max_iters": 4, "k": 64, **OLD_LOOP}),
        ("n16", {"n": 16, "max_iters": 4, "k": 64, **OLD_LOOP}),
    ],
    # k=0 makes the sweep check the template's defaults and nothing else
    "E2": [
        ("sweep_off", {"n": 4, "max_iters": 1, "k": 0, **OLD_LOOP}),
        ("sweep_on", {"n": 4, "max_iters": 1, "k": 64, **OLD_LOOP}),
    ],
    # L1 with one designer, so the loop can't hide behind three other first templates
    "L1N1": [
        ("loop_off", {"n": 1, "max_iters": 1, "k": 64, **OLD_LOOP}),
        ("loop_on", {"n": 1, "max_iters": 4, "k": 64, **OLD_LOOP}),
    ],
    # the before/after: L1 and L1N1 again with the seat, the sweep's fixes, no set_param and the collision report
    "L1v2": [
        ("loop_off", {"n": 4, "max_iters": 1, "k": 64, **V2_LOOP}),
        ("loop_on", {"n": 4, "max_iters": 4, "k": 64, **V2_LOOP}),
    ],
    "L1n1v2": [
        ("loop_off", {"n": 1, "max_iters": 1, "k": 64, **V2_LOOP}),
        ("loop_on", {"n": 1, "max_iters": 4, "k": 64, **V2_LOOP}),
    ],
    # one designer repairing its own design with everything on; loop_off would be L1n1v2's loop_off again
    "L1n1v3": [
        ("loop_on", {"n": 1, "max_iters": 4, "k": 64, **V3_LOOP}),
    ],
    # L1n1v3 with the pose fix
    "L1n1v4": [
        ("loop_on", {"n": 1, "max_iters": 4, "k": 64, **V4_LOOP}),
    ],
    # the v4 loop at full size: loop off vs on with 1 designer and with 4, side by side in one session at one commit
    "L5": [
        ("n1_loop_off", {"n": 1, "max_iters": 1, "k": 64, **V4_LOOP}),
        ("n1_loop_on", {"n": 1, "max_iters": 4, "k": 64, **V4_LOOP}),
        ("n4_loop_off", {"n": 4, "max_iters": 1, "k": 64, **V4_LOOP}),
        ("n4_loop_on", {"n": 4, "max_iters": 4, "k": 64, **V4_LOOP}),
    ],
    # GPU and CPU work at the same time (how every run works) vs in turns: all templates first, then all sweeps.
    # First templates only (max_iters 1), so nothing but the overlap differs; 8 designers, the live default
    "E4": [
        ("overlap_on", {"n": 8, "max_iters": 1, "k": 64, **V4_LOOP, "overlap": True}),
        ("overlap_off", {"n": 8, "max_iters": 1, "k": 64, **V4_LOOP, "overlap": False}),
    ],
}
# timing experiments: the two conditions swap places from one task/seed pair to the next, so neither always
# runs first (the first of a pair meets colder caches), and each run is watched (events + telemetry)
TIMED = ("E4",)
# how often a watched run samples the chip, like the API's sampler (api/telemetry.PERIOD_S)
WATCH_PERIOD_S = 0.5
# a core counts as busy at this load or more
CORE_BUSY_PCT = 50.0
# what runs without --only; L1N1 and the v2 experiments only run when they are asked for
DEFAULT_ONLY = ("L1", "E3", "E2")
OUTCOMES = ("kept", "no_gain", "bad_patch")
# how long run_design waits past the budget before it cancels lineages that are still in a call
OVERRUN_S = 120


def load_tasks(names: list[str] | None = None) -> dict[str, dict]:
    tasks = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(TASK_DIR.glob("*.json"))}
    if names:
        missing = [n for n in names if n not in tasks]
        if missing:
            raise SystemExit(f"unknown tasks {missing}; there are {list(tasks)}")
        tasks = {n: tasks[n] for n in names}
    return tasks


def plan(only: list[str], tasks: list[str], seeds: list[int], budget_s: float) -> list[dict]:
    """Every run as a spec; conditions sit side by side per task and seed, so a partial run stays paired."""
    specs = []
    for experiment in EXPERIMENTS:
        if experiment not in only:
            continue
        pair = 0
        for seed in seeds:
            for task in tasks:
                conditions = EXPERIMENTS[experiment]
                if experiment in TIMED and pair % 2:
                    conditions = conditions[::-1]
                pair += 1
                for condition, config in conditions:
                    specs.append({"experiment": experiment, "condition": condition, "task": task, "seed": seed,
                                  **config, "budget_s": budget_s})
    return specs


def row_key(row: dict) -> tuple:
    return row["experiment"], row["condition"], row["task"], row["seed"]


def config_key(row: dict) -> tuple:
    # two rows with the same one of these are the same run under different names; rows written before the
    # flags existed ran the old loop, i.e. all of them off
    flags = tuple(bool(row.get(f, False)) for f in LOOP_FLAGS)
    # rows from before E4 all ran overlapped
    return (row["task"], row["seed"], row["n"], row["max_iters"], row["k"], row["budget_s"], *flags,
            bool(row.get("overlap", True)))


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            # a line cut off by a crash mid-write; its run just happens again
            log.warning("skipping a broken line in %s", path)
    return rows


def append_row(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
        f.flush()


def _clean(x):
    # json has no infinity: a miss without a number is written as null
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


def _final_tag(lin) -> str:
    if lin.winner:
        return "passed"
    if lin.iterations:
        return lin.iterations[-1].first_failure
    reason = lin.reason or ""
    if reason.startswith("time budget") or reason.startswith("stopped at the time budget"):
        return "out_of_time"
    # "crashed" is what older rows say; the loop now says "internal error"
    if reason.startswith(("crashed", "internal error")):
        return "crashed"
    return "no_template"


def _usage(result) -> dict | None:
    # the loop's own totals (calls, failed, retries, tokens_in, tokens_out, seconds...); null if it has none
    summary = getattr(getattr(result, "usage", None), "summary", None)
    return summary() if callable(summary) else None


def git_commit() -> str | None:
    """The short hash of the code that is running, with -dirty if tracked files differ from it."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10, check=True).stdout

    try:
        commit = git("rev-parse", "--short", "HEAD").strip()
        dirty = git("status", "--porcelain", "--untracked-files=no").strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return (commit + ("-dirty" if dirty else "")) or None


def build_row(spec: dict, result, error: str | None = None, started_at: str = "", commit: str | None = None) -> dict:
    """One runs.jsonl line from a RunResult; with an error there is no result and the run counts as failed."""
    lineages = result.lineages if result is not None else []
    winners = [lin for lin in lineages if lin.winner and lin.passed_at_s is not None]
    first = min(winners, key=lambda lin: lin.passed_at_s) if winners else None
    ended = [lin for lin in lineages if lin.iterations]
    best = max(ended, key=lambda lin: lin.iterations[-1].fitness) if ended else None

    # the closest design that still fails; lineages that never got a template only count if nothing else does
    losers = [lin for lin in lineages if not lin.winner]
    failing = [lin for lin in losers if lin.iterations]
    check, reason = None, None
    if failing:
        closest = max(failing, key=lambda lin: lin.iterations[-1].fitness)
        check, reason = closest.iterations[-1].first_failure, closest.iterations[-1].reason
    elif losers:
        check = Counter(_final_tag(lin) for lin in losers).most_common(1)[0][0]
        reason = losers[0].reason
    if error:
        check, reason = "run_error", error

    outcomes = Counter(t.outcome for lin in lineages for it in lin.iterations for t in it.tries)
    return {
        **spec,
        # the code that made this row
        "commit": commit,
        "run_id": result.run_id if result is not None else None,
        "started_at": started_at,
        "seconds": round(result.seconds, 3) if result is not None else None,
        "solved": bool(result.winners) if result is not None else False,
        "n_winners": len(result.winners) if result is not None else 0,
        "time_to_first_pass_s": first.passed_at_s if first else None,
        # a lineage only looks at the clock between steps, so a first template can still pass after the budget
        "solved_in_budget": bool(first) and first.passed_at_s <= spec["budget_s"],
        # the iteration the first winner passed at (0 = the designer's own template)
        "first_pass_iteration": first.iterations[-1].iteration if first and first.iterations else None,
        "best_fitness": _clean(best.iterations[-1].fitness) if best else None,
        # the most iterations any lineage recorded, counting its first template
        "iterations_used": max((len(lin.iterations) for lin in lineages), default=0),
        "patch_outcomes": {name: outcomes.get(name, 0) for name in OUTCOMES},
        "best_failing_check": check,
        "best_failing_reason": (reason or "")[:300] or None,
        "usage": _usage(result),
        "error": error,
        "lineages": [
            {
                "designer_id": lin.designer_id,
                "status": lin.status,
                "final": _final_tag(lin),
                "reason": (lin.reason or "")[:300],
                "passed_at_s": lin.passed_at_s,
                "iterations": [
                    {"iteration": it.iteration, "fitness": _clean(it.fitness), "passed": it.n_passed > 0,
                     "first_failure": it.first_failure, "kept": it.kept,
                     "structural": getattr(it, "structural", False),
                     # who proposed each patch tried (seat, bridge, sweep, or Qwen's fix/improve/...), and the kept one
                     "tries": [f"{getattr(t, 'kind', '?')}:{t.outcome}" for t in it.tries],
                     "kept_by": next((getattr(t, "kind", None) for t in it.tries if t.outcome == "kept"), None)}
                    for it in lin.iterations
                ],
            }
            for lin in lineages
        ],
    }


def _seeded_chat(seed: int):
    from llm.client import chat_json

    # gives every repeat its own sampling seed in llama-server; the same prompt and seed still don't
    # always give the same reply when other slots are busy, so a seed is a repeat, not a replay
    return functools.partial(chat_json, seed=seed)


def _run_id(spec: dict) -> str:
    return f"{spec['experiment']}-{spec['condition']}-{spec['task']}-s{spec['seed']}"


class Watch:
    """What a timed run records on top of its row: the run's own events, and the chip sampled twice a second with
    the API sampler's code (api/telemetry.py), so "busy" means what eval/overlap.py means by it."""

    KEPT = ("designer_started", "template_ready", "compile_failed", "candidate_passed", "designer_dead", "run_done")

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        # [t, type, designer_id, evaluated, passed, total]; t is the run's own clock
        self.events: list[list] = []
        # [t, tok_per_s, checks_per_s, gpu_util, cores_busy]
        self.samples: list[list] = []
        # where the run's clock starts on ours, known from its first event
        self.t0: float | None = None

    def emit(self, event) -> None:
        from api import telemetry

        e = event if isinstance(event, dict) else event.model_dump(mode="json")
        if self.t0 is None:
            self.t0 = time.monotonic() - e.get("t", 0.0)
        kind = e.get("type")
        if kind == "sweep_progress":
            telemetry.checks.note(self.run_id, e["designer_id"], e["evaluated"])
            self.events.append([e["t"], kind, e["designer_id"], e["evaluated"], e["passed"], e["total"]])
        elif kind in self.KEPT:
            self.events.append([e["t"], kind, e.get("designer_id"), None, None, None])

    async def sample(self) -> None:
        import httpx
        import psutil

        from api import telemetry

        # psutil's first per-core reading is always 0, and the token counter needs a first look to count from
        psutil.cpu_percent(percpu=True)
        async with httpx.AsyncClient() as client:
            await telemetry.sample(client)
            while True:
                await asyncio.sleep(WATCH_PERIOD_S)
                s = await telemetry.sample(client)
                busy = sum(c >= CORE_BUSY_PCT for c in s["cpu_cores"])
                self.samples.append([time.monotonic(), s["tok_per_s"], s["checks_per_s"], s["gpu_util"], busy])

    def measures(self, seconds: float | None) -> dict:
        """The timed run's own numbers. Busy shares use eval/overlap.py's definitions: the GPU is busy in a sample
        with tok_per_s > 0, the CPU cores in one with checks_per_s > 0."""
        t0 = self.t0 if self.t0 is not None else (self.samples[0][0] if self.samples else 0.0)
        end = seconds if seconds is not None else float("inf")
        samples = [[round(t - t0, 2), tok, chk, gpu, busy] for t, tok, chk, gpu, busy in self.samples if 0 <= t - t0 <= end]
        gpu = [s for s in samples if s[1] > 0]
        cpu = [s for s in samples if s[2] > 0]
        both = [s for s in samples if s[1] > 0 and s[2] > 0]
        n = len(samples)

        def mean(values: list[float]) -> float | None:
            return round(sum(values) / len(values), 2) if values else None

        first_template: dict[int, float] = {}
        checked: dict[int, float] = {}
        ended: dict[int, float] = {}
        first_pass = None
        for t, kind, designer, evaluated, passed, total in self.events:
            if kind == "template_ready":
                first_template.setdefault(designer, t)
            elif kind == "sweep_progress":
                if evaluated == total:
                    checked.setdefault(designer, t)
                if passed and first_pass is None:
                    first_pass = t
            elif kind in ("candidate_passed", "designer_dead"):
                ended.setdefault(designer, t)
        # a designer that never wrote a template is done, as far as templates go, when it died
        written = {d: first_template.get(d, ended.get(d)) for d in set(first_template) | set(ended)}
        templates_done = max((t for t in written.values() if t is not None), default=None)
        # a sweep cut off before its last sample still ends with its designer
        all_checked = max((checked.get(d, ended.get(d, 0.0)) for d in first_template), default=None)
        sweeps = [e for e in self.events if e[1] == "sweep_progress"]
        return {
            "telemetry_samples": n,
            "gpu_busy_share": round(len(gpu) / n, 4) if n else None,
            "cpu_busy_share": round(len(cpu) / n, 4) if n else None,
            "both_busy_share": round(len(both) / n, 4) if n else None,
            "tok_per_s_generating": mean([s[1] for s in gpu]),
            "checks_per_s_checking": mean([s[2] for s in cpu]),
            "gpu_util_mean": mean([s[3] for s in samples if s[3] is not None]),
            "cores_busy_mean": mean([s[4] for s in samples]),
            "templates_written": len(first_template),
            # when the last designer's template arrived, and when the last first sweep finished
            "templates_done_s": templates_done,
            "all_checked_s": all_checked,
            # the first time a sweep reported a passing sample (before the STL and the render are made)
            "first_pass_checked_s": first_pass,
            "first_sweep_progress_s": sweeps[0][0] if sweeps else None,
            # sweep reports that came in before the last template: none when the two sides take turns
            "sweep_reports_before_last_template": sum(1 for e in sweeps if templates_done is not None and e[0] < templates_done),
        }

    def record(self, spec: dict, seconds: float | None) -> dict:
        """One line for telemetry.jsonl, so the timeline figure is drawn from what was measured."""
        t0 = self.t0 if self.t0 is not None else (self.samples[0][0] if self.samples else 0.0)
        return {"run_id": self.run_id, "experiment": spec["experiment"], "condition": spec["condition"],
                "task": spec["task"], "seed": spec["seed"], "seconds": seconds, "period_s": WATCH_PERIOD_S,
                "samples": [[round(t - t0, 2), tok, chk, gpu, busy] for t, tok, chk, gpu, busy in self.samples],
                "events": self.events}


async def _prime(sheet, twin, n: int) -> float:
    """Read the designers' shared prompt into n of Qwen's slots (one token back each), as the demo's Warm up
    does for one, so a timed run starts as warm in either condition. Returns the seconds it took."""
    from agents.designer import shared_prefix, system_prompt
    from llm.client import chat_text

    messages = [{"role": "system", "content": system_prompt(sheet, twin)}, {"role": "user", "content": shared_prefix(sheet, twin)}]
    t0 = time.perf_counter()
    await asyncio.gather(*(chat_text(messages, temperature=0.0, max_tokens=1) for _ in range(n)), return_exceptions=True)
    return round(time.perf_counter() - t0, 2)


def run_one(spec: dict, task: dict, pool, commit: str | None = None, extras_dir: Path | None = None) -> dict:
    from search.hints import HINTS
    from search.loop import run_design, template_writer
    from twins.models import ConstraintSheet, load_twin

    started = datetime.now().isoformat(timespec="seconds")
    # every designer and patched template, as checked, so a failure can be replayed from its exact template
    templates = ARTIFACTS / _run_id(spec)
    timed = spec["experiment"] in TIMED
    watch = Watch(_run_id(spec)) if timed else None
    primed = None
    sheet, twin = ConstraintSheet.model_validate(task["sheet"]), load_twin(task["device_id"])
    # only the conditions that set it pass overlap, so every other experiment calls run_design as it always did
    more = {"overlap": spec["overlap"]} if "overlap" in spec else {}

    async def go():
        nonlocal primed
        sampler = None
        if watch is not None:
            primed = await _prime(sheet, twin, spec["n"])
            sampler = asyncio.create_task(watch.sample())
            more["emit"] = watch.emit
        try:
            # the task's frozen sheet goes straight in, so the spec agent never runs
            return await run_design(
                task["request"], twin, n=spec["n"], max_iters=spec["max_iters"], k=spec["k"],
                time_budget_s=spec["budget_s"], sheet=sheet, hints=list(HINTS), pool=pool,
                chat=_seeded_chat(spec["seed"]), run_id=_run_id(spec), artifact_dir=ARTIFACTS,
                on_template=template_writer(ARTIFACTS),
                # never the defaults: those are for live runs and may change
                **{f: spec[f] for f in LOOP_FLAGS}, **more,
            )
        finally:
            if sampler is not None:
                sampler.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await sampler

    try:
        result = asyncio.run(go())
    except Exception as e:
        # a crashed run is a failed run, and the next one still happens
        log.exception("run %s crashed", _run_id(spec))
        row = build_row(spec, None, f"{type(e).__name__}: {e}"[:500], started, commit)
    else:
        row = build_row(spec, result, None, started, commit)
    row["templates_dir"] = _rel(templates) if templates.is_dir() else None
    if watch is not None:
        row["primed_s"] = primed
        row.update(watch.measures(row["seconds"]))
        if extras_dir is not None:
            append_row(extras_dir / "telemetry.jsonl", watch.record(spec, row["seconds"]))
    return row


def _pool_alive(pool) -> bool:
    # a sweep that had to rebuild a broken pool shuts the one we hold down
    try:
        pool.submit(int)
    except Exception:
        return False
    return True


def _llm_answers() -> str | None:
    import httpx

    from llm.client import base_url

    url = f"{base_url()}/v1/models"
    try:
        r = httpx.get(url, timeout=5)
    except httpx.HTTPError as e:
        return f"llama-server at {url} didn't answer: {type(e).__name__}"
    return None if r.status_code == 200 else f"llama-server at {url} returned {r.status_code}"


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def _mins(seconds: float) -> str:
    return f"{seconds / 60:.0f} min" if seconds >= 90 else f"{seconds:.0f} s"


def _loop_name(config: dict) -> str:
    flags = {f: config[f] for f in LOOP_FLAGS}
    for name, known in (("old loop", OLD_LOOP), ("loop v2", V2_LOOP), ("loop v3", V3_LOOP), ("loop v4", V4_LOOP)):
        if flags == known:
            return name
    return ", ".join(f for f in LOOP_FLAGS if flags[f]) or "old loop"


def _show_plan(specs: list[dict], todo: list[dict], copies: int, budget_s: float, out: Path) -> None:
    left = Counter((s["experiment"], s["condition"]) for s in todo)
    planned = Counter((s["experiment"], s["condition"]) for s in specs)
    print(f"plan: {len(specs)} runs, {len(specs) - len(todo)} already in {_rel(out)}, {len(todo)} to go")
    for experiment, conditions in EXPERIMENTS.items():
        for condition, c in conditions:
            if (experiment, condition) in planned:
                loop = _loop_name(c)
                print(f"  {experiment} {condition:<9} n={c['n']:<2} max_iters={c['max_iters']} k={c['k']:<2} "
                      f"{left[(experiment, condition)]}/{planned[(experiment, condition)]} to run ({loop})")
    runs = len(todo) - copies
    note = f" ({copies} more are copies of a run with the same settings)" if copies else ""
    # a run ends early once every lineage has passed or died; one stuck in a Qwen call is only cut off
    # OVERRUN_S after the budget
    print(f"estimated time: {runs} runs x {budget_s:g} s budget = {_mins(runs * budget_s)}{note}; "
          f"at most {_mins(runs * (budget_s + OVERRUN_S))} if Qwen calls run past the budget")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the fix-loop experiments and append one row per run to runs.jsonl.")
    ap.add_argument("--only", default=",".join(DEFAULT_ONLY),
                    help=f"experiments to run, e.g. L1 or L1,E3; there are {', '.join(EXPERIMENTS)}")
    ap.add_argument("--tasks", default="", help="task names, comma separated (default: every fit task)")
    ap.add_argument("--seeds", default="0,1", help="comma separated; add 2 later to extend a finished run")
    ap.add_argument("--budget", type=float, default=90, help="time budget per run in seconds")
    ap.add_argument("--out", default=str(RUNS))
    ap.add_argument("--reuse", action="store_true",
                    help="when two conditions have the same settings, run once and copy the row (marked reused_from)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and the estimated time, run nothing")
    args = ap.parse_args(argv)

    only = [x.strip() for x in args.only.split(",") if x.strip()]
    unknown = [x for x in only if x not in EXPERIMENTS]
    if unknown:
        raise SystemExit(f"unknown experiments {unknown}; there are {list(EXPERIMENTS)}")
    seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
    tasks = load_tasks([x.strip() for x in args.tasks.split(",") if x.strip()] or None)
    out = Path(args.out).resolve()

    # runs.jsonl also holds other experiments' rows (E1 from eval/e1.py), which have no budget or n/k
    rows = [r for r in load_rows(out) if r.get("experiment") in EXPERIMENTS]
    other = sorted({r["budget_s"] for r in rows} - {args.budget})
    if other:
        # one file, one budget: rows run under another budget are a different condition
        print(f"{out} already has rows with budget {other} s; move it aside or pass --out to keep them apart")
        return 2
    specs = plan(only, list(tasks), seeds, args.budget)
    done = {row_key(r) for r in rows}
    todo = [s for s in specs if row_key(s) not in done]
    by_config = {config_key(r): r for r in rows}

    seen = set(by_config)
    copies = 0
    for s in todo:
        if args.reuse and config_key(s) in seen:
            copies += 1
        seen.add(config_key(s))
    _show_plan(specs, todo, copies, args.budget, out)
    if args.dry_run or not todo:
        return 0

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    down = _llm_answers()
    if down:
        print(f"not starting: {down}")
        return 2

    from checks.pool import N_WORKERS, make_pool

    # one pool for the whole session; starting CadQuery in every worker is slow
    pool = make_pool(N_WORKERS)
    commit = git_commit()
    t_start = time.monotonic()
    ran: list[float] = []
    to_run = len(todo) - copies
    try:
        for i, spec in enumerate(todo, 1):
            source = by_config.get(config_key(spec)) if args.reuse else None
            if source is not None:
                origin = source.get("reused_from") or f"{source['experiment']}/{source['condition']}"
                row = {**source, "experiment": spec["experiment"], "condition": spec["condition"],
                       "reused_from": origin}
            else:
                if not _pool_alive(pool):
                    pool = make_pool(N_WORKERS)
                t0 = time.monotonic()
                row = run_one(spec, tasks[spec["task"]], pool, commit, out.parent)
                ran.append(time.monotonic() - t0)
                if row["usage"] is not None and not row["usage"].get("tokens_out"):
                    # Qwen never answered: writing this (and every row after it) as a failure would be made-up data
                    print(f"stopping: Qwen gave no reply in {_run_id(spec)} ({row['best_failing_reason']}). "
                          "Nothing was written for it; run the same command again to continue.")
                    return 2
            append_row(out, row)
            by_config.setdefault(config_key(row), row)

            if row.get("reused_from"):
                what = f"copied from {row['reused_from']}"
            elif row["error"]:
                what = f"ERROR {row['error'][:80]}"
            elif row["solved"]:
                what = f"solved in {row['time_to_first_pass_s']:.1f} s at iteration {row['first_pass_iteration']}"
            else:
                what = f"not solved, closest fails {row['best_failing_check']}"
            eta = (to_run - len(ran)) * (sum(ran) / len(ran)) if ran else 0.0
            took = f" ({ran[-1]:.0f} s)" if source is None else ""
            print(f"[{i}/{len(todo)}] {spec['experiment']} {spec['condition']} {spec['task']} s{spec['seed']}: "
                  f"{what}{took} | elapsed {_mins(time.monotonic() - t_start)}, ETA {_mins(eta)}", flush=True)
    except KeyboardInterrupt:
        print("\nstopped; run the same command again to continue where it left off")
        return 130
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    print(f"done: {len(todo)} rows added to {_rel(out)} in {_mins(time.monotonic() - t_start)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
