# Caliper: Devpost submission

The text for the Devpost form starts at the bold line below. `docs/SUBMIT.md` says which part goes in which field, and holds the links, the tags, the track and the blanks to fill in. Result sentences are copied from `eval/results_final/CLAIMS.md` by `python scripts/sync_claims.py`, each with its n; don't edit them here. The longer write-up with diagrams is `docs/DEVPOST_FULL.md`.

**Caliper designs stands, mounts and enclosures that are proven to fit a real device, entirely on one ASUS GX10.**

## Inspiration

Designing a part for a specific device is slow CAD work. Every dimension, port and clearance has to be right, or the print doesn't fit and you print again. AI CAD tools draw a shape from a prompt, and nothing checks that the shape fits. And if the device isn't released yet, its dimensions can't go to a cloud AI.

## What it does

You pick a device twin, type a request ("a desk stand that holds this screen at 70 degrees and keeps the USB-C port open") and press Run. AI designers work in parallel and each proposes a parametric design. A sweep tunes the dimensions, and exact geometry checks every candidate against the twin: collision, support, tilt, open ports, stability, printability. Each tile says which check its design fails. A design that passes opens in the 3D viewer. Review mode takes an existing design, tries fixes and keeps only what the checker confirms.

- **Any prompt.** A request doesn't have to be a stand. One schema-constrained Qwen call reads it and decides what the part fits: a device from the library, a device whose sizes the text gives, or no device at all (a cup, a hook, a knob). No number is invented: a missing size comes back as one question. A part with no device gets only the checks that need none, and its device checks read "Not applicable", never "pass".
- **Suggestions.** Every fix tried on a design is listed: who proposed it (an exact fix or Qwen), whether it was kept, and the design's state before and after.
- **Stop and replace.** A live run can be stopped, or replaced by a new request. Designs that had already passed are kept. Qwen may finish its in-flight requests for a few seconds after a stop.
- **Runs and downloads.** Recent runs can be reopened. Every checked design downloads its check report, design file and dimensions, and a live log says in plain sentences what each designer is doing.
- **Bring your own CAD.** Drop in a STEP, STL, 3MF or OBJ file. Use it as the device to fit (the checker then tests designs against its real shape, not a box), as a part to review and fix, or just to look at. Ports and mass are typed in, not read from the file, and the designers still see the device as its bounding box.
- **Print-ready output.** A passing design downloads as an STL and a 3MF with a print report: one closed body, fits the bed, sits flat, needs no supports. For a twin with an estimated port position, the print note starts with CHECK BEFORE PRINTING.

**Live demo run** (ZenScreen MB169CK: spec size; USB-C position estimated): first passing design at 73.5 s, 2 of 8 designers passed, 186.7 s in all; winning design `run_6d631895-d06i0`, 165.0 g of PLA printed solid, print-ready; PrusaSlicer estimates 3h 0m 50s and 43.57 g at 15% infill. One run on the GX10, not an experiment; the try before it with the same request had no passing design.

## How we built it

- **A CAD grammar, not code.** Qwen3.6-35B-A3B writes JSON in our grammar. llama-server enforces the schema, our compiler turns it into CadQuery solids, and model-written code is never run.
- **Search on the whole chip.** The GPU runs the designers on 16 parallel slots while the Arm cores sweep each design and check every sample, up to 11 checks each.
- **Exact fixes first.** When nothing passes, the code computes fixes from measurements: turn the device to the asked tilt, seat it on the part, bridge separate pieces, move a parameter range. Then it asks Qwen. A fix stays only if the checker says the design got better.
- **One box.** FastAPI, WebSocket events, SQLite and a React + three.js UI all run on the GX10. The model listens on 127.0.0.1 only, so every design is written, tuned and checked there. The public page reaches the API only through a tunnel and is not connected during judging, and Caliper Voice, which is optional, sends what is spoken and a short run summary to ElevenLabs. A proof panel reads the GPU, the model server and the CPU cores from the machine and can send Qwen one tiny live prompt.
- **Generated results.** Experiments run the same code as a live run, one row per run. Every number below is generated from those rows, including the ones that went against us.

