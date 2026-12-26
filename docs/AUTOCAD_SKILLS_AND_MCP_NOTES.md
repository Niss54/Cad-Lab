# Reference AutoCAD Skill & MCP Repo Study Notes

Notes extracted from inspecting all 4 reference GitHub repositories on 2026-12-27 and how **Cad-Lab** adapts each engineering pattern.

---

## 1. `salahkhafaga1/AutoCAD-Skill`
- **Structure observed:** `skill/engineering_agent/`, `tools/` (`ref_extract.py`, `ref_inspect.py`, `ref_ocr.py`, `ref_search.py`), `docs/`, `installer/`, `tests/`.
- **Key lesson adapted:** Pair agent instructions with **deterministic local inspection scripts/tools** so the agent reads real file contents instead of guessing dimensions or specifications.

## 2. `autodesk-platform-services/skills`
- **Structure observed:** Modular per-workflow skill library (`skills/<name>/SKILL.md`), including `acad-dotnet`, `acad-arx-wizard`, `acad-cuix-builder`, `aps-automation`, `aps-cloud-batch-processing`, `aps-data-management`, `aps-model-derivative`, `aps-model-data-extraction`, `aps-viewer`, `aps-mcp-server`, `evals/`.
- **Key lesson adapted:** Keep **one focused `SKILL.md` per engineering workflow** inside `skills/` instead of one giant monolithic prompt. Cad-Lab ships 10 dedicated CAD workflow skills.

## 3. `erik-blasko/autocad-mcp`
- **Architecture observed:** Local stdio MCP server attaching to running AutoCAD over COM/AutoLISP (110 tools across Drawings, Create, Modify, Query/Measure, Layers, Blocks, Layouts/PDF, References, Cleanup, `run_lisp`).
- **Two killer safety patterns adapted into `cad_mcp/`:**
  1. **`dry_run`** preview before writing geometry.
  2. **Per-tool-call Undo** so agents can safely roll back a mistake in one call.

## 4. `OrygnsCode/autocad-mcp`
- **Architecture observed:** Runs inside AutoCAD via a local named pipe + plugin to manipulate **engineering data** (Plant 3D P&ID/piping specs, databases, connectivity) rather than dumb lines alone.
- **Key lesson adapted into `cad_mcp/` & `cad_studio/`:**
  1. **Semantic CAD objects** (walls with heights, structural columns, rooms with area schedules, doors/windows) instead of raw unlabeled lines.
  2. **Verified Undo** — `cad_undo_last` checks and reports the exact entity count delta after rollback rather than blindly assuming success.

---

## Note on Licensing
All 4 repos were studied for **architectural patterns only**. `cad_studio/`, `cad_mcp/`, and `skills/` in Cad-Lab are cleanly original MIT-licensed implementations by **niss** (zero closed-source code copied).
