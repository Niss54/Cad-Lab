# Caliper — Final Architecture (rev A, Sat Oct 10 5:30 PM, repo main @ 845c06e)

Supersedes the model/serving parts of CALIPER_02 after the switch to Qwen3.6-35B-A3B on llama-server and the shift to design review + fix recommendations. Everything else in CALIPER_02 (grammar, checks, twins, CheckReport) still holds.

## The one idea

Every recommendation is a patch the code can apply. The same recommender serves:
- **Review mode** (niss): a person reads the recommendations for an existing design.
- **Auto-fix loop** (niss): the loop applies the top patch, rebuilds, sweeps, re-checks, and keeps it only if the design got better.

Proof (deterministic geometry checks) decides "pass". Opinion (Qwen vision critic) only adds recommendations.

## The loop

```mermaid
flowchart LR
  REQ{{"Request text"}} --> SPEC["Spec agent<br/>Qwen → ConstraintSheet (GPU)"]
  SPEC -- "json_schema: ConstraintSheet" --> REC["Recommender ×16<br/>Qwen → RecommendationSet (GPU)<br/>iter 0: first DesignTemplate"]
  REC -- "PatchOp" --> PATCH["grammar/patch.py<br/>apply_patch (CPU)"]
  PATCH -- "DesignTemplate" --> SWEEP["search/sweep.py<br/>compile + Latin hypercube K=64 (CPU ×16)"]
  SWEEP -- "multiprocessing: param sample" --> CHK["checks/run_checks.py<br/>9 checks vs twin (CPU ×16)"]
  CHK -- "CheckReport" --> CRIT["checks/render.py + critic<br/>4 PNG views → Qwen vision"]
  CRIT -- "verdict + recs" --> JUDGE["search/loop.py judge<br/>fitness, keep best, roll back"]
  JUDGE -- "fail: failure summary + critic notes" --> REC
  JUDGE -- "pass" --> WIN[/"Winner: STL + proof report"/]
  EXIST{{"Existing design (template JSON)"}} -. "review mode enters here" .-> CHK
```

Loop rules:
- ≤ 4 iterations per lineage; a lineage dies after 2 iterations with no gain.
- 16 lineages in parallel; free GPU slots are refilled.
- Fitness order: hard checks passed ↑, total violation ↓ (collision mm³, clearance shortfall, overhang over limit), then objective (least material).
- A patch is kept only if the new version wins on fitness; otherwise undo and try the next recommendation.
- Invalid patch → `PatchError`, failure tag `bad_patch`, next recommendation.

## The contract: grammar/patch.py (FROZEN, built and pushed)

```
RecommendationSet { summary: str (≤200), recommendations: [Recommendation] (1–6, best first) }
Recommendation {
  kind: "fix" | "improve" | "add_feature",
  issue: str (≤200),                # with numbers
  evidence: "check:valid_solid" | "check:bed_fit" | "check:collision" | "check:clearance" | "check:supported"
          | "check:orientation" | "check:retained" | "check:ports_open" | "check:stable" | "check:printable"
          | "check:material"
          | "render:front" | "render:side" | "render:top" | "render:iso" | "spec",
  change: PatchOp,
  expected: str (≤160),
  confidence: number (0–1)          # ordering only
}
PatchOp (discriminated on "action", not "kind", so it can't clash with Recommendation.kind):
  set_param { name, value } | set_range { name, min, max } | add_param { param }
  | replace_op { id, op } | insert_ops { after_id, ops (1–6) } | remove_op { id }
  | set_pose { device_pose }
apply_patch(template, patch) -> DesignTemplate   # raises PatchError(reason); never changes its input
```

As built:
- `set_param` sets the param's default. A value outside [min, max] is clamped, not refused; the returned template's `.notes` says so.
- `set_range` moves the default into the new range if it falls outside (also noted).
- `insert_ops` right after the current output makes the last inserted op the new output (noted); there is no other way to append a feature.
- PatchError for: unknown param or op id, `remove_op` on the output or on an op something still uses, duplicate op ids, refs to later or missing ops, unknown `$params` in expressions, more than 25 ops or 8 params, `set_range` with min > max.
- The returned object is a `PatchedTemplate`, a `DesignTemplate` subclass that only adds `.notes`; it serializes exactly like a DesignTemplate.
- `recommendation_set_json_schema()` is flattened like `design_template_json_schema()` (no `$ref`/`$defs`, anyOf, no discriminator, bounded arrays).

Keep it flat with bounded lists so llama-server can enforce it as a JSON schema.

## Hardware mapping

