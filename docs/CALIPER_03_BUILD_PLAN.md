# Caliper — Build Plan

## 1. Time budget

| Window | Hours | Use |
|---|---|---|
| Sat 12:00 PM – 10:00 PM on site (minus ~1 h meals) | ~9 | Core build on the GX10 |
| Sat night at home (laptop only, hard stop 1:00 AM) | ~2 | UI polish, charts from exported data, pitch draft, **3D print** |
| Sun 9:00 AM – 12:30 PM on site | 3.5 | Final eval runs, polish, rehearsal, Devpost |
| **Split** | | Core ~60% · Polish ~20% · Pitch/submit ~20% |

**Feature branches merged or abandoned: Sun 10:30 AM. Feature freeze: Sun 11:00 AM. Devpost submitted before 12:30 PM** (that is the deadline; late = not judged). Add the table number. The first plan said 1:00 PM against a 1:30 deadline.

**GX10 rule:** the box only works while we're on site. Anything long (eval sweeps, benchmark runs) is queued to run unattended while people build other things. Before leaving Saturday, export everything needed for home work (STL of the best ZenScreen design, eval results, recorded demo run).

## 2. Roles (collapse if fewer people)

| Role | Owns | Default |
|---|---|---|
| **A — Search & Evaluation** | `search/` (sweep, branch manager), `eval/`, experiments, charts, "evidence" slide | niss |
| **B — Agents & Grammar** | `grammar/` (schema, compiler, expressions, cheat sheet, examples), `agents/` (spec, designer, repair prompts), `llm/client.py` | niss |
| **C — Geometry & Platform** | `checks/`, `twins/`, GX10 setup (llama-server, Python env), `api/`, telemetry, replay | niss |
| **D — UI & Pitch** | `ui/` (grid, 3D viewer, dashboard, results), diagrams export, pitch, Devpost, demo video, 3D print | niss |

- **3 people:** D's UI goes to C after the platform is up; D's pitch work goes to A on Sunday.
- **2 people:** A+B and C+D.
- **Solo:** cut tree search, vision, and the CADPrompt benchmark; keep the fit-task experiments.

Everyone must be able to explain the whole system (the Hacker Guide says teams that can't explain their project won't be placed). There's a drill on Sunday.

## 3. Interfaces frozen at 12:45 PM Saturday

So everyone can build in parallel:
1. `grammar/schema.py` — DesignTemplate, Param, Op types (owner B)
2. `twins/models.py` — DeviceTwin, and the ConstraintSheet model (owner C)
3. `checks/run_checks.py` signature and `CheckReport` (owner C)
4. WebSocket event shapes + `fixtures/sample_events.jsonl` (hand-written fake run so the UI can build immediately) (owner D)

Changing a frozen interface after 12:45 → announce it in the team chat first.

## 4. Timeline

### Saturday

| Time | A — Search & Eval | B — Agents & Grammar | C — Geometry & Platform | D — UI & Pitch |
|---|---|---|---|---|
| 10:00–12:00 | Check-in, opening. **One person at the hardware desk the moment checkout opens.** Measure the ZenScreen with calipers/ruler. No project code. | | | |
| 12:00–12:20 | **All: Prompt P0 (kickoff).** | | | |
| 12:20–12:45 | Write sweep interface stub | `grammar/schema.py` | `twins/models.py`, `CheckReport` | Fake event fixture + UI scaffold |
| 12:45 | **CHECKPOINT 0 — interfaces frozen and pushed** | | | |
| 12:45–1:30 | **SPIKE (all three must pass):** | (S2) llama-server returns schema-valid JSON for a toy schema | (S1) CadQuery builds a box with a hole on the GX10, exports STL | UI: layout + 3D viewer loads an STL |
| | (S3, A+B together) Nano produces DesignTemplates for 3 simple prompts that compile | | | |
| 1:30 | **GO/NO-GO** (see §6) | | | |
| 1:30–4:00 | Sweep (Latin hypercube, process pool, timeouts) | Compiler (all ops), expression evaluator, cheat sheet + 3 worked examples | All 9 geometry checks + ZenScreen and GX10 twins | Design grid + tiles on fake events |
| Lunch 1:30 | Eat at the table | | | |
| 4:00 | **CHECKPOINT 1 — one template → sweep → CheckReports in the terminal for the ZenScreen stand** | | | |
| 4:00–7:00 | Branch manager: N designers, hints, refill, repair loop | Spec agent, designer + repair prompts, free-form CadQuery mode (for experiment E1) | FastAPI + WebSocket + SQLite + telemetry sampler | Wire UI to live WebSocket; report panel; chip dashboard |
| 7:00 | Dinner | | | |
| 7:30 | **CHECKPOINT 2 — full run from the browser: request → grid → winner in the 3D viewer** | | | |
| 7:30–9:30 | Queue experiments E1–E4 to run unattended (see `CALIPER_04`) | Prompt tuning on fit tasks; build the 10 fit tasks with C | Record `fixtures/demo_run.jsonl` (replay mode); twins for 3 more devices | L1 diagram; UI polish |
| 9:30–9:50 | **All: MVP check (Brief §5). Push everything. Export: best ZenScreen STL, eval results, demo recording. Tag `v0-mvp`.** | | | |
| 10:00 | Venue closes. | | | |
| Home | Charts from exported results | Sleep | Sleep | **Start the 3D print**; pitch draft |