## Challenges we ran into

- **Our first repair loop did not help.** It only asked Qwen for patches. In the L1 test, <!-- claim: Fix loop (L1) -->at a 300 s budget the first repair loop added no solves: 6/8 runs solved with it, 6/8 without. Every loop-on solve came from a designer's first template. The v4 loop, measured later, does repair designs (L5). (n = 8 runs over 4 tasks per condition)<!-- /claim --> A geometric miss has an exact answer, so we wrote exact fixes and put them ahead of Qwen.
- **A bug in our own checker.** The "supported" check always used the device's bottom face, even after a design turned the device on its side, so those designs were judged by the wrong face. We made the support face follow the pose and noted which earlier rows were judged with the old rule.
- **A placeholder twin.** Outside L5 and E4, every ZenScreen row in our experiments was checked against a placeholder twin (round numbers, not measured), and each is labelled that way. The twin now is spec size; USB-C position estimated.

## Accomplishments that we're proud of

- The fix loop with exact fixes, which we call v4 (L5): <!-- claim: Fix loop v4, 4 designers (L5) -->at a 240 s budget, with the loop on, 13 of 38 failing first templates were repaired to a pass (34%, 95% CI [16%, 51%]); runs solved: 11/12 (92%) with the loop, 6/12 (50%) without. This suggests the v4 loop repairs designs: it added 5 solved runs. Note: 7 of the 11 loop-on solves first passed after a repair; patches kept, by who made them: bridge 2, fix 8, improve 1, pose 5, seat 18, sweep 14 (exact fixes 39, Qwen 9); first templates passing: 10/48 with the loop on, 8/48 with it off; both arms ran at commit b302334. (n = 12 runs over 6 tasks per condition)<!-- /claim -->
- The sweep (E2): <!-- claim: Sweep (E2) -->letting a parameter sweep pick the numbers doubled the runs that found a passing design, from 3/8 (38%) to 6/8 (75%). (n = 8 runs over 4 tasks per condition)<!-- /claim -->
- The grammar (E1): <!-- claim: Grammar vs free-form code (E1), cost -->with the CAD grammar a design took 1,021 tokens and 103 s on average, against 4,193 tokens and 472 s for free-form CadQuery code, about 4.1x the tokens. Other jobs shared the GX10 while E1 ran, so compare the seconds only with each other. (n = 12 designs over 4 tasks per mode)<!-- /claim -->
- Parallel designers (E3): <!-- claim: Parallel designers (E3) -->going from 1 to 4 designers in parallel raised solved runs from 33% to 67%; 16 designers gave no further gain (67%, 95% CI [0.0%, 100.0%]). (n = 6 runs over 3 tasks per point)<!-- /claim -->
- Review mode (R1v3): <!-- claim: Review mode (R1v3) -->review mode's exact fixes (pose+seat+bridge+sweep, no AI) turned 8 of 59 failing AI designs into passing ones (14%, 95% CI [5%, 22%]); 5 of 8 on the real GX10 twin. (n = 59 designs)<!-- /claim -->
- Review mode with Qwen as well (R1qwen): <!-- claim: Review mode + Qwen (R1qwen) -->on the 51 designs the exact fixes left failing, review mode with Qwen as well (pose+seat+bridge+sweep + Qwen) turned 5 into passing ones (10%, 95% CI [2%, 20%]), each finished by a fix Qwen made, with 141 Qwen calls. (n = 51 designs)<!-- /claim -->
- A public benchmark, no device (E5): <!-- claim: Public benchmark, no device (E5), valid solids -->on 39 prompts from the CADPrompt benchmark (a random subset of its 200), 25/39 grammar designs and 14/39 free-form ones were one closed solid (64% vs 36%). 1 of the 40 expert scripts did not build in our sandbox and was left out. These are not comparable with the numbers in the CADCodeVerify paper: a different model (Qwen3.6-35B-A3B, run locally), our grammar and sweep, a subset of its prompts (40 of 200 at random, each in its version that states sizes), one attempt each, and our own normalization (bounding-box center and diagonal, no rotation alignment); eval/results_e5/RESULTS.md lists every difference. Grammar vs free-form on these same rows is E1 repeated on CADPrompt. (n = 39 prompts)<!-- /claim -->
- GPU and CPU overlapped (E4): <!-- claim: Overlapped vs in turns (E4), first result -->with the GPU writing designs while the CPU cores check them, the first passing design came after 71 s on average; with the two in turns (every design written first, then every check) it came after 108 s. In the 9 task/seed pairs where both found one, overlapping was 37 s sooner on average (95% CI [29, 47] s). Runs with a passing design: 9/12 overlapped, 9/12 in turns. (n = 12 runs over 4 tasks per condition)<!-- /claim --> The whole run took about the same either way.

