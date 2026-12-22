# Caliper: Q&A

Three minutes of questions after the pitch. Every answer in the table is under 30 words. Learn all of them before Q&A. `docs/PITCH.md` points here, so this is the only copy.

An answer with a number names the bullet in `eval/results_final/CLAIMS.md` it came from and takes its numbers from nowhere else. Say "suggests" or "in our tests", never "proves": each experiment has only a few fit tasks.

| Question | Answer | CLAIMS.md bullet |
|---|---|---|
| How is this different from text-to-CAD tools? | They generate one shape and hope. We search many, tune dimensions with a sweep, and check fit with exact geometry against a twin of the device. All locally. | no number |
| How is this different from CADCodeVerify? | They fix free-form code from pictures, one attempt at a time. We constrain output to a CAD grammar, sweep dimensions, check with measurements, and run designers in parallel. | no number |
| Can the model write a broken design? | Its JSON always follows our CAD grammar: llama-server enforces the schema, and we never run model code. Designs can still fail: 58% of grammar designs built a valid solid. | Grammar vs free-form code (E1), validity |
| Is it safe to run AI-generated CAD? | The main path never runs model code: designs go through our grammar compiler. The free-form comparison ran in a sandbox with no network, a timeout and a memory limit. | no number |
| Why doesn't the AI pick the dimensions? | Models are good at ideas and bad at exact numbers. The AI picks the shape and ranges; a sweep picks the numbers. That doubled solved runs, 3/8 to 6/8. | Sweep (E2) |
| Did the grammar help? | On cost, yes: 1,021 tokens per design against 4,193 for free-form code. On validity it suggests so, 58% against 33%, but the intervals overlap. | Grammar vs free-form code (E1), cost and validity |
| How do you know it fits? | OpenCascade checks every sample against the device twin: collision, clearance, support, tilt, open ports, stability, bed size, overhangs. The answer is only as good as the twin's measurements. | no number |
| Is the ZenScreen twin measured? | No. It is spec size; USB-C position estimated. Nobody measured the screen, so the print note says to check the port before printing. | no number |
| Why does it need the GX10? | Privacy: the model listens only on this box. One chip does both jobs at once: overlapped, the first passing design came after 71 s; in turns, 108 s. | Overlapped vs in turns (E4), first result |
| Does overlapping make a run faster? | The first passing design comes sooner: 71 s against 108 s. The whole run does not: every first design was checked after 99 s overlapped, 105 s in turns. | Overlapped vs in turns (E4), first result and whole run |
| Does anything leave the box? | The design work doesn't: every design is written and checked here. The public page isn't connected to this box now. Voice, when used, sends what is spoken to ElevenLabs. | no number |
| Can I try it myself? | Here, on this GX10's own page. caliper-olive.vercel.app is the same UI; it isn't connected to this box now, so it plays a replay of a real recorded run. | no number |
| Who answers on the phone call? | Qwen, on the GX10. ElevenLabs turns the caller's speech into text, sends it to the GX10 with a secret token, and speaks Qwen's answer. No cloud model writes it. | no number |
| Why not just one designer? | In our tests 4 designers solved 67% of runs against 33% for one; 16 gave no further gain. That is 3 tasks, so it suggests. | Parallel designers (E3) |
| Why Qwen and not Nemotron? | Qwen3.6-35B-A3B in llama-server gave us an enforced JSON schema with thinking off, parallel slots, and vision, so the recommender can look at a render of the design. | no number |
| Did you test on a public benchmark? | Yes: 39 CADPrompt prompts, no device. 25 grammar designs and 14 free-form ones were one closed solid. It is our own setup, so not comparable with published numbers. | Public benchmark, no device (E5), valid solids |
| What failed? | Our first repair loop, which only asked Qwen for patches: 6/8 runs solved with it, 6/8 without. That is why exact fixes now run before Qwen. | Fix loop (L1) |
| Did the repair loop help in the end? | The first one didn't: 6/8 with it, 6/8 without. With exact fixes first it did: 11/12 runs solved with the loop, 6/12 without, with 4 designers. | Fix loop (L1); Fix loop v4, 4 designers (L5) |
| Is it the AI or the exact fixes that repair designs? | Mostly the exact fixes. With 4 designers the loop kept 39 patches from exact fixes and 9 from Qwen. With one designer, 12 and 2. | Fix loop v4, 4 designers (L5); Fix loop v4, 1 designer (L5) |
| What is review mode for? | A design that already exists. It proves every fix and gives each a verdict. Exact fixes alone turned 8 of 59 failing AI designs into passing ones. | Review mode (R1v3) |
| Does Qwen add anything to review mode? | A little. On 36 designs the exact fixes left failing, adding Qwen fixed 4, with 100 Qwen calls. That batch stopped early, so it is partial. | Review mode + Qwen (R1qwen) |
| What happens when I press Stop? | The run's designers stop, and the designs that already passed are kept. We send llama-server no stop, so Qwen may finish its in-flight requests for a few seconds. | no number |
| Can I print the part? | Yes, as STL and 3MF with print checks: one closed body, fits the bed, sits flat, no supports. Check the USB-C port first: its position is estimated. | no number |
| Can it do any device? | A device from the library, sizes you give in the request, or your own STEP, STL, 3MF or OBJ file. A part can also fit no device at all. | no number |
| What would you do with more time? | More devices and fit tasks to narrow the intervals, photo-to-twin, assemblies that must mate, and tree search, which we never built. | no number |
| How do you know the numbers are real? | Code generates them from logged runs: one row per run, then CLAIMS.md with n, 95% intervals and sources. We regenerate it; nobody edits it. | CLAIMS.md header |

