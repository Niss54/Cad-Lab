# Caliper — System Design

Source of truth for architecture, schemas and interfaces. If code and this file disagree, fix one on purpose and say which.

The model and serving rows were updated on Oct 11 after the switch to Qwen3.6-35B-A3B on llama-server. `CALIPER_08_FINAL_ARCHITECTURE.md` covers the fix loop and review mode, and `ARCHITECTURE.md` shows the system as built.

---

## 1. Hardware facts we design around (ASUS Ascent GX10)

| Fact | Design consequence |
|---|---|
| NVIDIA GB10 Grace Blackwell: 20-core Arm v9.2 CPU + Blackwell GPU | Use ARM64-compatible packages only; verify installs in the first hour |
| 128 GB unified LPDDR5x, shared by CPU and GPU | LLM + cache + CPU worker pool share one memory budget; llama-server's weights and its 16 slots of context have to leave room for the geometry workers |
| 273 GB/s memory bandwidth | Token generation is bandwidth-bound → batching many designers is nearly free per step |
| ~1 PFLOP FP4 | Prompt processing is fast; long shared prefixes are cheap once cached |
| DGX OS (Ubuntu-based) | Serve the LLM with llama.cpp's llama-server (`~/llama.cpp/build/bin/llama-server`), in tmux session `qwen` (`scripts/start_qwen.sh`) |

## 2. Tech stack

| Layer | Choice | Notes |
|---|---|---|
| LLM | Qwen3.6-35B-A3B (GGUF, `UD-Q4_K_XL`, with its vision projector `mmproj-F16.gguf`) | Thinking is off (`--reasoning-budget 0`) |
| Serving | llama-server, OpenAI-compatible API on 127.0.0.1:8001 | `--parallel 16 -c 262144`: 16 slots, up to 16384 tokens each. The designers share one prompt prefix so the prompt cache can reuse it |
| Constrained decoding | llama-server enforces a JSON Schema sent as `response_format` (`json_schema`) | Wrapped in `llm/client.py`. Schemas are flattened (no `$ref`, bounded arrays) so the server can enforce them |
| CAD kernel | CadQuery on OpenCascade (`cadquery` + `cadquery-ocp`, ARM64 Linux wheels exist for Python 3.11–3.14) | Python 3.12 in a venv on the GX10 |
| Mesh analysis | trimesh + numpy | Overhang, volume, exports |
| Parallel checks | `concurrent.futures.ProcessPoolExecutor`, 16 workers, per-task timeout | Leave 4 cores for llama-server, API, OS |
| Backend | FastAPI + WebSocket on :8080 | |
| Storage | SQLite + STL files on disk | |
| Telemetry | llama-server `/slots` (tokens decoded per slot), `psutil` per-core CPU, `nvidia-smi` GPU utilization | |
| Frontend | Vite + React + TypeScript + Tailwind, three.js via react-three-fiber (STL viewer) | Runs on a laptop and points at the GX10 over LAN |

## 3. L0 — Context

```mermaid
flowchart LR
  U["Designer / engineer"]
  C["Caliper on ASUS GX10<br/>(fully local)"]
  P["3D printer<br/>(optional)"]
  U -- "device twin + request" --> C
  C -- "verified designs, STL,<br/>reasons, charts" --> U
  U -- "STL file" --> P
```

## 4. L1 — Containers and data flow

