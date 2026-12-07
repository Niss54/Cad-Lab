# Caliper — notes for Claude Code

Caliper is our entry in the ASUS Local AI track (UCSC AI Hackathon, Oct 10–11, 2026). It is a local multi-agent CAD system on the ASUS Ascent GX10 that designs stands, mounts, brackets and enclosures that are proven to fit real devices:
- LLM designers (Qwen3.6-35B-A3B on llama-server) write parametric designs in a JSON CAD grammar, enforced by constrained decoding.
- A CPU parameter sweep tunes the dimensions.
- A deterministic CadQuery/OpenCascade checker proves the fit against a device twin and feeds exact numbers back for repair.

## Source of truth

Read the relevant file in `docs/` before building anything:
- `docs/CALIPER_02_SYSTEM_DESIGN.md` — architecture, schemas, checks, search, API, events, repo layout. Use its exact module, schema and field names.
- `docs/CALIPER_08_FINAL_ARCHITECTURE.md` — the fix loop, review mode and the patch contract; it replaces CALIPER_02's model and serving parts.
- `docs/ARCHITECTURE.md` — the system as built, with diagrams, and where the code differs from CALIPER_08.
- `docs/CALIPER_03_BUILD_PLAN.md` — checkpoints, cut list.
- `docs/CALIPER_04_EVALUATION_PLAN.md` — experiments E1–E4.
- `docs/CALIPER_01_PROJECT_BRIEF.md` — the five core features.

If a task conflicts with these docs, say so in one line and ask which wins.

## Ownership

- **niss** owns the entire codebase: `grammar/`, `llm/`, `agents/`, `search/`, `eval/`, `twins/`, `checks/`, `api/`, `ui/`, `fixtures/`, GX10 setup, and `docs/diagrams/`.

Before editing a module, read its interface and contract docs above.

## Frozen interfaces (do not change without saying so LOUDLY at the top of your answer)

- `grammar/schema.py` — DesignTemplate, Param, Op types
- `twins/models.py` — DeviceTwin, ConstraintSheet
- `checks/report.py` (CheckReport) and the `run_checks(template, params, twin, sheet)` signature
- WebSocket event shapes and `fixtures/sample_events.jsonl`

## Conventions

- Units are mm and degrees.
- Twin frame: origin at the center of the device's bottom face, +Z up.
- Twin axes: X = width, Y = thickness (front to back), Z = height as the device stands.
- Port `center_uv`: the port center in twin coordinates along the face's other two axes, in XYZ order (±X face: y, z; ±Y face: x, z; ±Z face: x, y).
- `box` with `centered: true`: `at` is the box center.
- `device_pose`: rotate the device first, then move it to `at`.
- `device_pose.rotate_deg` is applied around world X first, then Y, then Z.
- `rotate` op: turns around a world axis through the origin.
- `@dev.x/@dev.y/@dev.z` in expressions read `DeviceTwin.bbox_mm()`; `@clear` reads `ConstraintSheet.clearance_mm`.
- Config only from `.env` (see `.env.example`). Never commit `.env`.
- llama-server runs Qwen3.6-35B-A3B on the GX10 at `http://127.0.0.1:8001/v1` (tmux session `qwen`, started by `scripts/start_qwen.sh`). Do not start, stop or restart it unless asked; keep it running for active jobs.

## Code rules

- Python 3.12, type hints, pydantic v2, asyncio for orchestration, `ProcessPoolExecutor` for geometry.
- Frontend: Vite + React + TypeScript + Tailwind + react-three-fiber.
- The GX10 is ARM64 Linux (DGX OS). Prefer packages with ARM64 wheels; if unsure, say so and give a fallback.
- Never execute model-written Python in the main path. Designs go through the grammar compiler only. The free-form CadQuery mode (experiment E1 only) runs in a separate process with no network, a timeout and a memory cap.
- Every LLM output is validated with pydantic: one retry, then mark failed.
- Every geometry evaluation runs in a separate process with a timeout.
- Never break replay mode (`REPLAY=true` + `fixtures/demo_run.jsonl`).
- Never invent results. Numbers in docs or the UI come only from `eval/results_final/`. README.md, docs/DEVPOST.md and docs/PITCH.md quote `CLAIMS.md` through `python scripts/sync_claims.py`; run it after `python eval/build_final.py` and don't retype a number.

## Comment style (important)

- Short, plain comments that say what a part does in everyday words. Only where they help.
- No banner or divider lines (no rows of `=`, `-`, `#`, `*`), no section-header comment blocks.
- No long docstrings: one short line or none.
- Good: `# skip samples that took too long`
- Bad: `# ===== Geometry Validation Module =====`

## How to work

1. Build the smallest testable piece, then stop.
2. End every task with:
   - **Run:** exact commands
   - **Expect:** what the output should look like
   - **If it fails:** most likely cause
3. Run the test yourself before saying it's done.
4. When a test passes: commit and push.
   - `git pull --rebase` first.
   - Two Claude Code sessions share this folder, so `git add` only the files you changed. Never `git add -A` or `git add .`.
   - Small commits with clear messages.
   - Never force-push, never leave `main` broken.
5. Debugging: find the most likely cause and make the smallest fix. No refactors while debugging.

## Setup on the GX10

```bash
python3.12 -m venv ~/caliper-venv
source ~/caliper-venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m pytest -q
```
