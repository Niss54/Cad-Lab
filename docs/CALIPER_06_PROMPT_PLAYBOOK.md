# Caliper — Prompt Playbook

Paste these into the Caliper Claude project, in order. Each has a **chat name** (new chat), an **owner** and a **time**. Fill in `[brackets]`.

Rules:
- Run the test Claude gives you **before** sending the next prompt.
- Bugs → **P10** in the same chat.
- Behind schedule → **P11**.

---

## P0 — Kickoff · chat `00 Kickoff` · everyone · Sat 12:00

```
Hacking just started (Sat 12:00 PM). Read every project file and both hackathon PDFs.

1. In 12 bullets or fewer, restate what Caliper is and map each ASUS Local AI criterion
   to the exact component that satisfies it.
2. Our team: [names + roles]. Give each person their tasks until Checkpoint 1 (4:00 PM)
   with time estimates, following CALIPER_03_BUILD_PLAN.md. Flag anything over budget.
3. List the 5 riskiest assumptions (ARM installs, llama-server JSON-schema output on this version,
   Qwen's CAD ability, geometry check speed, memory with llama-server + 16 workers) and a
   15-minute test for each.
4. Render the L1 container diagram from CALIPER_02 so we can look at it together.
No code yet.
```

## P1 — Grammar schema · chat `01 Grammar` · B · Sat 12:20

```
Write grammar/schema.py exactly per CALIPER_02 §6: DesignTemplate, Param, Val, every Op
type (discriminated union on "op"), with pydantic v2. Also export the JSON Schema we will
pass to llama-server as a JSON schema (keep it simple enough for grammar-constrained decoding:
no recursive refs, bounded list lengths). Frozen after 12:45, so make it complete.
Give a 1-minute test that validates one hand-written ZenScreen stand template.
```

Then (1:30):

```
Build grammar/exprs.py (safe evaluator: numbers, + - * / ( ), $params, @dev.x/y/z,
@clear, min, max; reject anything else) and grammar/compile.py (DesignTemplate + param
values + twin -> CadQuery solid). The compiler must check references and return precise
errors with the op index and reason, including OpenCascade failures on fillet/shell.
Then write grammar/cheatsheet.md (short, for the cached prompt prefix) and 3 worked
example templates in grammar/examples/ (a cradle stand, an L-bracket, a simple enclosure)
that compile. Tests: compile all examples against the ZenScreen and GX10 twins.
```

## P2 — Spike: CadQuery on the GX10 · chat `02 Geometry` · C · Sat 12:45

```
Spike S1 (15 min): give me the exact commands to create a Python 3.12 venv on the GX10
(ARM64 DGX OS) and install cadquery + cadquery-ocp + trimesh, then scripts/spike_cadquery.py
that builds a 100x60x20 box with a 10 mm hole, exports STL, prints volume and bounding box,
and times it. If pip fails on ARM, give the conda-forge fallback.
```

Then:

```
Write twins/models.py (DeviceTwin, ConstraintSheet per CALIPER_02 §7) and twins/library/
gx10.json (150 x 150 x 51 mm). I'll give ZenScreen measurements: [W x H x D mm, USB-C
position(s), mass if known]. Make zenscreen.json from them. Frozen after 12:45.
```

Then (1:30):

```
Build checks/ per CALIPER_02 §8: all 9 checks in order, stopping at the first hard
failure, returning CheckReport with clear human-readable reasons that include numbers
and locations (e.g. "collision 412 mm3 on +X side"). run_checks(template, params, twin,
sheet) must run inside a worker process. Include stability (center of mass inside floor
contact hull) and overhang via trimesh. Tests: a passing cradle, a colliding one, one
blocking a port, one that tips over. Print timing per check.
```

## P3 — Spike: llama-server JSON-schema output · chat `03 Agents` · B · Sat 12:45

```
Spike S2 (15 min): the GX10 serves Qwen3.6-35B-A3B with llama-server at [URL]. Give me commands
to check the server version and its supported structured-output request fields, then
llm/client.py with one async function chat_json(messages, schema, temperature) that uses
the right field for this version, streams, validates with pydantic, retries once.
Test with a tiny schema.
```

Then, with A (Spike S3):

```
Spike S3: using grammar/schema.py, cheatsheet.md and the examples as a shared system
prefix, ask Qwen for DesignTemplates for: "a tray for the GX10", "an L-bracket with two
screw holes", "a cradle stand for the ZenScreen at 70 degrees". Compile each.
Report: schema-valid?, compiles?, checks passed?, tokens, seconds. If Qwen's
reasoning mode adds long thinking, show how to turn it off or cap it for this model.
```

**1:30 GO/NO-GO** per CALIPER_03 §6.

Then (4:00):

```
Build agents/spec_agent.py (request + twin -> ConstraintSheet via chat_json) and
agents/designer.py (shared prefix + strategy hint -> DesignTemplate) and the repair
prompt (template + failure summary -> revised template). Write the prompts to
agents/prompts/*.md. The shared prefix must be byte-identical across designers so llama-server's
prompt cache hits; only the hint and temperature differ, placed at the END.
Also a free-form mode that asks for raw CadQuery Python (for experiment E1 only).
```

## P5 — Search · chat `05 Search` · A · Sat 1:30

```
Build search/sweep.py per CALIPER_02 §9.1: default params first, then Latin hypercube
of K samples, evaluated in a ProcessPoolExecutor (N_WORKERS from env, default 16) with a
5 s per-sample timeout, best passing sample by score, and a failure summary (most common
failing check + closest-to-passing numbers + which params to move). Stream progress via
a callback. Benchmark: samples/second on the ZenScreen cradle example.
```

