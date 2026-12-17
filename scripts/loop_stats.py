"""Run the design-fix loop several times on one fit task and report real pass rates."""
# usage: python scripts/loop_stats.py --task eval/fit_tasks/01_zenscreen_stand.json --runs 3 --n 8 --iters 3

import argparse
import asyncio
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _patch_reason(detail: str) -> str:
    # "replace_op: unknown op id 'union' (ops: ...)" -> "unknown op id"
    text = detail.split(": ", 1)[1] if ": " in detail else detail
    text = re.split(r"['(\[]", text)[0]
    text = re.sub(r"\b(op \d+|\d+(\.\d+)?)\b", "", text)
    return " ".join(text.split())[:40] or "?"


def _summarize_run(result) -> dict:
    lineages = []
    for lin in result.lineages:
        passed_at = lin.iterations[-1].iteration if lin.winner else None
        tries = [t for it in lin.iterations for t in it.tries]
        lineages.append({
            "designer_id": lin.designer_id,
            "hint": lin.hint.split(":")[0],
            "passed": lin.winner is not None,
            "passed_at_iteration": passed_at,
            "first_failure_i0": lin.iterations[0].first_failure if lin.iterations else "no template",
            "final_failure": None if lin.winner else (lin.iterations[-1].first_failure if lin.iterations else "no template"),
            "reason": lin.reason,
            "iterations": [
                {"iteration": it.iteration, "first_failure": it.first_failure, "why": it.reason[:300],
                 # json has no infinity: a miss with no number shows as null
                 "fitness": [None if isinstance(v, float) and not math.isfinite(v) else v for v in it.fitness]}
                for it in lin.iterations
            ],
            "tries": [{"outcome": t.outcome, "action": t.action, "detail": t.detail} for t in tries],
        })
    return {
        "run_id": result.run_id,
        "seconds": result.seconds,
        "winners": result.winners,
        "lineages": lineages,
        "usage": result.usage.summary(),
    }