## If they push on a number

- Intervals are 95% bootstrap intervals over tasks. With so few tasks they are wide. Say so first.
- "So the loop never fixed anything?" The first loop didn't: it only asked Qwen, and it added no solved runs (Fix loop (L1)). The loop with exact fixes did. With 1 designer it repaired 6 of 10 failing first designs and solved 8/12 runs against 2/12 with the loop off (Fix loop v4, 1 designer (L5)). With 4 designers it repaired 13 of 38 and solved 11/12 against 6/12 (Fix loop v4, 4 designers (L5)).
- "Is 11 of 12 against 6 of 12 significant?" It is 12 runs over 6 tasks per condition, and the two intervals are in CLAIMS.md. Say "this suggests", as CLAIMS.md does.
- In the experiments and the review batches, every ZenScreen row except L5's and E4's used a placeholder twin (round numbers, not measured). L5 and E4 used the twin now in the repo: spec size; USB-C position estimated. E5 has no device. `eval/results_final/RESULTS.md` names the twin in each section.
- The live-run overlap number (in 7 live runs the GPU was generating 99% of the time the cores were checking; GPU/CPU overlap (live runs)) comes from live demo and test runs, not a controlled experiment. E4 is the controlled one.
- "So overlapping makes it faster?" Only to the first passing design: 37 s sooner on average in the 9 task and seed pairs where both found one. The whole run took about the same: 99 s against 105 s, and that interval includes zero (both E4 lines). Never say a run finishes sooner.
- "How close are the benchmark shapes?" The median Chamfer distance to the benchmark's own part was 0.026 for grammar designs and 0.013 for free-form ones, lower is closer. The intervals overlap, so neither mode is shown to be closer (Public benchmark, no device (E5), closeness).
- "How do you compare with CADCodeVerify?" We don't. E5 uses a subset of its prompts, a different model, one attempt each and our own scoring, and nobody else's method was run in it.
- The full tables, commits and sources are in `eval/results_final/RESULTS.md`.

## The recorded run

These are not from CLAIMS.md. They are one live run on the GX10, `run_6d631895`, and not an experiment. Say so when you quote them.

- "How long does a run take?" In the recorded run the first passing design came at 73.5 s and the run took 186.7 s, with 8 designers; 2 of them passed (`docs/demo/first_green.txt`).
- "How fast is the model on the GX10?" In the recorded run llama-server gave 62 tokens a second while generating, counted over every request at once, and 80 at the peak (`docs/demo/first_green.txt`).
- "How heavy is the part?" The recorded run's lightest winner is 165.0 g of PLA printed solid. It passed the print checks, and PrusaSlicer estimates 3h 0m 50s and 43.57 g at 15% infill (`docs/print/mb169ck_stand/print_report.json`).
