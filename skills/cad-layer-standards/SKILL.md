---
name: cad-layer-standards
description: Organize CAD entities into standardized AIA/ISO layers with consistent ACI colors and roles.
---

# Cad-Lab Skill: CAD Layer Standards

| Layer | ACI Color | Purpose |
|---|---:|---|
| `A-WALL` | 7 | Exterior and interior walls (with `height_mm` for 2D→3D extrusion) |
| `S-COLS` | 1 | Structural columns |
| `A-DOOR` | 3 | Door leaves and 90° swing arcs |
| `A-WINDOW` | 4 | Window frames and glazing lines |
| `A-FURN` | 8 | Furniture, kitchen counters, and bathroom fixtures |
| `A-DIMS` | 5 | Dimension lines, extension ticks, and mm labels |
| `A-TEXT` | 2 | Room names and area callouts (`m²`) |
| `G-TITL` | 7 | Sheet border, title block, north arrow, and legends |

## Verification
Run `cad_validate_drawing` after edits — never leave architectural geometry dumped on layer `0` or undefined layers.
