"""Review an existing design: check it, ask Qwen for fixes, prove each one, and chain the best into the next round."""
# usage: python scripts/review_design.py grammar/examples/review/failed_collision.json \
#            --twin gx10 --task eval/fit_tasks/04_gx10_vertical.json --rounds 3

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def fix_line(fix) -> str:
    from search.review import describe_change

    verdict = "no_gain (already covered by the sweep)" if fix.skipped else fix.verdict
    line = f"  [{verdict}] ({fix.source}) {describe_change(fix.change, fix.notes)} | {fix.issue} | {fix.before_after}"
    if fix.error and fix.verdict == "bad_patch":
        line += f" | {fix.error[:120]}"
    return line


def main() -> int:
    # heavy imports live here: spawned workers re-run this file's top level before the thread caps
    from checks.pool import N_WORKERS, make_pool
    from grammar.schema import DesignTemplate
    from search.review import review_design, state
    from twins.models import ConstraintSheet, load_twin

    ap = argparse.ArgumentParser(description="Review a design, prove each recommended fix, and chain the best ones.")
    ap.add_argument("template", help="DesignTemplate JSON")
    ap.add_argument("--twin", required=True, help="twin id in twins/library/")
    ap.add_argument("--task", required=True, help="fit task JSON whose sheet the design is checked against")
    ap.add_argument("--rounds", type=int, default=3, help="review rounds; each applies the best proven fix")
    ap.add_argument("--time-limit", type=float, default=240, help="no new round starts after this many seconds")
    ap.add_argument("--k", type=int, default=64, help="sweep samples per design")
    ap.add_argument("--no-render", action="store_true", help="don't show the recommender a picture")
    args = ap.parse_args()

    template = DesignTemplate.model_validate_json(Path(args.template).read_text(encoding="utf-8"))
    twin = load_twin(args.twin)
    task = json.loads(Path(args.task).read_text(encoding="utf-8"))
    sheet = ConstraintSheet.model_validate(task["sheet"])
    if sheet.device_id != twin.id:
        print(f"note: the task's sheet is for {sheet.device_id}, checking against {twin.id}")
        sheet = sheet.model_copy(update={"device_id": twin.id})

    pool = make_pool(N_WORKERS)
    try:
        result = asyncio.run(review_design(
            template, twin, sheet, k=args.k, pool=pool, rounds=args.rounds, time_limit_s=args.time_limit,
            use_render=not args.no_render,
        ))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)

    for rnd in result.rounds:
        b = rnd.baseline
        label = f"round {rnd.round}{' (structural)' if rnd.structural else ''}"
        rejected = f", {rnd.rejected_replies} rejected" if rnd.rejected_replies else ""
        print(f"{label}: {state(b)}; checks passed {b.checks_passed}/{b.checks_total}; "
              f"{b.samples_passed}/{b.samples} samples passed; {rnd.qwen_calls} Qwen call"
              f"{'s' if rnd.qwen_calls != 1 else ''}{rejected}; actions {', '.join(rnd.allowed_actions)}")
        if rnd.error:
            print(f"  {rnd.error}")
        if rnd.collision_report:
            print(f"  where it collides: {rnd.collision_report}")
        if rnd.seat_note:
            print(f"  seat: {rnd.seat_note}")
        if rnd.summary:
            print(f"  recommender: {rnd.summary}")
        for fix in rnd.fixes:
            print(fix_line(fix))
        if rnd.applied:
            print(f"  applied: {rnd.applied.verdict} {fix_line(rnd.applied).split('] ', 1)[1].split(' | ')[0]}")
    good = sum(f.verdict in ("proven_fix", "improves") for r in result.rounds for f in r.fixes)
    total = sum(len(r.fixes) for r in result.rounds)
    by = {s: sum(f.source == s for r in result.rounds for f in r.fixes) for s in ("pose", "seat", "bridge", "sweep", "qwen")}
    print(f"\nchain: {result.chain}")
    print(f"stopped: {result.stopped}; {good} of {total} fixes proven_fix or improves over {len(result.rounds)} "
          f"round{'s' if len(result.rounds) != 1 else ''} ({by['pose']} from the pose, {by['seat']} from the seat, {by['bridge']} from the bridge, "
          f"{by['sweep']} from the sweep, "
          f"{by['qwen']} from qwen); "
          f"{result.wasted_fixes} wasted fixes; {result.seconds:.1f} s; "
          f"{result.qwen_calls} Qwen call{'s' if result.qwen_calls != 1 else ''}")

    out = ROOT / "artifacts" / "review" / f"{Path(args.template).stem}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result.model_dump_json(indent=1), encoding="utf-8")
    print(f"saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
