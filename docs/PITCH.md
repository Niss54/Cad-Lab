# Caliper: the 3-minute pitch

Hard limit 3:00. The script is timed at about 150 words a minute and ends at 2:52, which leaves 8 seconds spare.

Every result quoted here comes from `eval/results_final/CLAIMS.md` and names its bullet there. If CLAIMS.md is regenerated and a number changes, CLAIMS.md wins: run `python3 scripts/sync_claims.py`, then compare each spoken number with the line in section 7.

What is in this file:

1. Before the judges arrive
2. The 3-minute script, with who says each part and the judging criterion it serves
3. Optional: the voice / phone call moment (only if Caliper Voice is merged and working)
4. Q&A bank (3 minutes)
5. If something fails
6. Words to avoid
7. The evidence behind the script
8. 30-second explanations
9. Elevator version

## 1. Before the judges arrive

On the GX10, `bash scripts/demo_ready.sh` must end with `Ready`. Then, in the browser at `http://169.233.72.176:8080`:

1. Press **P** for Present mode (or **Settings**, **Present mode**).
2. **Design** view, **Caliper** tab: **Target device** is the ZenScreen. **Design task** already holds the request: "A desk stand that holds this screen at 70 degrees, keeps the USB-C port open, and prints without supports". Leave **Designers** as it is.
3. Press **Warm up** and wait until the button reads **Warm**.
4. **Review** view: **Load example**, pick "Real Qwen design: GX10 vertical stand, collides with the device", press **Run review**, and wait until it finishes (the page says up to ~3 min). Leave the result on screen. Don't press **View best design** yet.
5. **Results** view: scroll until the figure captioned `fig_headline.png` is in view. Check that `fig_loop_v4.png` is further down the same page: it is there only once `~/caliper-api` has pulled the L5 results. Go back to **Design**.

The review has to finish before the run starts: the server does one live run or one review at a time.

Time to first green for this request: 73.5 s, in the recorded run `run_6d631895` (8 designers; `docs/demo/first_green.txt`). That is one run (the run recorded before it, `run_e2b4b476`, took 50.9 s, and the try in between, `run_7a6d5c6c`, had no passing design), and it is more than 40 s, so press **Run** about 45 s before you start speaking, not on the first word. The first green tile then shows up as the live demo section begins.

## 2. The 3-minute script

The judging criteria are technical execution, creativity, impact, and demo and presentation. Each part below says which one it serves.

| Slot | Part | Who | Serves | Words | Speaking time at 150 words/min | Slot |
|---|---|---|---|---|---|---|
| 0:00–0:17 | Hook | niss | Impact | 38 | 15.2 s | 17 s |
| 0:17–0:34 | What | niss | Creativity | 41 | 16.4 s | 17 s |
| 0:34–1:32 | Live demo | niss | Demo and presentation | 113 | 45.2 s | 58 s, 13 of them for clicks |
| 1:32–2:00 | Why this box | niss | Technical execution | 65 | 26.0 s | 28 s |
| 2:00–2:44 | Evidence | niss | Technical execution | 107 | 42.8 s | 44 s |
| 2:44–2:52 | Close | niss | Impact | 20 | 8.0 s | 8 s |
| | Total | | | 384 | 153.6 s | 172 s = 2:52 |

Numbers read slower than words, so rehearse with a timer and cut from the demo lines first.

### Hook (0:00–0:17). niss. Serves: impact

Hold up the ZenScreen. **Run** was pressed about 45 s before the first word, so the green **Live on GX10** badge is already in the top bar.

> Designing a part that actually fits a device takes hours of CAD and reprints. AI CAD tools draw one part and hope. And if the device isn't released yet, you can't send its dimensions to a cloud AI.

### What (0:17–0:34). niss. Serves: creativity

> Caliper designs the part and checks that it fits, all on this ASUS GX10. It treats design as a search. A local model proposes shapes. A parameter sweep tunes the dimensions. Exact geometry decides which ones fit. It all runs here.