```mermaid
flowchart LR
  subgraph LAPTOP["Laptop"]
    UI["Caliper UI<br/>React + three.js"]
  end
  subgraph GX10["ASUS GX10 (GB10)"]
    subgraph CP["Control plane · CPU"]
      API["FastAPI :8080<br/>REST + WS /ws/runs/{id}"]
      ORCH["Orchestrator (asyncio)<br/>search/loop.py"]
      TEL["Telemetry 2 Hz"]
    end
    subgraph GPU["Blackwell GPU"]
      LLM["llama-server 127.0.0.1:8001<br/>Qwen3.6-35B-A3B Q4 + mmproj<br/>--parallel 16, json_schema, thinking off"]
    end
    subgraph POOL["16 Arm cores · ProcessPool"]
      COMP["grammar compiler"]
      SW["sweep"]
      CHK["9 checks"]
      REN["renderer"]
    end
    DB[("SQLite caliper.db")]
    FILES[/"artifacts/ STL + PNG"/]
    TW[/"twins/library/*.json"/]
  end
  UI -- "HTTP JSON: RunRequest" --> API
  API -- "WebSocket JSON: events" --> UI
  API --> ORCH
  ORCH -- "OpenAI API + json_schema (+ images)" --> LLM
  LLM -- "ConstraintSheet / DesignTemplate / RecommendationSet" --> ORCH
  ORCH -- "multiprocessing: template + samples" --> POOL
  POOL -- "CheckReport, PNG" --> ORCH
  TW -- "DeviceTwin" --> CHK
  POOL -- "write" --> FILES
  ORCH -- "rows" --> DB
  LLM -. "/metrics (verify on llama-server)" .-> TEL
```

128 GB unified memory holds the weights, the KV cache for 16 slots, and the worker pool together.

## One lineage, one iteration

```mermaid
sequenceDiagram
  autonumber
  participant UI
  participant O as Orchestrator
  participant Q as Qwen (llama-server)
  participant P as CPU pool
  UI->>O: POST /runs {request, device_id, n, mode}
  O->>Q: spec prompt + json_schema ConstraintSheet
  Q-->>O: ConstraintSheet
  par 16 lineages
    O->>Q: shared prefix + hint, schema DesignTemplate
    Q-->>O: template v0
  end
  loop until pass, 4 iterations, or no gain twice
    O->>P: compile + sweep (64 samples)
    P-->>O: CheckReports, best sample
    O->>P: render best (4 views)
    P-->>O: PNGs
    O->>Q: template + report + PNGs, schema RecommendationSet
    Q-->>O: recommendations with patches
    O->>O: apply_patch, score, keep or roll back
    O-->>UI: iteration_done
  end
  O-->>UI: run_done {winners, stl_urls}
```

## Lineage state

```mermaid
stateDiagram-v2
  [*] --> Proposing
  Proposing --> Building: template valid
  Proposing --> Dead: schema retry failed
  Building --> Checking
  Checking --> Passed: all hard checks pass
  Checking --> Critiquing: some check fails
  Critiquing --> Patching: recommendations ready
  Patching --> Building: patch applied
  Patching --> Patching: patch rejected or scored worse, try next
  Patching --> Dead: 4 iterations or 2 with no gain
  Passed --> [*]
  Dead --> [*]
```

## New connections

| # | From | To | Protocol | Payload | Sync? | Failure → handling |
|---|---|---|---|---|---|---|
| 11 | Orchestrator | llama-server :8001 | OpenAI chat + JSON schema (+ base64 images) | template + report + PNGs → RecommendationSet | Async ×16 | Invalid JSON → retry once → lineage keeps last version and skips this iteration |
| 12 | Loop | grammar/patch.py | In-process | PatchOp | Sync | PatchError → tag `bad_patch`, try next recommendation |
| 13 | Loop | Renderer (pool) | multiprocessing | best solid + twin → 4 PNG | Async | Timeout → critic skipped, numeric recs only |

## Frozen interface change (announce in team chat first)

Two new WebSocket events in `api/events.py` and `fixtures/sample_events.jsonl`:
- `recommendations_ready { designer_id, iteration, recs }`
- `iteration_done { designer_id, iteration, report, png_urls, kept }`

## Evaluation in final form

Keep E1 (grammar vs free-form), E2 (template vs + sweep), E3 (N lineages). Promote E7 to the headline loop experiment: pass rate by iteration, numeric recommendations vs "it failed, try again". Stretch E8: critic on vs off. Cut E4, E5, E6.

## Open decisions

1. Existing-design input: template JSON for the demo; STL review is text-only, stretch.
2. Done: the docs and `.env.example` now say Qwen3.6-35B-A3B on llama-server, with `LLM_URL=http://127.0.0.1:8001`.
3. Does llama-server reuse the shared prefix across slots? [VERIFY] before pitching "16 designers cost about one".
4. Exact JSON-schema request field on this llama-server build. [VERIFY]
5. Owner for `checks/run_checks.py` tonight (critical path).
