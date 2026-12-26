---
name: cad-revision-diff
description: Compare two DXF/DWG/STEP/CAD revisions to detect entity deltas, layer changes, unit drift, and information loss.
---

# Cad-Lab Skill: Revision Diff & Loss Ledger

## Tools
- 2D DXF drawings: `cad_diff_drawings(rev_a, rev_b)` (SHA-256, entity counts, layer delta, entity-type delta).
- Cross-format / 3D CAD: `cad_interop_compare(source_file, converted_file)` (Canonical CAD-IR + CAD Information Loss Ledger).
- Always report `25.4×` mm/inch drift warnings and distinguish `preserved`, `modified`, `lost`, `reconstructed`, and `unverified`.