### Sunday

| Time | A | B | C | D |
|---|---|---|---|---|
| 9:00–9:30 | **All: standup.** Check overnight print. Pick the 3 numbers for the pitch. | | | |
| 9:30–11:00 | Remaining experiments (E5 CADPrompt, E6 if built); final charts with CIs | Stretch #1: tree search, or fix the worst failure mode | Stretch: camera twin or vision critic; README run instructions | Results view with real numbers; diagram pack (P9); UI polish |
| 10:30 | **Every feature branch merged or abandoned.** | | | |
| 11:00 | **FEATURE FREEZE. Tag `v1-freeze`.** | | | |
| 11:00–11:30 | Record backup demo video (live run + replay) | | | |
| 11:30–12:15 | Devpost draft (P13), then **submit Devpost** with table number, repo link, video link (`docs/SUBMIT.md`). Screenshot confirmation. The deadline is 12:30. | | | |
| 12:15–1:00 | Pitch rehearsal ×3 with a timer (3:00 hard) + "Explain it" drill (§7) | | | |
| 1:00–2:00 | Lunch. Set up the table: GX10 running, UI open on the ZenScreen request, replay ready in a second tab, printed part and ZenScreen on the table. **Complete the ASUS survey.** | | | |
| 2:00 | Judging. Stay at the table. | | | |
| 3:45 | **Return the GX10 to the hardware desk.** | | | |

## 5. Rules while building

1. **Test after every feature.** Every Claude build answer ends with a ≤2-minute test. Run it before moving on.
2. **Commit at least hourly.** Never leave `main` broken for more than 15 minutes.
3. **Replay mode is sacred** once `fixtures/demo_run.jsonl` exists.
4. **Time-box debugging to 20 minutes**, then ask a teammate or cut.
5. **Seeds and fixed task lists** so experiments are comparable.
6. **No invented numbers.** The pitch uses only what `eval/results/` says.

## 6. Go/no-go gates

| Gate | Time | Condition | If no |
|---|---|---|---|
| Spike | Sat 1:30 | S1 CadQuery works on GX10; S2 schema-valid JSON from llama-server; S3 ≥ 2 of 3 simple designs compile | S1 fails → try conda-forge `ocp`, else OpenSCAD backend (apt). S2 fails → validate with pydantic + retry. S3 fails → more examples in prefix, simplify grammar, try a larger model |
| Core loop | Sat 4:00 | Template → sweep → reports in terminal | All hands on it; delay repair loop |
| Live UI | Sat 7:30 | Browser run end to end | Demo uses replay; live run shown in terminal |
| MVP | Sat 9:50 | Brief §5 done + exports saved | Sunday morning goes to MVP gaps, not stretch |

## 7. "Explain it" drill (Sunday 12:15)

Each person answers aloud in under 30 seconds, rotating:
1. What happens between typing the request and seeing a green design?
2. Why can't the model write a broken design?
3. Why does the AI choose shapes but not dimensions?
4. How do you know the part fits?
5. Why is this better on the GX10 than in the cloud?
6. What didn't work, and what did you learn?

## 8. Cut list (cut from the top first)

1. Two-tier Nano/Super
2. Design library examples
3. Vision critic
4. Camera → twin
5. Tree search
6. CADPrompt benchmark (E5)
7. 3D print (viewer becomes the finale)

**Never cut:**
- grammar + compiler
- sweep
- the geometry checks
- the ZenScreen twin
- design grid + 3D viewer
- chip dashboard
- experiments E1–E3
- replay mode
- a rehearsed pitch

## 9. Contingencies

| Problem | Do this |
|---|---|
| Model writes weak designs | More/better worked examples in the cached prefix; more designers; stronger hints; a larger model for repairs |
| Sweep too slow | Lower K, simplify checks order (cheap checks first), fewer workers if memory-bound |
| llama-server + workers run out of memory | Fewer slots or a smaller context; 12 workers |
| Wi-Fi dies at judging | Phone hotspot → else replay mode, said honestly |
| No 3D print | 3D viewer with twin inside + clearance highlight is the finale |
| ZenScreen not available to measure | Use the GX10 itself as the demo device (corner bracket / stacking stand) |
