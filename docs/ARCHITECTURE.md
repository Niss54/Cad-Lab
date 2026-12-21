# Caliper architecture

**One idea: Qwen proposes; exact geometry decides.**

Each diagram was drawn by reading the code on `main`, at these commits:

- Diagrams 2 to 7 were drawn at `451c145`. What changed after that is written in the text: the exact fixes in sections 3 and 4, and the results package in section 5. Three small corrections came later: the note in diagram 3 at `8cc20a8`, and one name in diagram 4 and one line in diagram 5 at `9c3dca6`.
- Diagrams 9 and 11 were drawn at `bc1f70d`.
- Diagram 15 was drawn again at `8cc20a8`, with E4 and E5.
- Diagram 10 was drawn again at `0b9174b`, with the per-design downloads.
- Diagram 16 was drawn at `3201e44`, with the feature it shows.
- Diagram 8 was drawn again, and diagram 17 was drawn new, at `502acaf`: a new request replaces the live run on the server, and a request with no picked device is read by the general spec.
- Diagrams 1 and 13 were drawn again at `178c55e`, after the passcode was removed. They show the open access rules, the public site and its tunnel.
- Diagrams 12 (Caliper Voice) and 18 (the proof panel) were drawn new at `178c55e`.
- Diagram 7 was brought up to date at `178c55e`: the `imported` op, the three shapes any prompt added, the mesh body of a twin, and the newer fields of a review. Diagram 11 got one word there too.

Every code name in all seventeen diagrams was checked against the code at `178c55e`.

Every box and arrow names a real function, endpoint, event, file, port or tmux session. The Mermaid source sits next to each SVG in `docs/diagrams/`. To redraw one, run `npx -y @mermaid-js/mermaid-cli -i X.mmd -o X.svg`. A section has the same number as its diagram. Number 14 is not used.

## 1. Hardware and processes

Everything runs on one ASUS Ascent GX10. Qwen3.6-35B-A3B runs on the GPU in llama-server (tmux `qwen`). It listens on 127.0.0.1:8001 with 16 parallel slots, so no model call leaves the box. The API (tmux `api`, uvicorn on :8080) serves the built UI, the REST routes and the run WebSocket. Geometry runs on the Arm cores, in a pool of 16 spawned worker processes (`checks/pool.make_pool`). The laptop builds and copies the UI, pulls results back and pushes code. The laptop's browser and the GX10's own kiosk both talk to the API over HTTP and the WebSocket.

On Oct 11 at 09:49 PDT the GX10 ran three tmux sessions: `qwen`, `api` and `tunnel`. Other sessions come and go. Earlier that morning, at 07:58 PDT, six temporary sessions were tests of other work: `uxapi1`, `uxapi2`, `byoapi`, `byoapi2`, `vtest-lock` and `fin`. The four test APIs listened on loopback only. The experiment sessions `l5`, `e4` and `e5` had finished. Two sessions were not running at either check: `evals`, which `scripts/queue_evals.sh` starts, and `updater` (`AUTO_UPDATE=0`).

The red dashed line is the privacy boundary. It is the GX10 itself. The model, Caliper's own prompts to Qwen, the checks, `caliper.db` and `.env` never leave it. What leaves is the API's answer to a client that asked: events, designs, STL, PNG and results. The laptop can also copy files with scp. Two ports are open to the network: 8080 (the API) and 22 (sshd). Everything else listens on loopback only. While tmux `tunnel` runs, port 8080 also has a public address. There is no passcode: anyone can run Caliper, and `api/access.py` counts the visitors who are not on the GX10's own network. Section 13 shows that path. One route reaches llama-server from outside: `POST /llm/v1/chat/completions`, which needs a secret token (section 12). The GX10 reaches outside for the tunnel, for `git pull` and for the `git ls-remote` in `scripts/smoke.py`.

Caliper Voice is the one part that uses a cloud service. It is optional, and it was off at this check: the GX10's `.env` had no ElevenLabs key. It was switched on later that morning: at 10:33 PDT `GET /voice/status` said `enabled: true` and `call_enabled: false`, and at 11:46 PDT it said `call_enabled: true` as well. Section 12 lists what it sends when it is on. No design, mesh, check or device twin goes to a cloud service.

![Hardware and processes](diagrams/01_hardware.svg)

## 2. One design run

