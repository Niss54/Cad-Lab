"""CP1: one template -> parameter sweep -> CheckReports in the terminal."""
# usage: python scripts/run_sweep.py --template grammar/examples/zenscreen_cradle_handwritten.json \
#            --task eval/fit_tasks/01_zenscreen_stand.json --k 256

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    # heavy imports live here, not at the top: spawned workers re-run this file's top level,
    # and numpy must not load in them before the pool sets its thread caps
    from checks.geometry import export_stl
    from checks.pool import N_WORKERS, make_pool
    from grammar.schema import DesignTemplate
    from search.fitness import first_failure
    from search.sweep import sweep
    from twins.models import ConstraintSheet, load_twin

    ap = argparse.ArgumentParser(description="Sweep one template's params against a fit task.")
    ap.add_argument("--template", required=True, help="DesignTemplate JSON")
    ap.add_argument("--task", required=True, help="eval/fit_tasks/*.json")
    ap.add_argument("--k", type=int, default=256, help="Latin hypercube samples (plus the defaults)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=5, help="seconds per sample")
    ap.add_argument("--workers", type=int, default=N_WORKERS)
    args = ap.parse_args()

    template = DesignTemplate.model_validate_json(Path(args.template).read_text(encoding="utf-8"))
    task = json.loads(Path(args.task).read_text(encoding="utf-8"))
    twin = load_twin(task["device_id"])
    sheet = ConstraintSheet.model_validate(task["sheet"])
    name = Path(args.task).stem
    print(f"task {name}: {task['request']}")
    print(f"template: {template.strategy!r}, {len(template.params)} params, {len(template.ops)} ops; twin {twin.id}")
    print(f"sweep: defaults + {args.k} Latin hypercube samples, {args.workers} workers, {args.timeout:g} s timeout")

    total = args.k + 1
    t0 = time.perf_counter()
    batches = 0

    def progress(evaluated: int, passed: int) -> None:
        nonlocal batches
        batches += 1
        secs = time.perf_counter() - t0
        print(f"  batch {batches}: {evaluated}/{total} checked, {passed} passed, {secs:.1f} s", flush=True)

    pool = make_pool(args.workers)
    try:
        result = sweep(template, twin, sheet, pool, k=args.k, seed=args.seed, timeout_s=args.timeout, on_progress=progress)
        # the sweep hands back a new pool if a worker crashed
        pool = result.pool
    finally:
        pool.shutdown(wait=True, cancel_futures=True)

    print("\ntop 5 samples:")
    print(f"  {'#':>2}  {'passed':<6}  {'first failure':<13}  {'violation':>10}  params")
    for rank, s in enumerate(result.top(5), 1):
        ff = first_failure(s.report)
        passed = "yes" if s.report.passed else "no"
        check = "-" if s.report.passed else ff.check
        violation = "" if s.report.passed else f"{ff.violation:.3g}"
        values = ", ".join(f"{k}={v:.3g}" for k, v in s.params.items())
        print(f"  {rank:>2}  {passed:<6}  {check:<13}  {violation:>10}  {values}")

    print(f"\nfirst failures: {result.first_fail_counts or 'none'}")
    if result.n_passed:
        r = result.best_report
        print(f"winner: {r.grams_est:.1f} g PLA, bbox {' x '.join(f'{v:.1f}' for v in r.bbox_mm)} mm, "
              f"overhang {r.overhang_frac:.1%}, score {r.score:.2f}")
        if r.reasons:
            print(f"notes: {'; '.join(r.reasons)}")
        path = export_stl(template, result.best_params, twin, sheet, ROOT / "artifacts" / f"{name}_best.stl")
        print(f"STL: {path.relative_to(ROOT)}")
    else:
        print(f"no winner: {result.failure_summary}")
    print(f"\n{result.n_evaluated} samples in {result.seconds:.1f} s = {result.samples_per_s:.1f} samples/s, "
          f"{result.n_passed} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
