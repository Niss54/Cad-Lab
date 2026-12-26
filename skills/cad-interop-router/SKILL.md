---
name: cad-interop-router
description: Route CAD files across AutoCAD, SOLIDWORKS, NX, Creo, CATIA, Inventor, Fusion, Rhino, FreeCAD, and Caliper with preflight loss prediction.
---

# Cad-Lab Skill: Multi-CAD Interop Router

## Workflow
1. Call `cad_interop_route(source_app, target_app, intent, target_dwg_version)`.
2. Call `cad_interop_preflight(source_format, target_format, has_pmi, has_feature_history, has_assembly)` BEFORE converting.
3. After conversion, call `cad_interop_compare` to verify actual vs expected fidelity.
4. Always preserve the original native CAD file as authoritative source.
