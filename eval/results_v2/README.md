# Old vs new fix loop (GX10, 2026-10-11)

- What ran: L1N1 (the fix loop as it was) and L1n1v2 (with the new repair steps), loop off vs on in each; RESULTS.md, summary.csv and failures.csv were made on the GX10 from runs.jsonl.
- Rows: 24 in runs.jsonl (6 per condition), all at commit 2a6dd2e, so both loops ran the same code apart from their flags.
- n = 1 designer per run, tasks 01_zenscreen_stand, 04_gx10_vertical, 06_gx10_tray x seeds 0-1, budget 240 s, k = 64 sweep samples.
- Flags: L1N1 loop_off max_iters 1 and loop_on max_iters 4, with no_set_param, sweep_fixes, seat_fix and collision_report all off; L1n1v2 the same max_iters with all four on.
- ZenScreen rows use the placeholder twin (360x225x10), not the measured MB169CK.
- The rows count patch outcomes (kept / no_gain / bad_patch) but not which step (seat, sweep or Qwen) made each kept fix; runs from 93cef08 on save every template.