### Live demo (0:34–1:32). niss. Serves: demo and presentation

Point at the **Proposals** strip under the viewer. Tiles read `writing`, `sweeping` with a count, `fixing · iteration …`, `passed`, or `dead · fails: …`.

> This run started just before we began talking. Each tile is one AI designer writing a parametric design in our CAD grammar. The Arm cores sweep its dimensions and check every sample against a twin of the screen: collision, support, tilt, open ports, stability, printability.

The first design that passes opens in the viewer by itself. In the viewer toolbar turn on **Device twin** and **Port keep-outs**. Point at the **Checks** panel ("Passed every check that ran") and at **Export STL**.

> Green means a sample passed every check. Here it is with the screen's twin inside and the USB-C keep-out clear. Export STL, and it prints.

Click **Review**. The review from before is still on screen: its fixes are tagged **Pose**, **Seat**, **Bridge**, **Sweep** or **Qwen**, each with a verdict (**Proven fix**, **Improves**, **No gain**, **Bad patch**). Click **View best design**.

> When a design fails, review mode takes it. This real AI design collides with the GX10. Review mode tries exact fixes and keeps only what the checker confirms. On 59 real failing designs, exact fixes with no AI turned 8 into passing ones.

Source: CLAIMS.md, "Review mode (R1v3)".

If nothing is green yet at 1:00, click the tile that is furthest along. Show the **Reasons** in its **Checks** panel and, just above it, **Suggestions**: every fix tried on that design, who proposed it and what came of it. Say "not passing yet, and here is exactly why", and go on to **Review**.

### Why this box (1:32–2:00). niss. Serves: technical execution

Point at the status bar along the bottom (GPU, tok/s, CPU cores, checks/s). Click **Activity** to open **On-chip activity**.

> Look at the status bar. The GPU writes designs while the Arm cores check them, on one chip with shared memory. In a controlled test, overlapping them brought the first passing design after 71 seconds, against 108 in turns. The model listens only on this machine. And its output always follows our CAD grammar: the server enforces the schema, and we never run model-written code.

Source: CLAIMS.md, "Overlapped vs in turns (E4), first result". E4 is the controlled test. If asked, say the rest of it: the whole run took about the same either way, so never say that overlapping makes a run finish sooner ("Overlapped vs in turns (E4), whole run"). The older line, that in 7 live runs the GPU was generating 99% of the time the cores were checking, is "GPU/CPU overlap (live runs)": live demo and test runs, not a controlled experiment.

### Evidence (2:00–2:44). niss. Serves: technical execution

Click **Results** and show `fig_headline.png`. Its first three panels, left to right, are the first three numbers; the fourth is review mode. For the loop sentences scroll down to `fig_loop_v4.png` if it is there; if not, stay on the headline chart.

> Three measured results, on this chart. The sweep doubled the runs that found a passing design: 3 of 8 to 6 of 8. Four designers solved 67% of runs against 33% for one; 16 gave no further gain. A grammar design took 1,021 tokens; free-form code took 4,193. One thing failed first: our repair loop, when it only asked the AI, added no solves, 6 of 8 with it and 6 of 8 without. So we put exact fixes ahead of the AI. That loop solved 11 of 12 runs, against 6 of 12 without it. [Of the patches it kept, 39 came from exact fixes and 9 from the AI.] With so few tasks per test, these suggest; they don't prove.

The sentence in brackets is optional: 15 words, about 6 seconds. With it the script is 399 words and ends at about 2:58, so drop it if the demo ran long. Sources, in the order spoken: CLAIMS.md, "Sweep (E2)", "Parallel designers (E3)", "Grammar vs free-form code (E1), cost", "Fix loop (L1)", "Fix loop v4, 4 designers (L5)". The full sentences are in section 7.

### Close (2:44–2:52). niss. Serves: impact

> Each design was written and checked on this desk; every green part passed exact geometry checks against the device's twin.

## 3. Optional: the voice / phone call moment (20 seconds)

