---
name: cad-2bhk-architect
description: Generate a complete, properly layered 2BHK architectural floor plan (DXF R2000) with doors, windows, columns, furniture, dimensions, and room area schedule.
---

# Cad-Lab Skill: 2BHK Architectural Floor Plan

## Workflow
1. Always preview first using `cad_create_2bhk_floorplan` with `dry_run: true` to confirm footprint (`width_mm`, `depth_mm`), room areas, and zero validation errors.
2. Execute `cad_create_2bhk_floorplan` with `dry_run: false` and `out_dxf: "artifacts/demo_2bhk/floorplan_2bhk.dxf"`.
3. Immediately call `cad_validate_drawing` to confirm `errors == 0`.
4. Optionally chain `cad_extrude_2d_to_3d` (`.obj`) and `cad_export_sheet_svg` (A3 sheet).
5. If user dislikes the layout, call `cad_undo_last` and confirm `verified: true` with exact entity delta.

## Hard Rules
- Minimum footprint: `7000 mm × 6000 mm`.
- Output format: **DXF R2000 (`AC1015`)** with official `$INSUNITS = 4` (mm). Never emit legacy R12 (`AC1009`).
- Keep every entity on its semantic layer (`A-WALL`, `S-COLS`, `A-DOOR`, `A-WINDOW`, `A-FURN`, `A-DIMS`, `A-TEXT`).
