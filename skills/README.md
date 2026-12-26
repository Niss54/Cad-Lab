# Cad-Lab CAD Skills Library

Modular, workflow-specific `SKILL.md` library so any AI agent (**Claude Code, Codex, Gemini, Cursor**) can execute end-to-end CAD engineering workflows through **`cad_mcp`** + **`cad_studio`** + **`perf`** + **`interop`** + **`verify`** + **`collab`**.

```
AI Agent (Codex / Gemini / Claude)
        ↓
skills/<workflow>/SKILL.md
        ↓
cad_mcp (JSON-RPC 2.0 stdio MCP Server)
        ↓
cad_studio / perf / interop / verify / collab / native Rust & C++
```

| Skill | Workflow |
|---|---|
| [cad-2bhk-architect](cad-2bhk-architect/SKILL.md) | Prompt → complete layered 2BHK DXF floor plan + room schedule |
| [cad-layer-standards](cad-layer-standards/SKILL.md) | AIA/ISO layer conventions (`A-WALL`, `S-COLS`, `A-DOOR`, `A-WINDOW`, `A-FURN`, `A-DIMS`, `A-TEXT`, `G-TITL`) |
| [cad-2d-to-3d-extrusion](cad-2d-to-3d-extrusion/SKILL.md) | Convert 2D architectural/wall drawings into 3D Wavefront `.obj` models |
| [cad-geometry-validator](cad-geometry-validator/SKILL.md) | Catch overlapping/duplicate segments, zero-length entities, invalid radii & missing units |
| [cad-revision-diff](cad-revision-diff/SKILL.md) | Compare two DXF/DWG/STEP revisions & produce semantic Information Loss Ledger |
| [cad-technical-sheets](cad-technical-sheets/SKILL.md) | Generate A3/A4 technical drawing sheets (`.svg`, print-to-PDF ready) |
| [cad-dwg-sidecar-cleanup](cad-dwg-sidecar-cleanup/SKILL.md) | Safe headless `accoreconsole.exe` + AutoLISP DWG sanitization on a copy |
| [cad-interop-router](cad-interop-router/SKILL.md) | Kernel-family & target-version Multi-CAD format routing + preflight loss check |
| [cad-physics-verify](cad-physics-verify/SKILL.md) | ISO 286 fits, thermal expansion, DIN 7190/Lamé press-fit, stack-up & CI gates |
| [cad-collab-versioning](cad-collab-versioning/SKILL.md) | Content-addressed immutable revisions, branches, 3-way merge & verified share bundles |