**OPTIONAL. Caliper Voice is merged and switched on, the phone call included.** At 11:46 AM `GET /voice/status` answered `enabled: true` and `call_enabled: true`: spoken requests, narration and the phone call are switched on (the call since 11:39 AM; at 09:45 both were false). `docs/DEMO_CHECKLIST.md` has the steps for the call. Use the phone moment only after the Twilio steps under "To turn it on" in the README, when `/voice/status` says both are true and a real call has worked; without it, the voice moment is a spoken request and narration, and it needs a microphone plugged into the GX10. What it does is in the README's "Caliper Voice (ElevenLabs)" section. The two rows "What to do" and "What to say" below are the plan; they were written before a real call had been made from the GX10, so rehearse them with a real call before using them and change the words to what actually happened.

| | |
|---|---|
| Who | niss holds the phone (the call rings his number) and narrates the demo |
| Serves | Demo and presentation |
| Length | 20 s of talking; the ringing happens under the sentence before it |
| Where | In place of the Review part of the live demo: the lines from "Click **Review**" to its source line. The finished review stays on its view for Q&A, and its number is in the Q&A bank. |
| What to do | Before the judges arrive: **Narrate** on in the status bar, **Call me when it's done** on in the Caliper panel, niss's phone on loud, on the table. During the run Narrate says the first passing design out loud by itself. When the run ends the phone rings: niss answers on speaker (a Twilio trial account plays a short message first: press any key), lets the summary sentence play, asks "How many grams?", waits for the answer, hangs up. If the phone hasn't rung 10 s after the run ended, press **Call me now** once and carry on with the script. |
| What to say | As it rings: "That's Caliper calling me: the run is done." After the summary: "The voice is ElevenLabs. The answer to my question is written by Qwen, on this box." Then ask: "How many grams?" After the answer: "That's the lightest design that passed, from the run you just watched." (42 words; 20 s is 50 at most, less for every second of waiting.) |

Rules for using it:

- Decide before the judges arrive. If it failed once in the three rehearsals, leave it out.
- Time it with a real call. The Review part it replaces takes about 25 s with its clicks; the talking here is 20 s, but the ring, the trial message and the two spoken answers are waiting time on top. If the rehearsed total goes over 3:00, drop the optional sentence in Evidence; if it still does, leave this moment out.
- ElevenLabs is a cloud service. "It all runs here" in What is about the design work (the model, the sweep, the checks) and still holds with it, but never say that nothing leaves the box: what is spoken goes to ElevenLabs, and the public page shows the API's answers through a tunnel. What you can say: the phone agent's answers come from Qwen on the GX10; ElevenLabs provides the voice. Read the feature's own privacy note first and say only what still holds.
- If it fails live, say so in one sentence and go to **Review** as in the main script.

## 3b. Optional: Talk to Caliper, a live call (30 seconds)

**OPTIONAL, and only after a real inbound call has worked in rehearsal.** Set up at 1:10 PM on Oct 11 and tested by text conversation (README "Talk to Caliper"); no phone call to the number had been made yet when this was written.

| | |
|---|---|
| Who | niss calls (762) 438-0998 from his phone, on speaker, and narrates |
| Before | `bash ~/caliper-api/scripts/tunnel.sh status` says PASS; nothing is running on the GX10 (`/status` live_run null), so the caller's run isn't replaced |
| What to say | After the greeting (a trial notice plays first: press any key): "Design a simple tray for the GX10 to sit in." As tiles appear on the screen: "That run was started by the phone call. The voice is ElevenLabs; what it says is written by Qwen on this box, from Caliper's own tools." After about a minute: "How is it going?" |
| If the call fails | Press **Talk to Caliper** on the kiosk and type the same request. If that fails too, go on with the replay. |

Keep to one request: a run with 4 designers takes one to four minutes, so leave the call running and come back to it in Evidence if it hasn't finished.

## 4. Q&A bank (3 minutes)

