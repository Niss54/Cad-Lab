# Caliper: the long write-up

The short text for the Devpost form is `docs/DEVPOST.md`, and `docs/SUBMIT.md` says which field each part goes in. This is the longer version: how each part is built, the architecture, what did not work and the limits.

This file holds no result numbers of its own. Every measured number is in `eval/results_final/`, and the README's Results section copies `CLAIMS.md` word for word, so this file cannot fall out of step with them.

## 1. Inspiration

Designing a mount, stand or enclosure for a specific device is slow CAD work. The dimensions, port positions and clearances all have to be right, or the printed part doesn't fit and you print again.

AI CAD tools draw a shape from a prompt, and nothing checks that the shape fits your device. And if the device isn't released yet, its dimensions are a trade secret that can't go to a cloud AI.

## 2. What it does

- You pick a device twin and type a request, for example "A desk stand that holds this screen at 70 degrees, keeps the USB-C port open, and prints without supports".
- Several AI designers run in parallel on the GX10's GPU. Each one writes a parametric design in a JSON CAD grammar.
- The Arm cores sweep each design's dimensions and check every sample with exact geometry against the twin: collision, clearance, support, tilt, open ports, stability, bed size, overhangs.
- A strip of tiles shows each designer's status and which check its design fails. A design that passes opens in the 3D viewer, where the twin and the port keep-outs can be switched on.
- When nothing passes, the loop tries fixes: exact ones first, then Qwen's. The Suggestions section lists every fix tried on a design, who proposed it and what came of it.
- A live run can be stopped, or replaced by a new request.
- A request doesn't have to name a library device. One spec call reads it and decides what the part fits: a library device, a device whose sizes the text gives, or no device at all. A missing size comes back as one question.
- A STEP, STL, 3MF or OBJ file can be brought in as the device to fit, as a part to review, or just to look at.
- The public page, https://caliper-olive.vercel.app, is a window into the GX10 with no login. When it can't reach the GX10 it shows a replay of a real run; it is not connected to the GX10 during judging, so that is what it shows.
- Caliper Voice (ElevenLabs) is optional and off by default: speak a request, hear verified results, get a phone call when a run is done.
- Recent runs can be reopened, each checked design has downloads (check report, design file, dimensions), and a live log says in plain sentences what each designer is doing.
- A passing design gets print checks and downloads as an STL and a 3MF.
- Review mode takes a design that already exists, tries the same fixes, and gives each one a verdict from the checker: Proven fix, Improves, No gain or Bad patch.

The README has a section on each of these: Suggestions, Stop and replace, New design, recent runs and downloads, Any prompt, Bring your own CAD, Caliper Voice (ElevenLabs), Print-ready output and Review mode.

## 3. How we built it

- **CAD grammar with an enforced schema.** A designer writes a DesignTemplate: named parameters with ranges, and a list of operations such as box, cylinder, polygon_extrude, hole, union, cut, fillet, shell, translate and rotate. llama-server enforces the JSON schema while it decodes. Our compiler turns the JSON into CadQuery solids. The main path never runs model-written code.
- **Parallel designers.** The designers share llama-server's parallel slots. Each gets its own strategy hint and temperature, and they share a prompt prefix that a warm-up loads into the cache.
- **Parameter sweep on the Arm cores.** Each design is checked at its default parameters and at 64 more samples, in a pool of worker processes.
- **Exact checks.** CadQuery / OpenCascade and trimesh check, in order: valid solid, bed fit, collision, clearance, supported, orientation, retained, ports open, stable, printable, then a material estimate. The first check that fails stops that sample and says why, with the measured miss.
- **Repair.** When no sample passes, the loop first tries fixes it can compute, with no AI: turn the device to the asked tilt (pose), seat it on the part (seat), join separate pieces with a box (bridge), and move a parameter range the sweep's own samples point to (sweep). Then a recommender (Qwen, with a render of the design) returns patches the code can apply. Every fix is swept again on the same samples and kept only if the design got better. After an iteration with no gain, one more iteration may only change the shape's operations. Review mode runs the same fixes on a design that already exists and gives each a verdict.
- **Print checks.** trimesh checks the exported STL itself: watertight, one body, fits the bed, first-layer contact, overhangs, and its grams against the checker's estimate. The same mesh is offered as an STL and a 3MF.
- **FastAPI, WebSocket, SQLite.** Every step of a run is a typed event. It goes to the browser over a WebSocket, to a log file and to SQLite. The same events play back a recorded run.
- **React, TypeScript, Tailwind, three.js.** The UI is built on the laptop and served by the API on the GX10.
- **Evaluation.** Each experiment runs the same code as a live run, on fixed fit tasks, and writes one row per run. The summary, the figures and the claims are generated from those rows.

