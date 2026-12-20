# Caliper results

Generated 2026-10-11T01:58:25 by eval/summarize.py at commit 2a6dd2e, from eval/results_v2/runs.jsonl (24 rows). Intervals are 95% bootstrap intervals over tasks (eval/metrics.py). Regenerate rather than edit.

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

12 rows over 3 tasks (01_zenscreen_stand, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: 2a6dd2e (12 rows).

| condition | n | max_iters | k | budget_s | no_set_param | sweep_fixes | seat_fix | collision_report |
|---|---|---|---|---|---|---|---|---|
| loop_off | 1 | 1 | 64 | 240.0 | true | true | true | true |
| loop_on | 1 | 4 | 64 | 240.0 | true | true | true | true |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| loop_off | solved_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_off | solved_in_budget_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_off | time_to_first_pass_s | 7.0 | [7.0, 7.0] | 3 | 1 |
| loop_off | pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_off | lineage_pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | solved_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | solved_in_budget_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | time_to_first_pass_s | 6.8 | [6.8, 6.8] | 3 | 1 |
| loop_on | pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | pass_rate_iter_1 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_1 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | pass_rate_iter_2 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_2 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | pass_rate_iter_3 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_3 | 16.7% | [0.0%, 50.0%] | 3 | 6 |

First failing check of each unsolved run:

- loop_off: collision 1, orientation 1, retained 1, supported 1, valid_solid 1
- loop_on: supported 2, orientation 1, retained 1, valid_solid 1

## L1N1



12 rows over 3 tasks (01_zenscreen_stand, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: 2a6dd2e (12 rows).

| condition | n | max_iters | k | budget_s | no_set_param | sweep_fixes | seat_fix | collision_report |
|---|---|---|---|---|---|---|---|---|
| loop_off | 1 | 1 | 64 | 240.0 | false | false | false | false |
| loop_on | 1 | 4 | 64 | 240.0 | false | false | false | false |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| loop_off | solved_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_off | solved_in_budget_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_off | time_to_first_pass_s | 6.8 | [6.8, 6.8] | 3 | 1 |
| loop_off | pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_off | lineage_pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | solved_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | solved_in_budget_rate | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | time_to_first_pass_s | 6.8 | [6.8, 6.8] | 3 | 1 |
| loop_on | pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_0 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | pass_rate_iter_1 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_1 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | pass_rate_iter_2 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_2 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | pass_rate_iter_3 | 16.7% | [0.0%, 50.0%] | 3 | 6 |
| loop_on | lineage_pass_rate_iter_3 | 16.7% | [0.0%, 50.0%] | 3 | 6 |

First failing check of each unsolved run:

- loop_off: collision 1, orientation 1, retained 1, supported 1, valid_solid 1
- loop_on: collision 1, orientation 1, retained 1, supported 1, valid_solid 1

## L1 at ? s, no seeds yet, before the device_pose prompt fix

An earlier L1 run from the ~/caliper-eval checkout, made before the designer prompt's device_pose fix. From runs_l1_240s_before_fix.jsonl.

Not copied in yet.

## Loop smoke tests (scripts/loop_stats.py)

Single smoke runs of the loop on one task, with no intervals: for checking the loop, not for claims.

None saved.