```mermaid
flowchart LR
  subgraph LAPTOP["Laptop browser (or ZenScreen)"]
    UI["Caliper UI<br/>Vite + React + three.js"]
  end

  subgraph GX10["ASUS GX10"]
    subgraph API["Control plane: FastAPI :8080"]
      REST["REST routes"]
      WS["WebSocket /ws/runs/{id}"]
      ORCH["Run orchestrator"]
      TEL["Telemetry sampler<br/>2 Hz"]
    end
    subgraph AGENTS["Agents (asyncio tasks)"]
      SPEC["Spec agent"]
      BM["Branch manager<br/>designers + repair"]
    end
    subgraph LLMS["Inference"]
      LLM["llama-server :8001<br/>Qwen3.6-35B-A3B<br/>prompt cache + JSON-schema decoding"]
    end
    subgraph CPU["CPU worker pool (16 Arm cores)"]
      COMP["Grammar compiler<br/>JSON ops → CadQuery solid"]
      SWEEP["Parameter sweep"]
      CHK["Geometry checker<br/>OpenCascade + trimesh"]
    end
    subgraph DATA["Storage"]
      DB[("SQLite caliper.db")]
      FILES[/"artifacts/ STL + PNG"/]
      TW[/"twins/*.json"/]
    end
  end

  UI -- "HTTP JSON: RunRequest" --> REST
  REST --> ORCH
  ORCH --> SPEC
  SPEC -- "OpenAI API + JSON schema:<br/>ConstraintSheet" --> LLM
  ORCH --> BM
  BM -- "N parallel requests, shared prefix,<br/>JSON schema: DesignTemplate" --> LLM
  BM -- "DesignTemplate" --> SWEEP
  SWEEP -- "param sample" --> COMP
  COMP -- "solid" --> CHK
  TW -- "device twin" --> CHK
  CHK -- "CheckReport" --> SWEEP
  SWEEP -- "best sample + failure summary" --> BM
  BM -- "repair request with numbers" --> LLM
  CHK -- "STL, PNG" --> FILES
  BM -- "rows" --> DB
  ORCH -- "events" --> WS
  TEL -- "telemetry events" --> WS
  WS -- "JSON events" --> UI
  UI -- "GET STL" --> REST
  REST -- "read" --> FILES
  LLM -- "JSON /slots" --> TEL
```

## 5. Connection inventory

| # | From | To | Protocol | Payload | Sync? | Failure → handling |
|---|---|---|---|---|---|---|
| 1 | UI | REST | HTTP JSON | `RunRequest` | Sync | API down → UI banner, demo switches to replay |
| 2 | WS | UI | WebSocket JSON | `Event` (§11) | Async push | Disconnect → UI reconnects, requests `GET /runs/{id}` to resync |
| 3 | Spec agent | llama-server | OpenAI chat API + JSON schema | prompt → `ConstraintSheet` | Sync | Invalid → retry once → show form for manual edit |
| 4 | Branch manager | llama-server | OpenAI chat API + JSON schema, streamed | shared prefix + hint → `DesignTemplate` | Async ×N | Timeout 90 s → designer marked failed, slot refilled |
| 5 | Branch manager | CPU pool | Python multiprocessing | template + param samples | Async futures | Worker timeout 5 s per sample → sample marked failed |
| 6 | Checker | Twin files | File read | `DeviceTwin` | Sync | Missing twin → run refuses to start |
| 7 | Checker | Artifacts | File write | STL, PNG | Sync | Disk error → report still returned, viewer shows "no mesh" |
| 8 | Telemetry | llama-server | HTTP JSON (`/slots`) | tokens decoded per slot | Poll 2 Hz | Unreachable → gauges grey out |
| 9 | Orchestrator | SQLite | In-process | runs, designs, samples, reports | Sync | Write error → retry, never blocks the run |
| 10 | UI | REST | HTTP | `GET /designs/{id}/stl` | Sync | 404 → viewer placeholder |

## 6. The CAD grammar (core differentiator)

Designers never write Python. They output a **DesignTemplate** JSON that llama-server's JSON-schema decoding forces to match this schema, token by token. Our compiler turns it into CadQuery.

### 6.1 DesignTemplate

```
DesignTemplate {
  strategy: str                      # e.g. "cradle with rear brace"
  params: [Param]                    # 1–8 tunable dimensions
  device_pose: { at: [Val, Val, Val], rotate_deg: [Val, Val, Val] }   # where the device sits
  ops: [Op]                          # 1–25 operations, in order
  output: str                        # id of the final solid
}
Param { name: str (^[a-z_]{1,16}$), min: number, max: number, default: number, unit: "mm" | "deg" }
Val   = number | expression string
```

