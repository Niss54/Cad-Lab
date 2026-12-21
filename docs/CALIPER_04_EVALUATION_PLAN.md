# Caliper — Evaluation Plan

Our evidence that design-as-search on the GX10 works. Every claim in the pitch comes from here.

---

## 1. Questions we answer

1. Does the CAD grammar make designs valid more often, and cheaper, than free-form CadQuery code?
2. Does "AI picks shape, math picks numbers" (template + sweep) produce more parts that fit than templates alone?
3. Do more parallel designers find valid designs more often and faster, and how much does each extra designer cost on this box?
4. Does overlapping GPU generation with CPU checking reduce time to a valid design?
5. How does a local model with our method do on a public CAD-generation benchmark?
6. (If built) Does tree search reduce tokens per valid design?

## 2. Task sets

### 2.1 Fit tasks (our own, 10 tasks)
Each is a request + device twin + constraint sheet, frozen in `eval/fit_tasks/*.json`:

| # | Device | Part |
|---|---|---|
| 1 | ZenScreen | Desk stand at 70°, USB-C open |
| 2 | ZenScreen | Clip that holds a cable along the back edge |
| 3 | GX10 | Stacking corner bracket |
| 4 | GX10 | Vertical stand |
| 5 | GX10 | Wall/under-desk mount |
| 6 | Phone (measured) | Desk stand at 65°, charging port open |
| 7 | Webcam (measured) | Mount that clips onto the ZenScreen's top edge |
| 8 | USB hub (measured) | Under-desk holder, all ports open |
| 9 | Small board (measured, e.g. a dev board on the team) | Enclosure with port cutouts |
| 10 | Any device | Simple tray/cradle (easy control task) |

### 2.2 CADPrompt subset (public benchmark)
From the ICLR 2025 CADCodeVerify paper: 200 text prompts with expert-annotated CadQuery code. Use a fixed random subset of 40–50 prompts (seed saved). No device fit here; it measures raw shape generation.

## 3. Experiments

All runs log: valid/passed flags, time, tokens, GPU utilization, CPU checks/sec. Repeat each fit-task condition **3 times** (different seeds) because there are only 10 tasks.

| Id | Comparison | Metric | Data |
|---|---|---|---|
| **E1** | Grammar + constrained decoding vs. free-form CadQuery code (same model, same prompts) | % valid solids; tokens per design; seconds per design | Fit tasks + CADPrompt subset |
| **E2** | Template only (default params) vs. template + sweep | % tasks with a design passing all checks; which checks fail most | Fit tasks |
| **E3** | N = 1, 4, 16, 32 parallel designers, fixed 90 s budget | % tasks solved; time to first passing design; aggregate tokens/sec and per-designer tokens/sec | Fit tasks |
| **E4** | GPU/CPU overlapped vs. sequential (generate all, then check all) | Time to first passing design; GPU and CPU utilization timelines | Fit tasks, N = 16 |
| **E5** | Our pipeline on CADPrompt | Compile/valid rate; point-cloud (Chamfer) distance to the expert model after normalizing position and scale | CADPrompt subset |
| **E6** (stretch) | Tree search vs. flat sampling | Tokens and seconds per passing design | Fit tasks |
| **E7** (stretch) | Numeric repair feedback vs. "it failed, try again" | Passing designs per repair round | Fit tasks |

E3 also gives the **hardware story chart**: per-designer tokens/sec barely drops from N=1 to N=16 while aggregate tokens/sec multiplies. If it drops more than expected, that's a finding. Qwen3.6-35B-A3B is a mixture-of-experts model, so more parallel requests can touch more of the model per step. Report it either way.

## 4. Statistics

- Report means with **95% bootstrap confidence intervals** (resampling tasks; 10,000 resamples).
- Paired comparisons where possible (same tasks and seeds across conditions).
- With only 10 fit tasks, say "suggests" not "proves." Don't cherry-pick tasks or runs; errors count as failures.
- For E5, compare to the paper's published numbers **only with a note on every setup difference** (different model, our grammar, our subset). Never claim to beat a specific system unless the setup matches.

## 5. Failure taxonomy

Tag every failed design with its first failing check:
- `compile` · `bed` · `collision` · `clearance` · `unsupported` · `port_blocked` · `unstable` · `overhang`

Plus generation failures:
- `schema_retry` · `timeout`

Chart the counts per condition. The top failure types become "what we learned."

## 6. Outputs

```
eval/results/
  runs.jsonl            one line per (experiment, task, condition, seed)
  summary.csv           per experiment and condition: means and CIs
  failures.csv          counts by failure tag
  fig_e1_grammar.png    valid rate + tokens per design
  fig_e2_sweep.png      fit-pass rate, template vs. template+sweep
  fig_e3_parallel.png   solved % and time-to-first-pass vs. N, with tokens/sec underneath
  fig_e4_overlap.png    utilization timelines
  fig_e5_cadprompt.png  valid rate + distance
```

The UI's Results tab reads `summary.csv` (served as JSON).

## 7. Runtime plan

- E1–E4 are queued Saturday 7:30 PM and run unattended on the GX10 while the team builds.
- Export `eval/results/` to a laptop before 10 PM.
- E5 (CADPrompt) and any stretch experiments run Sunday 9:30–11:00.
- Keep per-sample geometry timeouts strict so one bad solid can't stall a batch.