A browser sends `POST /runs`. `api/live.py` runs `search.loop.run_design` in a thread of its own. The spec agent turns the request into a ConstraintSheet. Then N designer lineages run at once. Each one:

1. asks Qwen for a DesignTemplate under a JSON schema;
2. sweeps its parameters with the defaults plus 64 Latin hypercube samples;
3. checks every sample with `checks/run_checks.run_checks`, which runs 11 checks in order and stops at the first failure.

If nothing passes, the recommender reads the best sample's report and a 4-view render, then sends patches. Each patch is applied and swept again. Every step sends a typed event from `api/events.py` over `/ws/runs/{run_id}`. The same events go to a log file and to SQLite.

![One design run](diagrams/02_design_run.svg)

## 3. The repair loop, one lineage

Iteration 0 is the designer's own template. If no sample passes, each later iteration asks for recommendations and tries them best first:

- A patch that can't be applied is a `bad_patch`.
- A patch that applies is swept on the same samples (same seed). It is kept only if its best sample is better by `search/fitness.fitness`: more hard checks passed, then a smaller miss, then less material. When neither version builds, fewer separate pieces also counts as better.

The lineage wins as soon as any sample passes. It dies after 2 iterations in a row with no kept patch, after `max_iters` iterations, or when the time budget runs out.

Since this diagram was drawn, the loop tries exact fixes before it asks Qwen. They come from `search/diagnose.py` and `search/sweep.range_recommendations`, use no LLM, and are proven by the same sweep as any patch. In order:

1. **pose** (`pose_plan`): on an orientation failure, turn the device to the tilt the sheet asks, then seat it;
2. **seat** (`seat_plan`): on a supported, collision or retained failure, move the device along Z onto the part;
3. **bridge** (`bridge_plan`): when the output is in separate pieces, a box that joins the two closest;
4. **sweep**: up to 2 `set_range` moves past the bound that the sweep's own samples point to;
5. **Qwen**: the recommender's patches, asked without `set_param` and told where a collision is.

After an iteration with no gain, one more iteration may only change the ops; a lineage dies when that gains nothing too. These are `run_design`'s options `pose_fix`, `seat_fix`, `bridge_fix`, `sweep_fixes`, `no_set_param`, `collision_report` and `escalate`. Live runs have all of them on. Each experiment passes its own set and writes it into its rows, so older rows stay comparable.

![Repair loop](diagrams/03_repair_loop.svg)

## 4. Review mode

A person brings a design that already exists. `POST /review` first sweeps it as given, then asks Qwen for fixes. When the design collides with the device, `explain_collision` tells Qwen which ops overlap it, by how much and where. Review rounds can't use `set_param`: the sweep already tried every value inside each range. Next to Qwen's fixes, each round also tries the exact fixes of section 3: the pose, the seat, the bridge and up to 2 `set_range` moves taken from the sweep's own samples (sources `pose`, `seat`, `bridge` and `sweep`, no LLM). Every fix is applied and swept in parallel and gets one verdict:

- `proven_fix`: it now passes;
- `improves`: better, but not passing yet;
- `no_gain`;
- `bad_patch`.

The best proven step carries into the next round. After a round where nothing helps, one more round may only change ops. The result is a before-and-after chain, and the best design's STL and render are saved for the viewer.

![Review mode](diagrams/04_review.svg)

## 5. Evaluation

`scripts/queue_evals.sh` runs `eval/run_eval.py` in tmux `evals`. It runs three experiments:

- L1: the loop off vs on;
- E3: 1, 4 or 16 designers;
- E2: the sweep off vs on.

L1N1, which is L1 with one designer, runs only when asked for with `--only L1N1`. Each experiment run is the same `run_design` as a live run, given the fit task's fixed sheet. `eval/e1.py` compares the grammar with free-form CadQuery code, which runs in a sandboxed process. Every run is one row in `eval/results/runs.jsonl`. From those rows:

- `eval/metrics.py` writes `summary.csv`;
- `eval/figures.py` draws the figures;
- `eval/summarize.py` writes `RESULTS.md`.

The UI's Results tab reads a results folder through `GET /results` and shows only what is there.

Two experiments came later and are drawn in section 15, not here:

- E4 runs each task twice with the same designers: once with the GPU and the CPU cores working at the same time, as every run does, and once in turns. For the second, `run_design(overlap=False)` keeps Qwen calls and pool work apart, so every designer's template is written before the first sweep starts.
- E5 has no device. `eval/e5.py` gives Qwen prompts from a fixed subset of the public CADPrompt benchmark, once in the grammar and once as free-form code. It scores each part against the part that the benchmark's own script builds. The dataset is not in this repo.

