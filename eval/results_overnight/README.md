# Overnight eval results (GX10, 2026-10-10 to 10-11)

- What ran: E1 (grammar vs free-form), L1 (fix loop off/on), E2 (sweep off/on), E3 (1/4/16 designers); RESULTS.md has the tables, copied from ~/caliper/eval/results/.
- Rows: 74 in runs.jsonl (E1 24, L1 16, E2 16, E3 18); E3 n4 and E2 sweep_on rows are copies of L1 rows (--reuse).
- Commits: 27bd55d for L1 and the copied rows, dee2387 for E3/E2's own runs; E1 rows record none (E1 ran at 2c12bfe, its free-form rows re-checked at ff52d00).
- L1/E2/E3: budget 300 s, seeds 0-1, tasks 01, 03, 04, 06 (E3 without 03_gx10_corner); E1: seeds 0-2, tasks 01, 03, 04, 06, no time budget.
- ZenScreen twin was the placeholder (360x225x10); real device is MB169CK 360x226x12.
- Rows predate 2a6dd2e (support face follows pose); 04_gx10_vertical was judged with the old rule.
