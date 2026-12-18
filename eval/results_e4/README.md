# E4: GPU and CPU work overlapped vs in turns (GX10, 2026-10-11)

- What ran: experiment E4 from eval/run_eval.py, overlap_on (how every run works) vs overlap_off (every design written before the first check), first templates only; the two conditions swap order from one task/seed pair to the next.
- Rows: 24 in runs.jsonl (overlap_off 12, overlap_on 12), all at commit b3a773a; started 05:52:28 to 06:32:39, one run at a time under ~/qwen.lock.
- Setup: n = 8 designers, max_iters 1, k = 64 sweep samples, budget 300 s; tasks 01_zenscreen_stand, 03_gx10_corner, 04_gx10_vertical, 06_gx10_tray x seeds 0-2.
- telemetry.jsonl: one record per run (24), the chip sampled every 0.5 s (4013 samples) plus the run's events; the busy shares in the rows come from it. The run's own log was not saved; early on it showed two "llama-server /slots unreachable, tok/s reads 0" warnings, so a few samples may read the GPU as idle when it wasn't.
- ZenScreen rows: 6 of 24; their twin at b3a773a: ASUS ZenScreen MB169CK (spec size; USB-C position estimated, not measured), 360 x 12 x 226 mm.
- One run shared the CPU with another job: E5's reference-shape step (40 expert scripts in the sandbox, outside the lock, about 06:16:23 to 06:17:35) ran during overlap_off 04_gx10_vertical seed 1 (started 06:16:29, 71 s). Neither condition found a passing design for that pair, so it is not in the time-to-first-pass gap; it does count in the whole-run comparison. E5's Qwen calls started at 06:40:26, after E4's last run.
- The tables and the two E4 sentences are in eval/results_final/ (RESULTS.md, CLAIMS.md), built by eval/build_final.py.
