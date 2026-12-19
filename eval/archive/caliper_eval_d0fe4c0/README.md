# Archived rows from ~/caliper-eval (not used in results)

`runs.jsonl` is a copy of `~/caliper-eval/eval/results/runs.jsonl` on the GX10, taken on 2026-10-11 so the rows are in git before the GX10 goes back. It is kept for the record only. `eval/build_final.py` reads `eval/results_*/` folders, not `eval/archive/`, so nothing in `eval/results_final/` comes from this file. Don't quote numbers from it.

- 96 rows: L1, L1v2, L1N1 and L1n1v2, each with loop_off and loop_on, 12 rows per condition.
- All 6 fit tasks x seeds 0 and 1, 240 s budget, k = 64. The runs started between 20:12 on Oct 10 and 02:22 on Oct 11 (GX10 clock).
- L1N1, L1n1v2 and L1v2 (72 rows) ran at commit d0fe4c0. That is before 2a6dd2e's support-face fix ("checks: support face follows the device pose"), so rotated devices were judged with the old rule.
- L1 (24 rows) is stamped commit 95fbe08, also before that fix. These 24 rows are the same rows as `eval/results_l1/runs.jsonl`.
- ZenScreen rows used the placeholder twin ("ASUS ZenScreen 15.6in PLACEHOLDER (round numbers, not measured)").
- L1N1 and L1n1v2 were run again at 2a6dd2e, after the fix. Those rows are in `eval/results_v2/` and are the ones `eval/results_final/` uses.