The bank is [`docs/QA.md`](QA.md), and there is only that one copy, so the answers can't drift apart. Every answer there is under 30 words, takes its numbers only from CLAIMS.md and names its bullet. Learn all of them before Q&A.

The questions it answers:

- How is this different from text-to-CAD tools? From CADCodeVerify?
- Can the model write a broken design? Is it safe to run AI-generated CAD?
- Why doesn't the AI pick the dimensions? Did the grammar help?
- How do you know it fits? Is the ZenScreen twin measured?
- Does anything leave the box? Can I try it myself? Who answers on the phone call?
- Why does it need the GX10? Does overlapping make a run faster? Why not just one designer? Why Qwen and not Nemotron?
- Did you test on a public benchmark?
- What failed? Did the repair loop help in the end? Is it the AI or the exact fixes that repair designs?
- What is review mode for? Does Qwen add anything to it?
- What happens when I press Stop? Can I print the part?
- Can it do any device? What would you do with more time?
- How do you know the numbers are real?

After the table, QA.md has what to say when a judge pushes on a number, and the facts of the recorded run.

## 5. If something fails

- Qwen or the network fails before the pitch: switch to replay (README, "Replay backup"). The amber **Replay of a recorded run** badge shows. Say "this is a recording of a real run on this box". Never present replay as live.
- It fails during the pitch: say so, skip to **Review** and **Results**, which are already loaded.
- A run was started by mistake, or too early: press **Stop**. The designs that had already passed stay. Wait a few seconds before the next **Run**, because Qwen may still be finishing the old run's requests. In replay the Stop button does nothing: a replay plays to its end.
- Never say "measured twin". Since 2026-10-11 the ZenScreen twin is spec size; USB-C position estimated. Nobody measured the screen. If asked, say exactly that.

## 6. Words to avoid

From the "Don't say" list in CLAIMS.md:

- Not "every design is valid" or "the model can't write a broken design". The JSON always follows the grammar. Whether a design builds and fits is measured, and it often doesn't.
- Not "proves" for any result here. Say "suggests" or "in our tests".
- No number from the replay or from `fixtures/sample_events.jsonl` as a result.

- Not "overlapping makes a run finish sooner". In E4 the whole run took about the same either way; what came sooner was the first passing design.
- Not that Caliper beats or matches any published CADPrompt number. E5 is our own setup, and nobody else's method was run in it.

And three of our own:

- Not "nothing leaves this box" and not "your dimensions never left this desk". The live page shows the API's answers, devices included, through a tunnel, and Voice, when it is on, sends what is spoken to ElevenLabs. Say "every design is written, tuned and checked on this box".
- Not "the AI repairs its own designs". In our tests most of the patches the loop kept came from exact fixes, and Qwen's came second (the two L5 lines in section 7).
- Not "the repair loop doesn't work". That was the first loop (L1). In our tests the loop with exact fixes added solved runs (L5).

## 7. The evidence behind the script

Each number spoken above, next to the CLAIMS.md sentence it comes from. `python3 scripts/sync_claims.py` fills these lines in, so after a rebuild this section is current and the spoken lines are what is left to compare by hand. The 95% intervals are in CLAIMS.md.