**Expressions** (`Val` strings) are evaluated by a safe evaluator that allows only numbers, `+ - * / ( )`, parameters (`$wall`), twin references (`@dev.x`, `@dev.y`, `@dev.z`, `@clear`) and `min`/`max`. Example: `"@dev.x + 2*$wall + 2*@clear"`. Twin references let designs adapt to the device automatically.

### 6.2 Operations (discriminated by `op`)

| op | Fields | CadQuery mapping |
|---|---|---|
| `box` | id, size [x,y,z], at [x,y,z], centered: bool | `Workplane().box()` + translate |
| `cylinder` | id, radius, height, axis X/Y/Z, at | `Workplane().cylinder()` |
| `polygon_extrude` | id, plane XY/XZ/YZ, points [[u,v]…] (3–16), height, at | `polyline().close().extrude()` |
| `hole` | id, target, at, radius, depth, axis | cut a cylinder |
| `union` / `cut` / `intersect` | id, a, b | boolean ops |
| `fillet` / `chamfer` | id, target, selector (from the whitelist below), radius | `.edges(sel).fillet()` |
| `shell` | id, target, face selector, thickness | `.faces(sel).shell()` |
| `translate` / `rotate` / `mirror` | id, target, vector / axis + deg / plane | transforms |

Edge/face selector whitelist (CadQuery string selectors): `>Z`, `<Z`, `>X`, `<X`, `>Y`, `<Y`, and the "parallel to axis" selectors for X, Y, Z (pipe character followed by the axis letter).

The compiler checks references (`target`, `a`, `b` must be earlier ids) and reports precise errors ("op 7 fillet: OpenCascade failed, radius 3.0 > edge length"). That error goes to the repair agent.

**Why:** valid-instruction rate near 100%, no arbitrary code execution, fewer tokens per design than free-form CadQuery.

## 7. Other schemas

### 7.1 ConstraintSheet (spec agent output, JSON schema enforced)
```
ConstraintSheet {
  part_type: "stand" | "mount" | "bracket" | "enclosure" | "clip",
  device_id: str,
  orientation: { tilt_deg: number | null, face_up: "+X"|"-X"|"+Y"|"-Y"|"+Z"|"-Z" },
  clearance_mm: number (default 0.3),
  min_wall_mm: number (default 1.6),
  bed_mm: [220, 220, 250],
  open_ports: [str],
  must_be_stable: bool,
  max_overhang_frac: number (default 0.10),
  objective: "min_material" | "max_wall",
  notes: str
}
```

### 7.2 DeviceTwin (`twins/*.json`)
```
DeviceTwin {
  id, name, mass_g,
  body: [ { shape: "box" | "cylinder", size or radius/height, at } ],   # union of primitives
  ports: [ { id, face: "+X"|..., center_uv: [u, v], size_wh: [w, h], keepout_depth_mm } ],
  support_face: "-Z"           # the face that rests on a stand
}
```
Library to start: `zenscreen` (measured at venue), `gx10` (150 × 150 × 51 mm), plus 2–3 others measured with calipers (phone, webcam, USB hub).

### 7.3 CheckReport
```
CheckReport {
  design_id, sample_id, params: {name: value},
  valid_solid: bool, bbox_mm: [x,y,z], bed_ok: bool,
  collision_mm3: number, min_clearance_mm: number,
  ports_blocked: [str], supported: bool, stable: bool,
  overhang_frac: number, volume_mm3: number, grams_est: number,
  passed: bool, reasons: [str], score: number
}
```

## 8. Geometry checks (deterministic, CPU)

Run in order; stop at the first hard failure to save time.

