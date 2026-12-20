# Caliper results

Generated 2026-10-11T03:31:39 by eval/summarize.py at commit 97996fa-dirty, from eval/results_v4/runs.jsonl (6 rows). Intervals are 95% bootstrap intervals over tasks (eval/metrics.py). Regenerate rather than edit.

## E1

Grammar + schema-enforced decoding vs free-form CadQuery code: same model, same task text, one design each.

Not run yet.

## L1

The fix loop on vs off: the same designers, either repairing their designs or stopping at the first template.

Not run yet.

## E2

Template only (its default params) vs template + parameter sweep.

Not run yet.

## E3

How many designers run in parallel, under the same time budget.

Not run yet.

## L1v2

L1 with the new repair steps: seat the device, the sweep's own range fixes, no set_param, collision report.

Not run yet.

## L1n1v2

L1v2 with one designer, so the loop can't hide behind other first templates.

Not run yet.

## L1n1v3

One designer, loop on, with everything: seat, bridge, sweep fixes, no set_param, collision report, and a structural-only iteration before a lineage gives up.

Not run yet.

## L1n1v4

L1n1v3 with the pose fix: on an orientation failure the device is turned to the asked tilt and seated before anything else is tried.

6 rows over 3 tasks (01_zenscreen_stand, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: 97996fa (6 rows).

| condition | n | max_iters | k | budget_s | no_set_param | sweep_fixes | seat_fix | collision_report | bridge_fix | escalate | pose_fix |
|---|---|---|---|---|---|---|---|---|---|---|---|
| loop_on | 1 | 4 | 64 | 240.0 | true | true | true | true | true | true | true |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| loop_on | solved_rate | 100.0% | [100.0%, 100.0%] | 3 | 6 |
| loop_on | solved_in_budget_rate | 100.0% | [100.0%, 100.0%] | 3 | 6 |
| loop_on | time_to_first_pass_s | 14.8 | [13.1, 17.0] | 3 | 6 |

## L1 at ? s, no seeds yet, before the device_pose prompt fix

An earlier L1 run from the ~/caliper-eval checkout, made before the designer prompt's device_pose fix. From runs_l1_240s_before_fix.jsonl.

Not copied in yet.

## Loop smoke tests (scripts/loop_stats.py)

Single smoke runs of the loop on one task, with no intervals: for checking the loop, not for claims.

None saved.