Then (4:00):

```
Build search/branch_manager.py per CALIPER_02 §9.2: launch N designers with hints from
search/hints.py, send each template to the sweep the moment it arrives (don't wait for
others), launch repairs on failure (max 2 per lineage), keep the GPU batch full by
refilling slots, stop at time budget or K winners. Emit the WebSocket events from §11
through a callback. Log tokens, timings, and GPU/CPU overlap. Script:
scripts/run_task.py --task eval/fit_tasks/01.json --n 16 prints a summary table.
```

## P6 — Backend · chat `02 Geometry` · C · Sat 4:00

```
Build api/ per CALIPER_02 §11–12: FastAPI on :8080, POST /runs, GET /runs/{id},
WS /ws/runs/{id}, GET /designs/{id}/stl, twins routes, SQLite store, telemetry sampler at
2 Hz (llama-server /slots tokens/sec, psutil per-core CPU, nvidia-smi GPU util, memory used),
replay.py (REPLAY=true streams fixtures/demo_run.jsonl with real timings). CORS for the
laptop UI. Test with curl + websocat.
```

## P7 — UI · chat `07 UI` · D · Sat 12:20

```
Build the Caliper UI (Vite + React + TS + Tailwind + react-three-fiber) against
fixtures/sample_events.jsonl first. Look: clean engineering-tool aesthetic, dark,
high contrast, readable from 2 meters, monospace numbers. Components (CALIPER_02 §14):
- RequestForm: device picker, request text, N designers, Run.
- DesignGrid/DesignTile: one tile per designer: hint, status (generating, sweeping,
  repairing, passed, dead), sweep progress bar, first failing reason, small 3D thumbnail.
- Viewer3D: STL of the selected design + the device twin as a translucent ghost at
  device_pose, port keep-out boxes, clearance highlight, orbit controls.
- ReportPanel: every check with value vs. limit, pass/fail.
- ChipDashboard: GPU util + tokens/sec next to per-core CPU bars + checks/sec, timeline.
- ResultsView: charts from GET /results.
Start with layout + Viewer3D loading a sample STL.
```

## P8 — Evaluation · chat `08 Eval` · A · Sat 7:30

```
Build eval/ per CALIPER_04: the 10 fit tasks as JSON (I'll give device measurements),
run_eval.py for E1–E4 with 3 seeds per condition, resume-safe (skip finished rows),
writing runs.jsonl incrementally; metrics.py; figures.py (large fonts for a projector).
Queue order so it runs unattended for ~2 hours: E2, E1, E3, E4. Print an ETA.
```

Sunday (9:30):

```
Here are the results: [paste summary.csv / upload runs.jsonl]. Add bootstrap CIs,
the failure taxonomy chart, and the CADPrompt (E5) runner with normalized Chamfer
distance. Then write the 3 strongest TRUE claims with exact numbers and CIs, the 2 most
important failure findings, and every setup difference vs. the CADCodeVerify paper.
```

## P9 — Diagram pack · chat `09 Diagrams` · D · Sun 9:30

```
Here is our repo tree and the main files: [paste or upload]. Produce the final diagram
set following the diagram rules: L0 context, L1 containers/data flow, L2 inside the
branch manager, a hardware-mapping view (GPU vs CPU cores vs unified memory), sequence
for one run with parallel designers and a repair, ER diagram, candidate state diagram,
and the connection inventory. Must match the code as it exists now. Render each and give
Mermaid source. Then make ONE simplified diagram (≤12 nodes) for the pitch slide.
```

## P10 — Debug (template)

```
Bug: [symptom]
Expected: [what should happen]
Command: [exact command]
Full error: [paste]
Last files changed: [paths]
Most likely cause and the smallest fix. No refactors.
```

## P11 — Scope check (template)

```
It's [time]. Done: [list]. Not done: [list]. Blocked on: [x].
Using CALIPER_03 checkpoints and cut list, what do we cut or simplify? Rank cuts by
judging points lost per hour saved. Be blunt.
```

## P12 — Pitch · chat `12 Pitch` · D + all · Sun 11:00

```
Write our 3:00 pitch using CALIPER_07 structure and ONLY these results: [paste
summary.csv + failures.csv]. Mark real-world facts [VERIFY]. Word counts per section
(~150 words/min). Then the 12 toughest judge questions with answers under 30 words.
```

## P13 — Devpost · chat `12 Pitch` · Sun 12:15

```
Write our Devpost submission using CALIPER_07 §5 sections. Include the Mermaid L1
diagram, the hardware-mapping view, the results table, and run instructions. Flag
anything not verified.
```

## P14 — Final check · chat `00 Kickoff` · Sun 12:00 (Devpost is due 12:30 PM)

```
Pre-submission check. Devpost draft, README, demo video link: [paste]. Check against the
ASUS track requirements and criteria, the Hacker Guide judging criteria, table number
present, ASUS survey done. List anything missing or any claim stronger than our evidence.
```

## Stretch prompts (only after MVP)

**Tree search (B + A):**
```
Implement search/tree.py per CALIPER_02 §9.3: designers emit the first [3] ops, partial
checks (bed fit, cavity holds device), survivors continue with prompt + partial design so
the prefix cache hits. Emit tree events for the UI. Add experiment E6.
```

**Camera → twin (C):**
```
Implement photo-to-twin: the device photographed next to a printed ArUco marker of known
size; OpenCV detects the marker for scale and measures the device's outline; the user
confirms/edits W x H x D and port boxes; save as a DeviceTwin. Runs only on the GX10.
```