## 4. Architecture

Everything runs on one ASUS Ascent GX10. These two diagrams are the files in `docs/diagrams/`, shown here and not copied, so they are always the current ones. `docs/ARCHITECTURE.md` walks through all of them, and says which commit they were drawn from and what has changed since.

### Hardware and processes

![Hardware and processes](diagrams/01_hardware.svg)

### One design run

![One design run](diagrams/02_design_run.svg)

The repair loop, review mode, evaluation, replay and the data contracts are in `docs/ARCHITECTURE.md`.

## 5. Why local, why the GX10

- **Privacy.** llama-server listens only on the GX10's own loopback address, so every design is written, tuned and checked on the box. Two things can show or send something out, and both can be switched off. The live page is a window: while its tunnel is on, what the API shows (devices, runs, results) reaches whoever opens the page. Caliper Voice is optional and off by default. When it is on, spoken requests, status sentences and a short run summary go to ElevenLabs (the call also through Twilio), the phone agent's questions reach Qwen on the GX10 through the `/llm/` door with a secret token, and Qwen's answers go back to ElevenLabs. With the tunnel off and Voice off, nothing leaves, and that is how to run it for an unreleased device.
- **Proof on screen.** A panel in the status bar reads the hostname, the GPU, the model server and the CPU cores from the machine, and can send Qwen one tiny live prompt.
- **GPU and CPU on one chip.** The GPU writes designs while the Arm cores check them. E4 is the controlled test of that: the two "Overlapped vs in turns (E4)" lines in the README's Results. The first passing design came sooner with the two overlapped; the whole run took about the same either way. The "GPU/CPU overlap (live runs)" line is what live runs showed, without a control.
- **Control of the engine.** We run the model server ourselves, so every reply follows our JSON schema, thinking is off, and the designers run on parallel slots.
- **What we did not show.** We did not show that extra designers are free. In our tests 16 designers gave no further gain over 4 (the "Parallel designers (E3)" line).

## 6. Results

Every measured result, with its n, its 95% interval and its source, is in `eval/results_final/`:

- [`CLAIMS.md`](../eval/results_final/CLAIMS.md): the sentences we may say, and the ones we may not. The README's Results section copies them word for word.
- [`SUMMARY.md`](../eval/results_final/SUMMARY.md): one page, one line per experiment, then what didn't work and the limits.
- [`RESULTS.md`](../eval/results_final/RESULTS.md): every table, with the commit and the twin each row used.

![Headline results](../eval/results_final/fig_headline.png)

![The fix loop off vs on, with 1 and with 4 designers](../eval/results_final/fig_loop_v4.png)

![The GPU and the CPU cores overlapped vs in turns](../eval/results_final/fig_e4_overlap.png)

![The public benchmark subset, grammar vs free-form](../eval/results_final/fig_e5_cadprompt.png)

What each experiment compares:

| Name in CLAIMS.md | What it compares |
|---|---|
| Sweep (E2) | A template at its default dimensions against the same template with a parameter sweep |
| Parallel designers (E3) | 1, 4 or 16 designers under the same time budget |
| Grammar vs free-form code (E1) | The CAD grammar against free-form CadQuery code: tokens, seconds and valid solids |
| Fix loop (L1) | The first repair loop, which only asked Qwen for patches, on against off |
| Old vs new fix loop (L1N1, L1n1v2, L1n1v3, L1n1v4) | One designer, each loop version against an earlier one, as the exact fixes went in |
| Fix loop v4 (L5) | The loop with exact fixes, on against off, with 1 designer and with 4, at one commit |
| Review mode (R1, R1v2, R1v3) | Review mode's exact fixes on real failing AI designs, as fixes were added |
| Review mode + Qwen (R1qwen) | The designs the exact fixes left failing, with Qwen's patches as well; a partial batch |
| GPU/CPU overlap (live runs) | How often the GPU was generating while the CPU cores were checking, in live runs; not a controlled test |
| Overlapped vs in turns (E4) | The controlled test: the GPU writing designs while the CPU cores check them, against every design written first and every check after. One line for the first passing design, one for the whole run |
| Public benchmark, no device (E5) | A random subset of the CADPrompt benchmark's prompts, the grammar against free-form code, with no device to fit: valid solids, and closeness to the benchmark's own part. Our own setup, so not comparable with published numbers |

In words, and in our tests only: the sweep raised the runs that found a passing design, four designers solved more runs than one and 16 gave no further gain, the grammar cost fewer tokens than free-form code, the first repair loop added no solved runs, and the loop with exact fixes added some. With the GPU and the CPU cores overlapped the first passing design came sooner, and the whole run took about the same either way. On the benchmark subset more grammar designs than free-form ones were one closed solid, and neither mode was shown to be closer to the benchmark's part. Each experiment has only a few fit tasks, so these results suggest; they don't prove.

## 7. What did not work, and the limits

- **The first repair loop.** It only asked Qwen for patches, and it added no solved runs (the "Fix loop (L1)" line). The loop now tries exact fixes first, and L5 is the test of that loop.
- **Single designs rarely pass.** In E1, with one design per attempt, few designs passed every check in either mode (`RESULTS.md`, E1, solved_rate). In our tests a passing design came from searching many, not from one good answer.
- **More than 4 designers.** 16 gave no further gain over 4 in our tests.
- **Few tasks.** Each experiment has only a few fit tasks, so the intervals are wide and every result only suggests.
- **Placeholder twin.** In the experiments and the review batches, every ZenScreen row except L5's and E4's was checked against a placeholder twin (round numbers, not measured). `RESULTS.md` names the twin in each section.
- **The ZenScreen twin is estimated.** It is spec size; USB-C position estimated. Nobody measured the screen. The GX10 twin has the real device's size.
- **The benchmark is our own setup.** E5 uses a subset of CADPrompt's prompts, our model, one attempt each and our own scoring. It is not comparable with any published number, and nobody else's method was run in it.
- **Overlap does not shorten a run.** In E4 the first passing design came sooner; the whole run took about the same either way.
- **Cut or not run.** The list is at the end of `RESULTS.md`, under "Cut / not run".

## 8. Lessons

- **Exact fixes first.** Our first loop asked only the model to repair its design, and that added nothing in our tests. Fixes computed from the measured miss and confirmed by the checker are what the loop tries first now. Qwen's patches come after.
- **Well-formed is not the same as buildable or fitting.** The grammar keeps the instructions well-formed, but a design can still fail to build as one solid, fail to hold the device or collide with it. `RESULTS.md` breaks the review results down by the first failing check.
- **Let math pick the numbers.** The model is better used for the shape and the parameter ranges; the sweep picks the dimensions.
- **Measure before you claim.** We planned to say that 16 designers beat 4. Our measurements did not show it, so we don't say it.

## 9. What's next

- Measure the ZenScreen's USB-C port and record the demo run again (`docs/MORNING.md`).
- Photo-to-twin, so a device doesn't have to be measured by hand (not built).
- More devices and more fit tasks, to narrow the intervals.
- Assemblies that must mate, a stiffness estimate, and a library of checked designs.

## 10. Built with

Python, Qwen3.6-35B-A3B on llama-server, CadQuery / OpenCascade, trimesh, FastAPI, SQLite, React, TypeScript, Tailwind, three.js, ASUS Ascent GX10.