Their tables are in `eval/results_final/RESULTS.md`.

The numbers we quote come from one generated package, `eval/results_final/`. `python eval/build_final.py` builds it from the result folders (section 15 shows which ones): `RESULTS.md`, `CLAIMS.md` (the sentences we may say), `SUMMARY.md` (one page), the tables and the figures. On the GX10, `RESULTS_DIR` in `~/caliper-api/.env` points the Results tab at it.

![Evaluation](diagrams/05_evaluation.svg)

## 6. Replay

Every live run's events are written to `artifacts/runs/<run_id>.jsonl`. `scripts/export_run.py` copies one run's events to `fixtures/demo_run.jsonl` and its designs' files to `fixtures/demo_assets/`. With `REPLAY=true`, `POST /runs` plays that file back at the recorded times, through the same WebSocket with the same event types. The UI then works the same with no Qwen and no checks. `GET /runs/{run_id}` reports source `replay`, and the UI shows a REPLAY badge.

![Replay](diagrams/06_replay.svg)

## 7. Contracts

These are the data shapes the parts agree on:

| Shape | What it is |
|---|---|
| DesignTemplate | the grammar Qwen writes |
| DeviceTwin, ConstraintSheet | the device and the task |
| CheckReport | what one checked sample gives back |
| RecommendationSet | patches (PatchOp) that `grammar/patch.apply_patch` can apply |
| ReviewResult | what review mode returns |

DesignTemplate, DeviceTwin, ConstraintSheet and CheckReport are frozen interfaces. Two approved additions came with bring your own CAD (section 16). A template's ops may hold an `imported` op (`ImportedOp`), which designers never write. And a twin's body may be a `mesh` (`Primitive.shape`) that points at a CAD file. Any prompt (section 17) added three op types, `revolve`, `loft` and `hole_pattern`, and the part type `object` for a part with no device.

![Contracts](diagrams/07_contracts.svg)

## 8. Stop and replace

The GX10 does one job at a time, and the newest request wins. While a review holds the slot (`live.claim`), or a run a script started with `"source": "eval"`, `POST /runs` answers 409; a live run is replaced instead (next paragraph). On a page that shows a run that is still going, a Stop button sits next to Run. Stop sends `POST /runs/{run_id}/cancel`, and `cancel` in `api/live.py` cancels the run's task. The run's thread then sets `run.error` to "stopped by user", sends `run_done` with the designs that had passed so far, and frees the slot. Stop alone starts nothing new.

A request sent while a run is going replaces it, with no dialog: Run sends the new `POST /runs` at once. In `create_run` (`api/main.py`), `live.replace` cancels the old run with the reason "replaced by a new request", waits at most 5 s for its thread to free the slot (`REPLACE_WAIT_S`), and the new run starts. An old run that is still stuck in a worker after those 5 s is abandoned: its `run_done` is sent for it and whatever it still emits is dropped. The page shows "Stopped the previous run and started this one." for 5 s. When the request has no picked device and lacks a number only the person knows, `create_run` answers with a question instead and touches nothing: the run that is going stays. A replay or a review can't be stopped this way: the cancel route answers 409 for them.

Two things were added later. A visitor on the public site (section 13) can start one run every 30 s (`api/access.py`), so a replacement sent sooner there gets a 429; the kiosk has no such limit. And "+ New design" in the header is a third way to stop. While a run is going it asks "Stop the current run?". "Stop and start new" calls the same `onStop` and then empties the brief. It sends no new run.

![Stop and replace](diagrams/08_stop_replace.svg)

## 9. Suggestions

