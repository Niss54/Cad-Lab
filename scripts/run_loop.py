"""Run the Qwen design-fix loop on a fit task and print every lineage's history."""
# usage: python scripts/run_loop.py --task eval/fit_tasks/01_zenscreen_stand.json --n 4 --iters 3

import argparse
import asyncio
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _fitness(f) -> str:
    from search.fitness import HARD_CHECKS

    # (hard checks passed in order, -miss, score)
    checks, miss, score = f
    if checks == len(HARD_CHECKS):
        return f"passes, score {score:.1f}"
    return f"{checks}/{len(HARD_CHECKS)} checks, miss {'?' if not math.isfinite(miss) else f'{-miss:.3g}'}"


def _short(text: str, n: int = 110) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 3] + "..."


def main() -> int:
    # heavy imports live here: spawned workers re-run this file's top level before the thread caps
    from checks.pool import N_WORKERS, make_pool
    from search.loop import run_design
    from twins.models import ConstraintSheet, load_twin

    ap = argparse.ArgumentParser(description="Request -> sheet -> N lineages of design, sweep, recommend, patch.")
    ap.add_argument("--task", required=True)
    ap.add_argument("--n", type=int, default=4, help="designers (lineages)")
    ap.add_argument("--iters", type=int, default=3, help="iterations per lineage, counting the first template")
    ap.add_argument("--k", type=int, default=64, help="sweep samples per template")
    ap.add_argument("--budget", type=float, default=180, help="time budget in seconds")
    ap.add_argument("--no-render", action="store_true", help="don't show the recommender a picture")
    ap.add_argument("--task-sheet", action="store_true", help="use the task's frozen sheet instead of the spec agent")
    ap.add_argument("--old-loop", action="store_true",
                    help="Qwen's patches only, set_param allowed: no seat, no sweep fixes, no collision report")
    args = ap.parse_args()

    task = json.loads((ROOT / args.task).read_text(encoding="utf-8"))
    twin = load_twin(task["device_id"])
    frozen = ConstraintSheet.model_validate(task["sheet"])
    print(f"task {Path(args.task).stem}: {task['request']}")
    print(f"n={args.n} lineages, {args.iters} iterations each, k={args.k}, budget {args.budget:g} s, "
          f"render {'off' if args.no_render else 'on'}\n")

    def show(event) -> None:
        e = event if isinstance(event, dict) else event.model_dump(mode="json")
        kind, d = e["type"], e.get("designer_id")
        who = f"d{d:02d}" if d is not None else "run"
        if kind == "sweep_progress":
            return
        if kind == "spec_ready":
            s = e["sheet"]
            line = (f"sheet: {s['part_type']}, tilt {s['orientation']['tilt_deg']}, ports {s['open_ports']}, "
                    f"stable {s['must_be_stable']}, {s['objective']}")
        elif kind == "designer_started":
            line = f"started: {e['hint']}"
        elif kind == "template_ready":
            t = e["template"]
            line = f"template: {_short(t['strategy'], 60)!r}, {len(t['params'])} params, {len(t['ops'])} ops"
        elif kind == "compile_failed":
            line = f"compile failed: {_short(e['error'])}"
        elif kind == "repair_started":
            line = f"repair {e['attempt']}: {_short(e['summary'])}"
        elif kind == "recommendations_ready":
            recs = e["recs"]["recommendations"]
            line = f"{len(recs)} recommendations: " + " | ".join(r["change"]["action"] for r in recs)
        elif kind == "iteration_done":
            line = f"iteration {e['iteration']} done, patch {'kept' if e['kept'] else 'not kept'}"
        elif kind == "candidate_passed":
            line = f"PASSED: {e['design_id']} ({e['report']['grams_est']:.1f} g)"
        elif kind == "designer_dead":
            line = f"stopped: {_short(e['reason'])}"
        elif kind == "run_done":
            line = f"done, winners {e['winners']}"
        else:
            line = kind
        print(f"[{e['t']:6.1f}s] {who} {line}", flush=True)

    pool = make_pool(N_WORKERS)
    try:
        result = asyncio.run(
            run_design(
                task["request"], twin, n=args.n, max_iters=args.iters, k=args.k, time_budget_s=args.budget,
                use_render=not args.no_render, emit=show, sheet=frozen if args.task_sheet else None, pool=pool,
                **({f: False for f in ("no_set_param", "sweep_fixes", "seat_fix", "collision_report")}
                   if args.old_loop else {}),
            )
        )
    finally:
        pool.shutdown(wait=True, cancel_futures=True)

    if not args.task_sheet:
        differs = [k for k in ("part_type", "orientation", "open_ports", "must_be_stable", "objective")
                   if getattr(result.sheet, k) != getattr(frozen, k)]
        print(f"\nspec agent's sheet vs the task's frozen sheet: {'same' if not differs else f'differs in {differs}'}")

    print("\nlineages:")
    for lin in result.lineages:
        status = f"PASSED as {lin.winner}" if lin.winner else f"stopped: {lin.reason}"
        print(f"  d{lin.designer_id:02d} T={lin.temperature:.2f} {lin.hint.split(':')[0]}: {status}")
        for it in lin.iterations:
            print(f"    i{it.iteration} {_fitness(it.fitness)}, {it.n_passed}/{args.k + 1} samples passed"
                  + (f", first failure {it.first_failure}: {_short(it.reason, 80)}" if it.first_failure != "passed" else ""))
            for t in it.tries:
                fit = f", {_fitness(t.fitness)}" if t.fitness else ""
                note = f" ({_short(t.detail, 90)})" if t.detail else ""
                print(f"       {t.outcome:<9} {t.action} [{t.kind}, {t.evidence}] {_short(t.issue, 70)}{fit}{note}")

    print(f"\nwinners: {len(result.winners)}")
    winners = {lin.winner: lin for lin in result.lineages if lin.winner}
    for did in result.winners:
        last = winners[did].iterations[-1]
        print(f"  {did}: {last.grams:.1f} g, artifacts/{did}.stl + .png, params "
              + ", ".join(f"{k}={v:.3g}" for k, v in last.params.items()))
    if not result.winners:
        finals = Counter(lin.iterations[-1].first_failure for lin in result.lineages if lin.iterations)
        print(f"  none; most common final failure: {finals.most_common(1)[0] if finals else 'no templates'}")
        sample = next((lin for lin in result.lineages if lin.template is not None), None)
        if sample:
            print(f"  sample template (d{sample.designer_id:02d}):\n{sample.template.model_dump_json(indent=1)}")

    u = result.usage.summary()
    print(f"\ntotal {result.seconds:.1f} s; Qwen: {u['calls']} calls {u['by_agent']}, {u['retries']} retries, "
          f"{u['tokens_in']} prompt tokens, {u['tokens_out']} generated, {u['seconds']:.0f} s of calls; "
          f"designer replies valid as written {u['designer_valid_raw']}/{u['designer_calls']}, "
          f"tidied {u['designer_tidied']}")
    out = ROOT / "artifacts" / f"{result.run_id}_history.json"
    out.write_text(json.dumps(result.to_dict(), indent=1), encoding="utf-8")
    print(f"history: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