- **Sweep (E2).** <!-- claim: Sweep (E2) -->letting a parameter sweep pick the numbers doubled the runs that found a passing design, from 3/8 (38%) to 6/8 (75%). (n = 8 runs over 4 tasks per condition)<!-- /claim -->
- **Parallel designers (E3).** <!-- claim: Parallel designers (E3) -->going from 1 to 4 designers in parallel raised solved runs from 33% to 67%; 16 designers gave no further gain (67%, 95% CI [0.0%, 100.0%]). (n = 6 runs over 3 tasks per point)<!-- /claim -->
- **Grammar vs free-form code (E1), cost.** <!-- claim: Grammar vs free-form code (E1), cost -->with the CAD grammar a design took 1,021 tokens and 103 s on average, against 4,193 tokens and 472 s for free-form CadQuery code, about 4.1x the tokens. Other jobs shared the GX10 while E1 ran, so compare the seconds only with each other. (n = 12 designs over 4 tasks per mode)<!-- /claim -->
- **Fix loop (L1).** <!-- claim: Fix loop (L1) -->at a 300 s budget the first repair loop added no solves: 6/8 runs solved with it, 6/8 without. Every loop-on solve came from a designer's first template. The v4 loop, measured later, does repair designs (L5). (n = 8 runs over 4 tasks per condition)<!-- /claim -->
- **Fix loop v4, 4 designers (L5).** <!-- claim: Fix loop v4, 4 designers (L5) -->at a 240 s budget, with the loop on, 13 of 38 failing first templates were repaired to a pass (34%, 95% CI [16%, 51%]); runs solved: 11/12 (92%) with the loop, 6/12 (50%) without. This suggests the v4 loop repairs designs: it added 5 solved runs. Note: 7 of the 11 loop-on solves first passed after a repair; patches kept, by who made them: bridge 2, fix 8, improve 1, pose 5, seat 18, sweep 14 (exact fixes 39, Qwen 9); first templates passing: 10/48 with the loop on, 8/48 with it off; both arms ran at commit b302334. (n = 12 runs over 6 tasks per condition)<!-- /claim -->
- **Fix loop v4, 1 designer (L5).** <!-- claim: Fix loop v4, 1 designer (L5) -->at a 240 s budget, with the loop on, 6 of 10 failing first templates were repaired to a pass (60%, 95% CI [38%, 82%]); runs solved: 8/12 (67%) with the loop, 2/12 (17%) without. This suggests the v4 loop repairs designs: it added 6 solved runs. Note: 6 of the 8 loop-on solves first passed after a repair; patches kept, by who made them: bridge 3, fix 2, pose 2, seat 4, sweep 3 (exact fixes 12, Qwen 2); first templates passing: 2/12 with the loop on, 2/12 with it off; both arms ran at commit b302334. (n = 12 runs over 6 tasks per condition)<!-- /claim -->
- **Review mode (R1v3).** <!-- claim: Review mode (R1v3) -->review mode's exact fixes (pose+seat+bridge+sweep, no AI) turned 8 of 59 failing AI designs into passing ones (14%, 95% CI [5%, 22%]); 5 of 8 on the real GX10 twin. (n = 59 designs)<!-- /claim -->
- **Review mode + Qwen (R1qwen).** <!-- claim: Review mode + Qwen (R1qwen) -->on the 51 designs the exact fixes left failing, review mode with Qwen as well (pose+seat+bridge+sweep + Qwen) turned 5 into passing ones (10%, 95% CI [2%, 20%]), each finished by a fix Qwen made, with 141 Qwen calls. (n = 51 designs)<!-- /claim -->
- **Overlapped vs in turns (E4), first result.** <!-- claim: Overlapped vs in turns (E4), first result -->with the GPU writing designs while the CPU cores check them, the first passing design came after 71 s on average; with the two in turns (every design written first, then every check) it came after 108 s. In the 9 task/seed pairs where both found one, overlapping was 37 s sooner on average (95% CI [29, 47] s). Runs with a passing design: 9/12 overlapped, 9/12 in turns. (n = 12 runs over 4 tasks per condition)<!-- /claim -->
- **Overlapped vs in turns (E4), whole run.** <!-- claim: Overlapped vs in turns (E4), whole run -->every first design was checked after 99 s overlapped and 105 s in turns, about the same either way: over the 12 task/seed pairs the difference was 6 s (95% CI [-2, 12] s, which includes zero). Both sides were busy at the same moment in 13% of telemetry samples overlapped and 0% in turns; the GPU was generating in 99% and 96% of them, the CPU cores were checking in 13% and 2%. Writing the designs took most of each run and the checks little of it, so overlapping them brings the first result sooner, not the last one. (n = 12 runs over 4 tasks per condition)<!-- /claim -->
- **Public benchmark, no device (E5), valid solids.** <!-- claim: Public benchmark, no device (E5), valid solids -->on 39 prompts from the CADPrompt benchmark (a random subset of its 200), 25/39 grammar designs and 14/39 free-form ones were one closed solid (64% vs 36%). 1 of the 40 expert scripts did not build in our sandbox and was left out. These are not comparable with the numbers in the CADCodeVerify paper: a different model (Qwen3.6-35B-A3B, run locally), our grammar and sweep, a subset of its prompts (40 of 200 at random, each in its version that states sizes), one attempt each, and our own normalization (bounding-box center and diagonal, no rotation alignment); eval/results_e5/RESULTS.md lists every difference. Grammar vs free-form on these same rows is E1 repeated on CADPrompt. (n = 39 prompts)<!-- /claim -->
- **GPU/CPU overlap (live runs).** <!-- claim: GPU/CPU overlap (live runs) -->across 7 live runs on the GX10, whenever the CPU cores were checking designs, the GPU was also generating 99% of the time (median; range 96% to 100%; pooled 676/691 samples = 98%). These are live demo and test runs, not a controlled overlapped-vs-sequential experiment; E4 is the controlled one. (n = 7 runs)<!-- /claim -->