Every fix a repair iteration tries becomes a `PatchTry` in `search/loop.py`. It records who proposed the fix (pose, seat, bridge, sweep, or one of Qwen's patches), what it changes, the design's state before and after, and the outcome: `kept`, `no_gain` or `bad_patch`. `_tries_for_event` turns the list into `TryInfo` rows (`api/events.py`), and `iteration_done` carries them as `tries`. The event goes over the run's socket and into the run log, so the replay fixture has the tries too. In the UI, `useTelemetryHistory.ts` collects the tries per designer. `Suggestions.tsx` lists them for the selected designer, newest first, and each tile gets a badge that counts the fixes tried.

![Suggestions](diagrams/09_suggestions.svg)

## 10. Print path

A passed design gets its mesh from `checks/geometry.export_stl`. Two paths lead from that STL toward a printer. Both use the same checks in `checks/print_ready.py`: the mesh is moved onto the bed, never rotated, and it must be one closed body that fits the bed, lies flat on at least 200 mm2 and needs no supports.

- **In the UI.** `api/print.py` makes the report when it is asked for, keeps it next to the STL, and serves it with the placed STL and 3MF (`/designs/{design_id}/print` and `/reviews/{review_id}/print`, each with `.stl` and `.3mf`). `PrintPanel.tsx` shows the checklist and the download buttons. The Download menu (`DownloadMenu.tsx`) offers the same placed STL and 3MF, and `PRINT.md` through `/designs/{design_id}/print.md`, which returns `print_md`'s text for that report. This path never runs a slicer.
- **For the printer.** `scripts/print_bundle.py` writes a folder with `part.stl`, `part.3mf`, `print_report.json` and `PRINT.md`. `PRINT.md` starts with a warning when the twin is a placeholder, when its port position is estimated, or when the twin file is newer than the design. The GX10 has no PrusaSlicer, so slicing happens on a laptop: `--slice-only` adds `part.gcode` and the slicer's own time and grams.

![Print path](diagrams/10_print_path.svg)

## 11. Twin accuracy

`twins/accuracy.py` reads from a twin's name how far its numbers can be trusted: `placeholder` (made-up numbers), `estimated` (a real body size with a guessed port position) or `measured`. At this commit `gx10` is measured and `zenscreen` is estimated. Four places act on it:

- **UI labels.** `GET /twins` sends it as `accuracy`. A twin that is not measured gets "· approximate" next to its name, with the reason in a tooltip.
- **Print guard.** The print report records it. The print panel warns, and `PRINT.md` starts with "DO NOT PRINT" for a placeholder twin or "CHECK BEFORE PRINTING" for an estimated one.
- **Finalize guard.** `scripts/finalize_demo.sh` refuses a run made with a placeholder or an estimated twin unless its flag is given (`--allow-placeholder`, `--allow-estimated`). With the flag, every output says which accuracy the run had.
- **Preflight.** `scripts/preflight.sh` fails on a placeholder twin and warns on an estimated one.

![Twin accuracy](diagrams/11_twin_accuracy.svg)

## 12. Caliper Voice

Voice is optional. It uses two cloud services, ElevenLabs and Twilio, and it is the only part of Caliper that does. With no ElevenLabs key in the GX10's `.env`, `GET /voice/status` says `enabled: false`, the page draws no voice control, and the voice routes refuse a request before any call to ElevenLabs. That was the state of the GX10 at the check on Oct 11 at 09:49 PDT.

When it is on, `api/voice.py` does three things:

- **Spoken requests.** The mic button in the request form records up to 30 s. Holding V does the same. `POST /voice/transcribe` sends the recording to ElevenLabs Scribe and gets its text back. The text fills the Design task box. Saying only "run it" or "go" presses Run.
- **Narration.** With Narrate on, `ui/src/voice/narrate.ts` builds plain sentences from the run's own events. No LLM writes them. `POST /voice/speak` sends one sentence at a time to ElevenLabs text to speech and keeps the MP3 in `artifacts/voice/`, so a sentence said before sends nothing. The Review view reads a finished review aloud the same way.
- **The phone call.** "Call me when it's done" and "Call me now" send `POST /voice/call`. The API gives ElevenLabs the number to ring, a short summary and a text with the run's main facts. An ElevenLabs agent rings the phone through Twilio and reads the summary. Only a request from the GX10's own network can start a call (section 13).

The agent has no model of its own. When the person on the phone asks a question, ElevenLabs posts the conversation as text to `POST /llm/v1/chat/completions` on the GX10, through the tunnel. `api/agent_llm.py` checks a secret token (`CALIPER_LLM_TOKEN`), keeps only the role and the text of each message, and passes them to llama-server with its own limits. Qwen's answer goes back and ElevenLabs speaks it. This is the one route from outside to llama-server. It looks only at the token, not at whether voice is on. Without the token in `.env` it answers 404.

What crosses the boundary:

- the audio of a spoken request;
- the sentences to read aloud, which hold counts, times, grams, the device's name, and the name of a check with how far it missed;
- for a call, the phone number, the summary and the facts text, which includes the first 300 characters of the request;
- Qwen's answers during a call.

What never crosses: the device twin with its dimensions and ports, a design, a mesh or a render, a check report, and Caliper's own prompts to Qwen. The call's audio runs between the phone, Twilio and ElevenLabs. It never passes through the GX10.

`scripts/voice_env.sh` writes the keys into `.env` without showing them. `scripts/voice_agent.py` sets up the agent, and it is the only code that talks to Twilio itself.

![Caliper Voice](diagrams/12_voice.svg)

## 13. The public site and its tunnel

The same UI is also a public site on Vercel. Three parts make that work.

- **The tunnel.** `scripts/tunnel.sh` runs cloudflared in tmux `tunnel` and gives the API on port 8080 a public HTTPS address. A quick tunnel gets a new address on every start, so `scripts/vercel_api_url.sh` sets the new one on Vercel and rebuilds the site.
- **Access.** `api/access.py` sits in front of every route. `CORS_ORIGINS` lists the origins that may call the API. There is no passcode (it was switched off at 9:17 AM on Oct 11, and its code is gone since): anyone can run Caliper, and jobs run one at a time on the GX10. A request is local when it comes straight from the GX10 or its own network: the peer address is a loopback, private or venue (169.233.0.0/16) address and nothing was forwarded (`is_local`). Everyone else, which is every visitor through the tunnel, is rate limited per visitor: one run start every 30 s and 20 an hour, and 30 an hour each for `/voice/transcribe` and `/voice/speak`. `POST /voice/call` rings a phone, so only a local request gets through; anyone else gets a 403. `GET /status` tells each client which it is, as `call_allowed`.
- **The replay.** The page first asks whether the GX10 answers. On Vercel it asks `/api/gx10`, a function on the site, so an offline GX10 is a plain answer and not a failed request. If the GX10 doesn't answer, the page plays the recorded run from files bundled with the site. `ui/scripts/build_static_data.mjs` bundles them from `fixtures/static/`, which `scripts/export_static.py` writes. A banner says it is a replay and offers to switch back when the GX10 answers again.

`scripts/auto_update.sh` can keep the API on `origin/main`. It does nothing unless `AUTO_UPDATE=1`.

Through the tunnel, only the API's answer to a client that asked leaves the GX10. One of those routes, `POST /llm/v1/chat/completions`, lets a caller with a secret token ask Qwen a short question (section 12). The model, Caliper's own prompts to Qwen and the checks never leave it.

![The public site and its tunnel](diagrams/13_vercel_tunnel.svg)

## 15. Experiments

This is the path from an experiment to a sentence in the README. Section 5 shows the runners in more detail.

1. **Rows.** Five programs write one row per run on the GX10: `eval/e1.py` (E1), `eval/run_eval.py` (E2, E3, L1, the one-designer loop versions L1N1 to L1n1v4, L5 and E4), `scripts/review_batch.py` (R1, R1v2, R1v3 and the pass with Qwen), `eval/overlap.py` (how often the GPU and the CPU work at the same time in live runs) and `eval/e5.py` (E5).
2. **Folders.** The rows are in git, one folder per session: `eval/results_overnight/`, `eval/results_v2/` to `eval/results_v5/`, `eval/results_r1/`, `eval/results_e4/` and `eval/results_e5/`.
3. **Package.** `python eval/build_final.py` reads them and writes `eval/results_final/`. `eval/metrics.py` gives the rates and their 95% intervals. `eval/claims.py` writes the sentences in `CLAIMS.md` and the one-page `SUMMARY.md`. `eval/figures.py` draws the headline figure and the L5, E4 and E5 figures.
4. **Readers.** `GET /results` feeds the Results tab. `scripts/sync_claims.py` copies the claims into `README.md`, `docs/DEVPOST.md` and `docs/PITCH.md`.

E4 is a timing experiment, so `run_eval.py` does three more things for it. It warms Qwen's slots before each run (`_prime`). It watches the run: `Watch` keeps the run's events and samples the chip twice a second with the API's own sampler, and the samples go to `eval/results_e4/telemetry.jsonl`. And it swaps the two conditions from one task and seed pair to the next, so neither always runs first.

E5 needs the CADPrompt dataset, which is not in this repo. `eval/cadprompt/subset.json` holds only the ids of the prompts we use, and `eval/cadprompt/README.md` says where the dataset comes from. `eval/cadprompt/score.py` does the scoring: is the part one closed solid, and how close is it to the expert's part (Chamfer distance).

This page quotes no result. The numbers for every experiment are in `eval/results_final/RESULTS.md`.

![Experiments](diagrams/15_experiments.svg)

## 16. Bring your own CAD

A person can upload a CAD file (STEP, STL, 3MF or OBJ) and use it in three ways. `POST /imports` in `api/imports.py` refuses a bad file before it reads it: the wrong type, over 50 MB, too many triangles, or a zip bomb. The file is only parsed, in a worker process with a time limit. A mesh becomes a solid in `twins/shapes.py`. If it is not closed, its holes are filled or its convex hull is used, and the result says so. The dialog (`ui/src/imports/ImportDialog.tsx`) then asks what the file is:

- **Device to fit.** `POST /twins/from-import` writes a twin whose body is the real shape, in a folder that is not in git. The checks run on that shape, and `GET /twins` lists the twin with accuracy `from_cad`.
- **Part to review.** The design is one `imported` op (`ImportedOp` in `grammar/schema.py`). Review mode may add or cut features after it, or move the device, but never replace it (`IMPORT_ACTIONS` in `search/imported.py`). A blocked port gets an exact cut from `port_cut_recommendations`.
- **View only.** The file shows as a grey reference body in the viewer.

`ImportedOp` and the mesh body of a twin are approved additions to two frozen interfaces. Designers never write an `imported` op: the schemas sent to llama-server leave it out.

A print bundle (`scripts/print_bundle.py`) carries the same STEP as `part.step`, next to `part.stl`.

![Bring your own CAD](diagrams/16_byo_cad.svg)

## 17. Any prompt

A picked device runs as in section 2. With the device list on "From the request", `POST /runs` carries `device_id: null`, and `create_run` first calls `spec_agent.plan_request`: one Qwen call with the `GeneralSpec` schema (`agents/prompts/spec_general.md`) that reads the request next to the list of library twins. `resolve` then decides in code, and keeps a number only when it is written in the request (`numbers_in`). There are four outcomes:

- The text names a library device: the run goes exactly as with a picked device.
- The text gives a device of the person's own with its width, height and thickness: `make_temp_twin` builds a box twin with a `tmp_` id whose name ends "(from your numbers, not measured)". It is saved in `artifacts/twins_tmp/` for that run only, and has no ports and no mass.
- The part fits no device (a cup, a hook): the sheet says `device_id: "none"` and `part_type: "object"`, and there is no twin.
- A size is missing, or the text names no part: the answer is `{question, missing_info}` and nothing starts. The page shows the question under the task box and sends the request again with the answer added.

For a typed-in device or no device, the run gets the spec's sheet, the spec's own `approaches` as strategy hints in place of `search/hints.py`, and `tell_request=True`, so the designers also read the person's own words. With no twin, `run_checks` runs only the checks that need none: one valid solid, bed fit, stable when asked, printable, material. The report's six device fields stay `null`, and the page shows them as "Not applicable", never as passed. When the request names the part's outer sizes, the spec's `part_size` goes onto the sheet as `part_size_mm` (only if those numbers are written in the request), and `size_reason` in `checks/geometry.py` fails a part that doesn't have them within 1 mm, or 2% for a big size: the report's `size_ok`, the check named `size`. No check looks for the features a request names (a lid, a handle, holes). The grammar has four more shapes for these parts: `revolve`, `loft`, `hole_pattern`, and `shell` with `selector: null`. `search/free_part.generate_free_part(request)` runs the no-device path for a script and never asks a question. What happened on 30 requests is in `eval/results_any_prompt/RESULTS.md`.

![Any prompt](diagrams/17_any_prompt.svg)

## 18. Proof panel

The status bar has a button that says "Proof: running on the ASUS GX10" when the API runs on the GX10. It opens a panel that shows where Caliper runs, read from the machine every 2 s. `GET /proof` in `api/proof.py` asks nvidia-smi for the GPU, llama-server for its model, context size and slots, and the telemetry sampler for tokens per second and the CPU cores. It adds the machine's name, its memory, the size of the checker pool and how long the API has been up.

"Run a tiny live prompt" sends `POST /proof/ping`. The prompt is fixed on the server, so the page sends no text. The panel then shows Qwen's reply, its tokens per second, and the GPU's load before the prompt and at its peak. One client can send such a prompt once every 3 s and 60 times an hour. The site's replay has no button, since no machine answers there.

![Proof panel](diagrams/18_proof.svg)

## Where the code differs from CALIPER_08

The diagrams follow the code. These are the places where it differs from [`CALIPER_08_FINAL_ARCHITECTURE.md`](CALIPER_08_FINAL_ARCHITECTURE.md):

1. **Checks.** CALIPER_08 says 9 checks. The code runs 11, in this order: valid_solid, bed_fit, collision, clearance, supported, orientation, retained, ports_open, stable, printable, material. The fitness counts the first 10 as hard checks. Material sets `grams_est` and `score`, and fails nothing.
2. **Fitness.** CALIPER_08 ranks by "total violation" across checks. The code uses only the miss of the first failing check, in that check's own units. A tie between two designs that don't build goes to the one with fewer separate pieces.
3. **No separate critic.** CALIPER_08 has a Qwen vision critic step with its own verdict. In the code, `render_views` draws 4 views into one PNG (768 px) and the recommender gets it in its own call. When the design doesn't build there is no picture; `explain_pieces` text goes in its place.
4. **Who writes iteration 0.** CALIPER_08 has the recommender write the first DesignTemplate. In the code, `agents/designer.propose` writes it, and the recommender only writes patches.
5. **Lineages.** CALIPER_08 says 16 lineages and that free GPU slots are refilled. `run_design` starts n lineages together (default 16; the API's demo default is `DEMO_N=8`) and never refills them.
6. **Iterations.** `max_iters` counts the designer's template as iteration 0. The default is 4; the API's demo default is `DEMO_ITERS=5`.
7. **run_done.** CALIPER_08 shows `run_done {winners, stl_urls}`. The event carries only `winners`; each `candidate_passed` carries its own `stl_url`. The loop also sends `designer_started`, `template_ready`, `sweep_progress`, `compile_failed`, `repair_started` and `designer_dead`. The API adds `telemetry`.
8. **SQLite.** CALIPER_08 has the orchestrator write rows. The loop never touches SQLite: `api/recorder.Recorder` writes rows from the events. Every live event also goes to `artifacts/runs/<run_id>.jsonl`.
9. **Telemetry.** CALIPER_08 planned tok/s from llama-server `/metrics` and marked it to be checked. The code reads `/slots` and measures how much `n_decoded` grows.
10. **Cores and pools.** CALIPER_08 says 16 Arm cores. The GX10 has 20 (10 Cortex-X925 + 10 Cortex-A725). Each pool has 16 workers. Each live run makes its own pool, reviews share one pool (`api/review.shared_pool`), and `eval/run_eval.py` makes another.
11. **Where the UI runs.** CALIPER_08 puts the UI on the laptop. The UI is built on the laptop, then served by the API on the GX10 (`app.frontend` on `ui/dist`). It also runs full screen on the GX10 (`scripts/kiosk.sh`).
12. **Review mode.** CALIPER_08 has an existing design enter at the checks. `review_design` does more:
    - it sweeps the design first;
    - it bars `set_param`;
    - it sends an exact collision report (`explain_collision`);
    - it adds up to 2 `set_range` fixes from the sweep's own samples;
    - it proves every fix in parallel;
    - it chains rounds (the UI asks for 2, the API allows 1 to 5, the default is 3);
    - it adds one ops-only round after a stall;
    - it stops at 240 s.
13. **Evaluation.** CALIPER_08's E7 is called L1 in the code. E8 (critic on vs off) doesn't exist, since there is no separate critic. `queue_evals.sh` gives each run 300 s, not the 90 s in CALIPER_04. In the experiments the spec agent never runs: the fit task's frozen sheet goes in.
14. **Open decisions.** Two of CALIPER_08's open decisions are settled in the code:
    - `LLM_URL` defaults to `http://127.0.0.1:8001` in `llm/client.base_url`.
    - A design comes into review mode as template JSON (upload, paste or example). An uploaded CAD file can be reviewed too, as a template with one `imported` op (section 16).
15. **Later additions.** CALIPER_08 has no public site, no voice, no uploads, no request without a picked device and no proof panel. Sections 12, 13, 16, 17 and 18 show them. Caliper Voice is the only one that uses a cloud service, and it is optional.
