---
name: cad-geometry-validator
description: Audit CAD drawings and 3D meshes for overlapping/duplicate geometry, zero-length entities, invalid radii, float32 precision drift, and watertightness.
---

# Cad-Lab Skill: Geometry Validator

## Tools
- Active drawing: `cad_validate_drawing` (`ZERO_LENGTH_LINE`, `DUPLICATE_LINE`, `INVALID_RECT`, `DUPLICATE_RECT`, `INVALID_RADIUS`, `UNKNOWN_LAYER`).
- On-disk files (`.stl`, `.obj`, `.3mf`, `.step`, `.dxf`, `.dwg`, `.json`): `cad_profile_file` (automatically runs compiled Rust `cad_fast_rs` + C++20 `cad_sidecar` on binary STL!).
- Never auto-delete duplicate geometry on an authoritative source file; report findings and apply cleanup only to a working copy after approval.