def main() -> int:
    # heavy imports live here: spawned workers re-run this file's top level before the thread caps
    from checks.pool import N_WORKERS, make_pool
    from search.loop import run_design, template_writer
    from twins.models import ConstraintSheet, load_twin

    ap = argparse.ArgumentParser(description="Pass rates of the design-fix loop over several runs.")
    ap.add_argument("--task", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--n", type=int, default=8, help="lineages per run")
    ap.add_argument("--iters", type=int, default=3, help="iterations per lineage, counting the first template")
    ap.add_argument("--k", type=int, default=64)
    ap.add_argument("--budget", type=float, default=300, help="time budget per run, seconds")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--task-sheet", action="store_true", help="use the task's frozen sheet instead of the spec agent")
    ap.add_argument("--out", default="eval/results/loop_stats.json")
    ap.add_argument("--save-templates", action="store_true",
                    help="save every designer and patched template it checks under artifacts/loop_stats/<run>/")
    args = ap.parse_args()

    task = json.loads((ROOT / args.task).read_text(encoding="utf-8"))
    twin = load_twin(task["device_id"])
    frozen = ConstraintSheet.model_validate(task["sheet"])
    name = Path(args.task).stem
    print(f"loop stats: {name}, {args.runs} runs x {args.n} lineages x {args.iters} iterations, k={args.k}, "
          f"budget {args.budget:g} s, render {'off' if args.no_render else 'on'}", flush=True)

    saved = ROOT / "artifacts" / "loop_stats"
    on_template = template_writer(saved) if args.save_templates else None
    runs = []
    pool = make_pool(N_WORKERS)
    try:
        for r in range(args.runs):
            result = asyncio.run(run_design(
                task["request"], twin, n=args.n, max_iters=args.iters, k=args.k, time_budget_s=args.budget,
                use_render=not args.no_render, sheet=frozen if args.task_sheet else None, pool=pool,
                on_template=on_template,
            ))
            runs.append(_summarize_run(result))
            s = runs[-1]
            print(f"  run {r + 1}/{args.runs} {s['run_id']}: {len(s['winners'])}/{args.n} passed, {s['seconds']:.0f} s",
                  flush=True)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)

    lineages = [lin for s in runs for lin in s["lineages"]]
    passed = [lin for lin in lineages if lin["passed"]]
    at_i0 = sum(lin["passed_at_iteration"] == 0 for lin in passed)
    after_repair = len(passed) - at_i0
    tries = [t for lin in lineages for t in lin["tries"]]
    outcomes = Counter(t["outcome"] for t in tries)
    bad = Counter(_patch_reason(t["detail"]) for t in tries if t["outcome"] == "bad_patch")
    kept_actions = Counter(t["action"] for t in tries if t["outcome"] == "kept")
    i0_failures = Counter(lin["first_failure_i0"] for lin in lineages if lin["first_failure_i0"] != "passed")
    final_failures = Counter(lin["final_failure"] for lin in lineages if not lin["passed"])
    by_hint = Counter(lin["hint"] for lin in passed)
    usage = {k: sum(s["usage"][k] for s in runs) for k in
             ("calls", "failed", "retries", "tokens_in", "tokens_out", "designer_valid_raw", "designer_tidied", "designer_calls")}
    mean_s = sum(s["seconds"] for s in runs) / len(runs)

    print(f"\n  {'run':<12} {'winners':>8} {'at i0':>6} {'repaired':>9} {'seconds':>8} {'Qwen calls':>11}")
    for s in runs:
        won = [lin for lin in s["lineages"] if lin["passed"]]
        i0 = sum(lin["passed_at_iteration"] == 0 for lin in won)
        print(f"  {s['run_id']:<12} {len(won):>5}/{args.n:<2} {i0:>6} {len(won) - i0:>9} {s['seconds']:>8.0f} "
              f"{s['usage']['calls']:>11}")
    print(f"  {'all runs':<12} {len(passed):>5}/{len(lineages):<2} {at_i0:>6} {after_repair:>9} {mean_s:>8.0f} "
          f"{usage['calls']:>11}  (mean seconds)")

    def top(counter: Counter, n: int = 6) -> str:
        return ", ".join(f"{k} {v}" for k, v in counter.most_common(n)) or "none"

    print(f"\n  pass rate: {len(passed)}/{len(lineages)} lineages = {len(passed) / len(lineages):.0%}"
          f" ({at_i0} on the designer's first template, {after_repair} after a repair)")
    print(f"  passes by hint: {top(by_hint, 16)}")
    print(f"  first-template failures: {top(i0_failures)}")
    print(f"  final failures (lineages that never passed): {top(final_failures)}")
    print(f"  patches tried: {len(tries)} -> kept {outcomes['kept']}, no gain {outcomes['no_gain']}, "
          f"bad {outcomes['bad_patch']}; kept by action: {top(kept_actions)}")
    print(f"  bad patch reasons: {top(bad)}")
    print(f"  designer replies valid as written {usage['designer_valid_raw']}/{usage['designer_calls']}, "
          f"tidied by fixup {usage['designer_tidied']}; Qwen calls {usage['calls']}, failed {usage['failed']}, "
          f"retries {usage['retries']}; tokens {usage['tokens_in']} in / {usage['tokens_out']} out")

    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "task": name, "when": time.strftime("%Y-%m-%d %H:%M:%S"),
        "settings": {k: getattr(args, k) for k in ("runs", "n", "iters", "k", "budget", "no_render", "task_sheet")},
        "summary": {
            "lineages": len(lineages), "passed": len(passed), "passed_at_i0": at_i0, "passed_after_repair": after_repair,
            "mean_seconds": round(mean_s, 1), "patch_outcomes": dict(outcomes), "bad_patch_reasons": dict(bad),
            "first_template_failures": dict(i0_failures), "final_failures": dict(final_failures),
            "passes_by_hint": dict(by_hint), "usage": usage,
        },
        "runs": runs,
    }, indent=1), encoding="utf-8")
    print(f"\n  saved {args.out}")
    if args.save_templates:
        print(f"  templates: {saved.relative_to(ROOT)}/<run id>/ "
              f"({sum(len(list((saved / s['run_id']).glob('*.json'))) for s in runs if (saved / s['run_id']).exists())} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
