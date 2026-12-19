# Caliper results

Generated 2026-10-11T01:19:13 by eval/summarize.py at commit 2a6dd2e, from eval/results/runs.jsonl (74 rows). Intervals are 95% bootstrap intervals over tasks (eval/metrics.py). Regenerate rather than edit.

## E1

Grammar + schema-enforced decoding vs free-form CadQuery code: same model, same task text, one design each.

24 rows over 4 tasks (01_zenscreen_stand, 03_gx10_corner, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: not recorded (24 rows).

| condition | model | concurrency | checks |
|---|---|---|---|
| grammar | qwen3.6 | 4 | all, defaults + 64 sweep samples |
| freeform | qwen3.6 | 4 | all that don't need params, on the one design (no sweep) / valid_solid, bed_fit, collision |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| grammar | solved_rate | 8.3% | [0.0%, 25.0%] | 4 | 12 |
| grammar | valid_solid_rate | 58.3% | [16.7%, 91.7%] | 4 | 12 |
| grammar | basic_ok_rate | 33.3% | [0.0%, 75.0%] | 4 | 12 |
| grammar | tokens_per_design | 1,020.9 | [944.5, 1,126.9] | 4 | 12 |
| grammar | seconds_per_design | 102.7 | [92.7, 112.7] | 4 | 12 |
| freeform | solved_rate | 8.3% | [0.0%, 25.0%] | 4 | 12 |
| freeform | valid_solid_rate | 33.3% | [0.0%, 75.0%] | 4 | 12 |
| freeform | basic_ok_rate | 33.3% | [0.0%, 75.0%] | 4 | 12 |
| freeform | tokens_per_design | 4,192.5 | [2,227.8, 5,591.6] | 4 | 12 |
| freeform | seconds_per_design | 472.0 | [268.4, 615.3] | 4 | 12 |

First failing check of each unsolved run:

- grammar: unsupported 5, collision 3, compile 3
- freeform: compile 5, schema_retry 3, unsupported 3

## L1

The fix loop on vs off: the same designers, either repairing their designs or stopping at the first template.

16 rows over 4 tasks (01_zenscreen_stand, 03_gx10_corner, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: 27bd55d (16 rows).

| condition | n | max_iters | k | budget_s |
|---|---|---|---|---|
| loop_off | 4 | 1 | 64 | 300.0 |
| loop_on | 4 | 4 | 64 | 300.0 |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| loop_off | solved_rate | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_off | solved_in_budget_rate | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_off | time_to_first_pass_s | 45.5 | [41.3, 49.2] | 4 | 6 |
| loop_off | pass_rate_iter_0 | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_off | lineage_pass_rate_iter_0 | 25.0% | [9.4%, 37.5%] | 4 | 32 |
| loop_on | solved_rate | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_on | solved_in_budget_rate | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_on | time_to_first_pass_s | 54.0 | [40.7, 66.5] | 4 | 6 |
| loop_on | pass_rate_iter_0 | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_on | lineage_pass_rate_iter_0 | 25.0% | [9.4%, 37.5%] | 4 | 32 |
| loop_on | pass_rate_iter_1 | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_on | lineage_pass_rate_iter_1 | 25.0% | [9.4%, 37.5%] | 4 | 32 |
| loop_on | pass_rate_iter_2 | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_on | lineage_pass_rate_iter_2 | 28.1% | [9.4%, 43.8%] | 4 | 32 |
| loop_on | pass_rate_iter_3 | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| loop_on | lineage_pass_rate_iter_3 | 31.2% | [12.5%, 50.0%] | 4 | 32 |

First failing check of each unsolved run:

- loop_off: orientation 2
- loop_on: orientation 2

## E2

Template only (its default params) vs template + parameter sweep.

16 rows over 4 tasks (01_zenscreen_stand, 03_gx10_corner, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: dee2387 (8 rows), 27bd55d (8 rows).

| condition | n | max_iters | k | budget_s |
|---|---|---|---|---|
| sweep_off | 4 | 1 | 0 | 300.0 |
| sweep_on | 4 | 1 | 64 | 300.0 |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| sweep_off | solved_rate | 37.5% | [12.5%, 50.0%] | 4 | 8 |
| sweep_off | solved_in_budget_rate | 37.5% | [12.5%, 50.0%] | 4 | 8 |
| sweep_off | time_to_first_pass_s | 40.1 | [31.5, 44.6] | 4 | 3 |
| sweep_on | solved_rate | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| sweep_on | solved_in_budget_rate | 75.0% | [25.0%, 100.0%] | 4 | 8 |
| sweep_on | time_to_first_pass_s | 45.5 | [41.3, 49.2] | 4 | 6 |

First failing check of each unsolved run:

- sweep_off: orientation 2, retained 1, supported 1, valid_solid 1
- sweep_on: orientation 2

## E3

How many designers run in parallel, under the same time budget.

18 rows over 3 tasks (01_zenscreen_stand, 04_gx10_vertical, 06_gx10_tray).
Commit of the rows: dee2387 (12 rows), 27bd55d (6 rows).

| condition | n | max_iters | k | budget_s |
|---|---|---|---|---|
| n1 | 1 | 4 | 64 | 300.0 |
| n4 | 4 | 4 | 64 | 300.0 |
| n16 | 16 | 4 | 64 | 300.0 |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| n1 | solved_rate | 33.3% | [0.0%, 50.0%] | 3 | 6 |
| n1 | solved_in_budget_rate | 33.3% | [0.0%, 50.0%] | 3 | 6 |
| n1 | time_to_first_pass_s | 8.3 | [7.8, 8.8] | 3 | 2 |
| n4 | solved_rate | 66.7% | [0.0%, 100.0%] | 3 | 6 |
| n4 | solved_in_budget_rate | 66.7% | [0.0%, 100.0%] | 3 | 6 |
| n4 | time_to_first_pass_s | 60.7 | [54.8, 66.5] | 3 | 4 |
| n16 | solved_rate | 66.7% | [0.0%, 100.0%] | 3 | 6 |
| n16 | solved_in_budget_rate | 66.7% | [0.0%, 100.0%] | 3 | 6 |
| n16 | time_to_first_pass_s | 53.4 | [50.4, 56.4] | 3 | 4 |

First failing check of each unsolved run:

- n1: collision 2, orientation 1, valid_solid 1
- n4: orientation 2
- n16: orientation 2

## L1v2

L1 with the new repair steps: seat the device, the sweep's own range fixes, no set_param, collision report.

Not run yet.

## L1n1v2

L1v2 with one designer, so the loop can't hide behind other first templates.

Not run yet.

## L1 at 240 s, seeds 0,1, before the device_pose prompt fix

An earlier L1 run from the ~/caliper-eval checkout, made before the designer prompt's device_pose fix. From runs_l1_240s_before_fix.jsonl.

24 rows over 6 tasks (01_zenscreen_stand, 02_zenscreen_clip, 03_gx10_corner, 04_gx10_vertical, 05_gx10_mount, 06_gx10_tray).
Commit of the rows: 95fbe08 (24 rows).

| condition | n | max_iters | k | budget_s |
|---|---|---|---|---|
| loop_off | 4 | 1 | 64 | 240.0 |
| loop_on | 4 | 4 | 64 | 240.0 |

| condition | metric | value | 95% CI | tasks | runs |
|---|---|---|---|---|---|
| loop_off | solved_rate | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_off | solved_in_budget_rate | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_off | time_to_first_pass_s | 54.1 | [40.5, 84.4] | 6 | 8 |
| loop_off | pass_rate_iter_0 | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_off | lineage_pass_rate_iter_0 | 29.2% | [12.5%, 50.0%] | 6 | 48 |
| loop_on | solved_rate | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_on | solved_in_budget_rate | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_on | time_to_first_pass_s | 51.8 | [37.0, 75.8] | 6 | 8 |
| loop_on | pass_rate_iter_0 | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_on | lineage_pass_rate_iter_0 | 27.1% | [12.5%, 43.8%] | 6 | 48 |
| loop_on | pass_rate_iter_1 | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_on | lineage_pass_rate_iter_1 | 27.1% | [12.5%, 43.8%] | 6 | 48 |
| loop_on | pass_rate_iter_2 | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_on | lineage_pass_rate_iter_2 | 29.2% | [12.5%, 45.8%] | 6 | 48 |
| loop_on | pass_rate_iter_3 | 66.7% | [33.3%, 91.7%] | 6 | 12 |
| loop_on | lineage_pass_rate_iter_3 | 31.2% | [14.6%, 47.9%] | 6 | 48 |

First failing check of each unsolved run:

- loop_off: supported 2, orientation 1, printable 1
- loop_on: orientation 2, supported 2

## Loop smoke tests (scripts/loop_stats.py)

Single smoke runs of the loop on one task, with no intervals: for checking the loop, not for claims.

| file | when | task | runs | n | iters | budget s | lineages | passed | at first template | after repair | mean s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| loop_stats.json | 2026-10-10 20:04:35 | 01_zenscreen_stand | 3 | 8 | 3 | 300 | 24 | 8 | 8 | 0 | 228.6 |
| loop_stats_before_retained.json | 2026-10-10 19:40:25 | 01_zenscreen_stand | 3 | 8 | 3 | 300 | 24 | 9 | 9 | 0 | 307.0 |
| loop_stats_iters5.json | 2026-10-10 19:52:30 | 01_zenscreen_stand | 1 | 8 | 5 | 600.0 | 8 | 2 | 0 | 2 | 455.2 |

