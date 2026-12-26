"""Cad-Lab Prompt-to-CAD Engine (`cad_studio/`).

Pure-Python 3.12 stdlib engine powering AI-driven CAD generation like Google Stitch for AutoCAD:
- Standards-compliant DXF R2000 (AC1015) writer with explicit `$INSUNITS = 4` (mm)
- Proper AIA/ISO layer definitions (`A-WALL`, `A-DOOR`, `A-WINDOW`, `A-FURN`, `A-DIMS`, `A-TEXT`, `S-COLS`, `G-TITL`)
- Complete 2BHK architectural floor plan generator (rooms, walls, columns, doors, windows, furniture, dimensions, title block)
- Geometry validator (overlapping/duplicate segments, zero-length entities, layer hygiene)
- 2D -> 3D extrusion exporter (Wavefront `.obj`)
- DXF revision diff
- A3 technical sheet exporter (`.svg`, directly printable to PDF)
- Dry-run & verified per-command Undo stack (inspired by erik-blasko/autocad-mcp & OrygnsCode/autocad-mcp)
"""

from cad_studio.dxf_engine import STANDARD_LAYERS, CadDocument, LayerDef
from cad_studio.floorplan import generate_2bhk_floorplan, generate_bhk_floorplan
from cad_studio.tools import (
    diff_dxf_files,
    export_technical_sheet_svg,
    extrude_2d_to_3d_obj,
    validate_geometry,
)

__all__ = [
    "STANDARD_LAYERS",
    "CadDocument",
    "LayerDef",
    "diff_dxf_files",
    "export_technical_sheet_svg",
    "extrude_2d_to_3d_obj",
    "generate_2bhk_floorplan",
    "generate_bhk_floorplan",
    "validate_geometry",
]