| # | Check | How | Pass rule |
|---|---|---|---|
| 1 | Valid solid | Compile ops; OpenCascade `isValid()`; exactly one solid | true |
| 2 | Bed fit | Bounding box | ≤ `bed_mm` |
| 3 | No collision | Volume of (part ∩ device twin placed at `device_pose`) | ≤ 1 mm³ (touching allowed, no penetration) |
| 4 | Clearance | Enclosures/clips: min distance between part and twin on fit faces (`BRepExtrema_DistShapeShape`) | ≥ `clearance_mm` |
| 5 | Supported | Stands/mounts: distance between the twin's support face and the part | ≤ 0.5 mm over a meaningful area |
| 6 | Ports open | Volume of (part ∩ each port keep-out box) | ≤ 1 mm³ each |
| 7 | Stable | Combined center of mass (part volume × PLA density + device mass) projected onto the floor lies inside the convex hull of the part's floor contact | inside, with a margin |
| 8 | Printable | trimesh: area fraction of downward-facing surfaces steeper than 45° from vertical, excluding the bed face | ≤ `max_overhang_frac` |
| 9 | Material | Volume → grams estimate (PLA ≈ 1.24 g/cm³, note solid vs. infill) | score only |

`score` = objective (least material or thickest walls) among samples that pass everything.

## 9. Search

### 9.1 Parameter sweep (per template, CPU)
1. Evaluate the template's `default` params first.
2. Latin hypercube sample of `K` param sets (start K = 64; tune by measured speed).
3. Evaluate in the 16-worker pool with a 5 s timeout per sample.
4. Keep the passing sample with the best score.
5. If none pass, build a **failure summary**: most common failing check + the numbers closest to passing ("best sample: collision 38 mm³ on +X face; increase `inner_w` or move device_pose.x").

### 9.2 Branch manager (GPU + CPU overlap)
- Launch N designers (default 16) at once. All share one prefix: system prompt + grammar cheat sheet + 3 worked examples + device twin + constraint sheet. Each gets a different **strategy hint** from a list (cradle, L-bracket, clip-on lip, slot base, two rails, minimal frame, solid wedge, rear brace…) and a temperature from 0.6–1.0.
- When a template arrives, send it to the sweep immediately. Don't wait for the other designers.
- When a sweep fails, launch a **repair** request: same prefix + the template + the failure summary. Max 2 repairs per lineage.
- Keep the GPU batch full: when a designer finishes, start a new designer or a repair in its slot.
- Stop when time budget ends (default 90 s) or K winners found (default 3).

### 9.3 Stretch: design tree search
Designers emit only the first ops (e.g. the base). Partial geometry is checked (bed fit, cavity holds device). Survivors continue: the request is "prefix + partial design," so llama-server can reuse the cached prefix. The UI shows the tree with pruned branches greyed out.

## 10. Sequence — one run

```mermaid
sequenceDiagram
  autonumber
  participant UI
  participant O as Orchestrator
  participant S as Spec agent
  participant B as Branch manager
  participant V as llama-server
  participant P as CPU pool
  UI->>O: POST /runs {request, device_id, n}
  O->>S: build constraint sheet
  S->>V: chat + JSON schema ConstraintSheet
  V-->>S: ConstraintSheet
  O-->>UI: event spec_ready
  O->>B: start search
  par N designers
    B->>V: shared prefix + hint, JSON schema DesignTemplate
    V-->>B: DesignTemplate
  end
  B->>P: compile + sweep template
  P-->>B: CheckReports stream
  B-->>UI: events sweep_progress, candidate_passed
  alt no sample passed
    B->>V: repair: template + failure summary
    V-->>B: repaired DesignTemplate
    B->>P: sweep again
  end
  B-->>O: winners
  O-->>UI: event run_done with STL links
```

## 11. API and events

| Method | Path | Body / returns |
|---|---|---|
| POST | `/runs` | `{request, device_id, n_designers, time_budget_s, mode: "grammar" or "freeform"}` → `{run_id}` |
| GET | `/runs/{id}` | run, designs, best reports |
| WS | `/ws/runs/{id}` | event stream |
| GET | `/designs/{id}/stl` | STL file |
| GET | `/twins` / POST `/twins` | list / create from measurements |
| GET | `/telemetry` | latest sample |

WebSocket events (models in `api/events.py`, a fake 16-designer run in `fixtures/sample_events.jsonl`). Every event has `type`, `run_id` and `t` (seconds since the run started), discriminated on `type`:

