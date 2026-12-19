# eval/results_final

One generated results package (built at commit 3c2ab56). Rebuild it with `python eval/build_final.py` from a clean checkout; don't edit these files by hand. The overlap samples come from the GX10's live run logs: re-extract them with `python eval/overlap.py --logs ~/caliper-api/artifacts/runs --db ~/caliper-api/caliper.db` there.

| file | what it is |
|---|---|
| CLAIMS.md | the sentences the pitch and Devpost may use, each with its number, n, interval and source |
| RESULTS.md | every experiment's tables, with n, 95% intervals, commits, twin notes and sources |
| SUMMARY.md | one page for judges: one line per experiment, then what didn't work and the limits |
| failures.csv | first failing checks by experiment and condition |
| fig_e1_grammar.png | figure, copied from its result folder |
| fig_e2_sweep.png | figure, copied from its result folder |
| fig_e3_parallel.png | figure, copied from its result folder |
| fig_e4_overlap.png | figure, copied from its result folder |
| fig_e5_cadprompt.png | figure, copied from its result folder |
| fig_headline.png | figure, copied from its result folder |
| fig_loop_by_iteration.png | figure, copied from its result folder |
| fig_loop_v1_v2.png | figure, copied from its result folder |
| fig_loop_v4.png | figure, copied from its result folder |
| overlap.csv | GPU/CPU overlap per live run |
| overlap_samples.jsonl | the telemetry samples overlap.csv is computed from (extracted on the GX10) |
| summary.csv | eval/metrics.py's summary over every experiment's rows (the Results tab shows it as a table) |
| README.md | this file |
