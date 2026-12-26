---
name: cad-2d-to-3d-extrusion
description: Convert 2D layered architectural DXF/floor-plan drawings into 3D Wavefront OBJ meshes with floor slabs and wall heights.
---

# Cad-Lab Skill: 2D → 3D Extrusion

## Workflow
1. Ensure walls and columns reside on `A-WALL` and `S-COLS` with valid positive widths/heights (`cad_validate_drawing`).
2. Call `cad_extrude_2d_to_3d` with `wall_height_mm` (default `3000`) and `slab_thickness_mm` (default `150`) and `out_obj`.
3. Optionally profile the resulting mesh with `cad_profile_file`.
4. Note clearly that OBJ is a tessellated visualization mesh, not a parametric B-Rep solid.