| type | payload |
|---|---|
| `spec_ready` | `sheet` (ConstraintSheet) |
| `designer_started` | `designer_id`, `hint` |
| `template_ready` | `designer_id`, `template` (DesignTemplate) |
| `compile_failed` | `designer_id`, `error` |
| `sweep_progress` | `designer_id`, `evaluated`, `passed`, `total` |
| `candidate_passed` | `designer_id`, `design_id`, `report` (CheckReport), `stl_url` |
| `repair_started` | `designer_id`, `summary`, `attempt` (1 or 2) |
| `designer_dead` | `designer_id`, `reason` (no repairs left, or invalid output after retry) |
| `run_done` | `winners` (design ids) |
| `telemetry` | `gpu_util` (%), `tok_per_s`, `cpu_cores[]` (% per core), `checks_per_s`, `mem_used_gb` |

CheckReport fields for checks that didn't run are `null`.

## 12. Data model

```mermaid
erDiagram
  RUN ||--o{ DESIGN : has
  DESIGN ||--o{ SAMPLE : swept_into
  SAMPLE ||--|| REPORT : checked_by
  RUN {
    text id PK
    text request
    text device_id
    text constraint_json
    text mode
    int n_designers
    text started_at
  }
  DESIGN {
    text id PK
    text run_id FK
    text parent_id
    text hint
    text template_json
    int tokens
    real gen_seconds
    text status
  }
  SAMPLE {
    text id PK
    text design_id FK
    text params_json
  }
  REPORT {
    text sample_id PK
    int passed
    real score
    text report_json
    text stl_path
  }
```

## 13. Candidate lifecycle

```mermaid
stateDiagram-v2
  [*] --> Generating
  Generating --> CompileFailed: compiler error
  Generating --> Sweeping: template valid
  CompileFailed --> Repairing: repairs left
  CompileFailed --> Dead: no repairs left
  Sweeping --> Passed: some sample passes all checks
  Sweeping --> SweepFailed: no sample passes
  SweepFailed --> Repairing: repairs left
  SweepFailed --> Dead: no repairs left
  Repairing --> Generating
  Passed --> [*]
  Dead --> [*]
```

## 14. Repo layout

```
caliper/
  README.md
  pyproject.toml
  .env.example                 # LLM_URL, MODEL_NAME, N_WORKERS, ARTIFACT_DIR
  grammar/   schema.py compile.py exprs.py cheatsheet.md examples/
  twins/     models.py library/zenscreen.json library/gx10.json
  checks/    geometry.py stability.py printability.py run_checks.py
  search/    sweep.py branch_manager.py hints.py repair.py tree.py
  agents/    spec_agent.py designer.py prompts/
  llm/       client.py
  api/       main.py ws.py store.py telemetry.py replay.py
  eval/      fit_tasks/ cadprompt/ run_eval.py metrics.py figures.py results/
  ui/        (Vite React TS) src/components/
             RequestForm.tsx DesignGrid.tsx DesignTile.tsx Viewer3D.tsx
             ReportPanel.tsx ChipDashboard.tsx ResultsView.tsx
  fixtures/  demo_run.jsonl
  scripts/   spike_cadquery.py spike_llm_schema.py spike_designs.py
  docs/diagrams/
  tests/
```

## 15. Failure handling

| Failure | Handling |
|---|---|
| Model writes poor designs | More worked examples in the cached prefix; more designers; repair loop; try a larger model |
| JSON-schema request field differs by server version | Wrapped in `llm/client.py` (`response_format` json_schema on llama-server) |
| OpenCascade hangs on a weird solid | Per-sample 5 s timeout in a separate process; kill and mark failed |
| Fillet/shell fails | Compiler returns the exact op and reason; repair agent gets it |
| Memory pressure (llama-server + 16 workers) | Fewer slots or a smaller context; reduce workers to 12 |
| Wi-Fi or live run fails during judging | `REPLAY=true` plays `fixtures/demo_run.jsonl` with real recorded results |
