"""Render the CP1 winner (front, side, top, iso) to a PNG, inside the worker pool like the critic will."""
# usage: python scripts/render_demo.py [--template ...] [--task ...] [--k 256] [--out artifacts/<task>_best.png]

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    # heavy imports live here: spawned workers re-run this file's top level before the thread caps
    from checks.pool import N_WORKERS, make_pool
    from checks.render import render_views
    from grammar.schema import DesignTemplate
    from search.sweep import sweep
    from twins.models import ConstraintSheet, load_twin

    ap = argparse.ArgumentParser(description="Sweep a template, then render the best sample.")
    ap.add_argument("--template", default="grammar/examples/zenscreen_cradle_handwritten.json")
    ap.add_argument("--task", default="eval/fit_tasks/01_zenscreen_stand.json")
    ap.add_argument("--k", type=int, default=256)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None, help="default: artifacts/<task>_best.png")
    args = ap.parse_args()

    template = DesignTemplate.model_validate_json((ROOT / args.template).read_text(encoding="utf-8"))
    task = json.loads((ROOT / args.task).read_text(encoding="utf-8"))
    twin = load_twin(task["device_id"])
    sheet = ConstraintSheet.model_validate(task["sheet"])
    name = Path(args.task).stem
    out = Path(args.out) if args.out else ROOT / "artifacts" / f"{name}_best.png"

    pool = make_pool(N_WORKERS)
    try:
        # same template, task, k and seed as run_sweep.py, so this is the same winner
        result = sweep(template, twin, sheet, pool, k=args.k, seed=args.seed)
        pool = result.pool
        best = result.best_report
        status = "winner" if best.passed else "closest sample (nothing passed)"
        print(f"{status}: {', '.join(f'{k}={v:.3g}' for k, v in result.best_params.items())}")
        t0 = time.perf_counter()
        path = pool.submit(render_views, template, result.best_params, twin, sheet, out).result(timeout=60)
        secs = time.perf_counter() - t0
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    print(f"rendered {path} in {secs:.2f} s (in a pool worker), {Path(path).stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