The first three are on `eval/results_final/fig_headline.png`, left to right, and its fourth panel is review mode. The two L5 lines are `fig_loop_v4.png`, the two E4 lines `fig_e4_overlap.png` and the E5 line `fig_e5_cadprompt.png`. The designers result has a very wide interval, so never say more than "suggests" for it.

### The honest negative, and what came after

Our first repair loop only asked Qwen for patches, and it added no solved runs (the L1 line). `fig_loop_by_iteration.png` shows the flat line if a judge asks.

What we did about it: exact fixes, computed without AI and confirmed by the checker, now run before Qwen is asked. That is the loop L5 tested, with the loop on against the loop off at one commit. In our tests it added solved runs with 1 designer and with 4, and most of the patches it kept came from exact fixes (both L5 lines).

Qwen's patches still fix some designs the exact fixes leave failing: the R1qwen line, from a batch that was stopped early.

## 8. 30-second explanations

Be ready to give both.

**niss: evaluation and results**

> I built the evaluation. Each experiment runs the same code as a live run, and every run is one logged row. The numbers are generated from those rows with 95% intervals; nobody types them. The sweep doubled solved runs, 3 of 8 to 6 of 8. Our first repair loop added no solves, and we say so. With exact fixes first, the loop solved 11 of 12 runs, against 6 of 12 without it.

**niss: system, UI, review mode**

> I built the system you see. Qwen runs on the GX10's GPU in llama-server. The API, the checkers on the Arm cores and this UI run on the same box. Every design is checked by exact geometry against the device's twin, and the grid shows which check each one fails. Review mode takes a failing design, tries exact fixes and keeps only what the checker confirms: 8 of 59 real failing designs became passing.

## 9. Elevator version

About a minute. For a hallway, a judge walking past, or the top of the Devpost page. Numbers from CLAIMS.md: "Sweep (E2)", "Grammar vs free-form code (E1), cost", "Fix loop (L1)", "Fix loop v4, 4 designers (L5)".

> Caliper designs stands, mounts and enclosures that are proven to fit a real device, entirely on one ASUS GX10. Designing a part that fits takes hours of CAD and reprints. AI CAD tools draw one shape and hope. An unreleased device's dimensions can't go to a cloud AI. Caliper treats design as a search. A local Qwen model proposes shapes in a CAD grammar it must follow. A parameter sweep on the Arm cores tunes the dimensions. Exact geometry checks every candidate against a twin of the device. In tests the sweep doubled the runs that found a passing design, from 3 of 8 to 6 of 8, and a grammar design took 1,021 tokens against 4,193 for free-form code. Our first repair loop, which only asked the AI, added no solves. With exact fixes first, the loop solved 11 of 12 runs, against 6 of 12 without it. Each experiment has only a few tasks, so results suggest; they don't prove.