Each experiment has only a few fit tasks, so these results suggest; they don't prove.

## What we learned

- Let the model propose shapes and let math pick the numbers.
- When a failure can be measured, compute the fix.
- Well-formed is not correct. The grammar guarantees valid instructions; only the checker says whether a part fits.
- Measure before you claim. We planned to say that 16 designers beat 4; the measurements did not show it.

## What's next for Caliper

- Photo-to-twin: no measuring by hand.
- Assemblies: parts that must mate with each other.
- More devices and more fit tasks, to narrow the intervals.

## Best Use of ElevenLabs

Caliper Voice makes a local CAD system usable hands-free, without letting a cloud model touch the design. Speak a request and ElevenLabs Scribe (`scribe_v2`) turns it into the design task; say "run it" and the run starts. While the run works, Caliper narrates verified results with Flash text-to-speech (`eleven_flash_v2_5`): the first design that passed every check and its grams, each exact fix the loop kept and what it changed, and the final count. Those sentences are built by code from the run's own events, never by an LLM, so every number spoken comes from the run. When the run is done, an ElevenLabs Agent calls your phone over Twilio and opens with the same summary sentence. The phone agent's answers come from Qwen on the GX10; ElevenLabs provides the voice: the agent uses ElevenLabs' Custom LLM setting, so a question ("how many grams?") is transcribed by ElevenLabs, answered by the local model from a short text summary of the run, and spoken by ElevenLabs. Asked anything else, it says it doesn't have that number. No cloud model writes a word. Voice is opt-in and off by default, calls can only be started next to the GX10 (never from the public page), and only spoken requests, status sentences and that short run summary are sent; device dimensions, designs and meshes stay on the GX10.

Talk to Caliper goes one step further: a conversation that designs. Call (762) 438-0998, or press **Talk to Caliper** for ElevenLabs' agent widget, and say what you need. The ElevenLabs agent's language model is Qwen on the GX10 (Custom LLM), and it has three server tools that run on the GX10: `start_design` starts a real run (or returns the question to ask when a number is missing), `run_status` returns the run's counts and the narrator's newest sentence, and `devices` lists the devices it knows. In a test conversation at 12:41 PM on Oct 11, "Design a simple tray for the GX10 to sit in" started run_4f63b96d on the GX10; the agent said "Four designers are working on a stand for the Ascent GX10", then "Two designs have passed so far. The first pass took about 57 seconds. The lightest design weighs 60 grams", and at the end "Two out of four designers passed. The first pass took about 57 seconds. The lightest design weighs 60 grams and is print-ready", which matches the run's own record. ElevenLabs is the voice; Qwen and Caliper's tools are everything else.

## Try it out

- Public page: https://caliper-olive.vercel.app. It is the same UI. During judging it is not connected to the GX10, so it plays a replay of a real run recorded on the GX10, and its badge says Replay. Connected through a tunnel, it is a window into the GX10: anyone can run Caliper, one job at a time.
- Code: https://github.com/Niss54/Cad-Lab

## Built with

Python, Qwen3.6-35B-A3B on llama.cpp's llama-server, CadQuery / OpenCascade, trimesh, FastAPI, SQLite, React, TypeScript, Tailwind, three.js, PrusaSlicer, ElevenLabs (Scribe, Flash text-to-speech, Agents), Twilio, Claude Code, ASUS Ascent GX10.
