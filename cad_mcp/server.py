"""Cad-Lab Local Stdio MCP Server (JSON-RPC 2.0, zero external dependencies).

Connects Claude Code, Codex, Cursor, Gemini CLI, or any MCP client directly to:
- `cad_studio`: Prompt-to-DXF 2BHK floor plans, validation, 2D->3D OBJ extrusion, A3 SVG sheets, DXF revision diff, verified Undo
- `perf`: 6-layer read-only CAD profiler (auto-dispatches Rust + C++20 native sidecars on STL)
- `interop`: Kernel/version-aware format routing, preflight loss predictor, Information Loss Ledger
- `verify`: ISO 286 physics-fit gate, PDF Bezier arc error, Hardware CI/CD gates
- `collab`: Content-addressed revisions & immutable SHA-256 blob storage

Safety patterns adapted from erik-blasko/autocad-mcp & OrygnsCode/autocad-mcp:
- `dry_run` preview on drawing-generation tools
- Verified `cad_undo_last` reporting exact entity count deltas
- Original authoritative CAD files are never overwritten in place
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from cad_studio.dxf_engine import CadDocument
from cad_studio.floorplan import generate_2bhk_floorplan
from cad_studio.tools import (
    diff_dxf_files,
    export_technical_sheet_svg,
    extrude_2d_to_3d_obj,
    validate_geometry,
)
from collab.store import CollabStore
from interop.ir import build_ir_from_file
from interop.router import preflight_compatibility, recommend_route
from interop.validator import validate_fidelity
from perf.profiler import analyze_file
from verify.ci_gates import run_cad_ci_gates
from verify.physics_fit import evaluate_iso_fit, press_fit_lame, thermal_fit_shift
from verify.units_precision import bezier_arc_radial_error

PROTOCOL_VERSION = "2024-11-05"

# Stateful active document for multi-step agent sessions (supports verified undo)
_STATE: dict[str, Any] = {
    "doc": CadDocument(title="Untitled Cad-Lab Drawing"),
    "history": [],
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "cad_create_2bhk_floorplan",
        "description": "Generate a complete layered 2BHK architectural floor plan (DXF R2000, doors, windows, columns, furniture, dimensions). Supports dry_run.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "width_mm": {"type": "number", "default": 12000},
                "depth_mm": {"type": "number", "default": 9000},
                "title": {"type": "string", "default": "2BHK Architectural Floor Plan"},
                "out_dxf": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "cad_validate_drawing",
        "description": "Detect overlapping/duplicate lines or rectangles, zero-length entities, invalid radii, and undefined layers on the active CAD drawing.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "cad_extrude_2d_to_3d",
        "description": "Convert active 2D walls and columns into a 3D Wavefront OBJ mesh with a floor slab.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "wall_height_mm": {"type": "number", "default": 3000},
                "slab_thickness_mm": {"type": "number", "default": 150},
                "out_obj": {"type": "string"},
            },
        },
    },
    {
        "name": "cad_export_sheet_svg",
        "description": "Export the active drawing as an A3/A4 technical sheet SVG (print-to-PDF ready) with title block, layer legend, and room schedule.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "out_svg": {"type": "string"},
                "sheet": {"type": "string", "enum": ["A3", "A4"], "default": "A3"},
            },
            "required": ["out_svg"],
        },
    },
    {
        "name": "cad_undo_last",
        "description": "Verified undo: rolls back the active CAD document to the previous checkpoint and reports exact entity delta.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "cad_diff_drawings",
        "description": "Compare two DXF drawing revisions (entity counts, layer deltas, SHA-256 hashes).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "rev_a": {"type": "string"},
                "rev_b": {"type": "string"},
            },
            "required": ["rev_a", "rev_b"],
        },
    },
    {
        "name": "cad_profile_file",
        "description": "Run read-only 6-layer CAD performance profiling (auto-uses compiled Rust & C++20 native sidecars for STL).",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "cad_interop_route",
        "description": "Recommend optimal CAD exchange format by kernel family, target version, and intent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_app": {"type": "string"},
                "target_app": {"type": "string"},
                "intent": {"type": "string", "enum": ["viewing", "editing", "manufacturing", "archival"], "default": "editing"},
                "target_dwg_version": {"type": "string"},
            },
            "required": ["source_app", "target_app"],
        },
    },
    {
        "name": "cad_interop_preflight",
        "description": "Predict expected information loss BEFORE converting between CAD formats.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_format": {"type": "string"},
                "target_format": {"type": "string"},
                "has_pmi": {"type": "boolean", "default": False},
                "has_feature_history": {"type": "boolean", "default": False},
                "has_assembly": {"type": "boolean", "default": False},
            },
            "required": ["source_format", "target_format"],
        },
    },
    {
        "name": "cad_interop_compare",
        "description": "Compare two CAD files through Canonical CAD-IR and return the CAD Information Loss Ledger.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_file": {"type": "string"},
                "converted_file": {"type": "string"},
                "bbox_tol_mm": {"type": "number", "default": 0.05},
            },
            "required": ["source_file", "converted_file"],
        },
    },
    {
        "name": "cad_verify_physics_fit",
        "description": "Evaluate ISO 286-2 fit with differential thermal expansion and DIN 7190/Lame press-fit holding force.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "nominal_mm": {"type": "integer", "enum": [25, 50], "default": 50},
                "shaft_class": {"type": "string", "default": "p6"},
                "delta_t_k": {"type": "number", "default": 40},
            },
        },
    },
    {
        "name": "cad_verify_bezier_error",
        "description": "Compute analytical radial error of a PDF 90-degree cubic Bezier arc against CNC/laser tolerances.",
        "inputSchema": {
            "type": "object",
            "properties": {"radius_mm": {"type": "number"}},
            "required": ["radius_mm"],
        },
    },
    {
        "name": "cad_verify_ci_gates",
        "description": "Run CADCLAW-style deterministic Hardware CI/CD gates & hidden adversarial thermal check on a CAD file.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "cad_collab_create_revision",
        "description": "Create/commit an immutable revision inside a local content-addressed CollabStore.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "store_dir": {"type": "string", "default": "artifacts/collab"},
                "project_name": {"type": "string"},
                "message": {"type": "string"},
                "author": {"type": "string", "default": "niss"},
                "file_path": {"type": "string"},
            },
            "required": ["project_name", "message"],
        },
    },
]


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Dispatch an MCP tool call and return a JSON-serializable result dict."""
    if name == "cad_create_2bhk_floorplan":
        doc, sched = generate_2bhk_floorplan(
            width_mm=float(args.get("width_mm", 12000)),
            depth_mm=float(args.get("depth_mm", 9000)),
            title=str(args.get("title", "2BHK Architectural Floor Plan")),
        )
        dry_run = bool(args.get("dry_run", False))
        if dry_run:
            return {"dry_run": True, "summary": doc.summary(), "schedule": sched, "validation": validate_geometry(doc)}
        _STATE["history"].append(_STATE["doc"])
        _STATE["doc"] = doc
        saved = str(doc.save_dxf(args["out_dxf"])) if args.get("out_dxf") else None
        return {"dry_run": False, "saved_dxf": saved, "summary": doc.summary(), "schedule": sched, "validation": validate_geometry(doc)}

    if name == "cad_validate_drawing":
        return validate_geometry(_STATE["doc"])

    if name == "cad_extrude_2d_to_3d":
        return extrude_2d_to_3d_obj(
            _STATE["doc"],
            wall_height_mm=float(args.get("wall_height_mm", 3000)),
            slab_thickness_mm=float(args.get("slab_thickness_mm", 150)),
            out_path=args.get("out_obj"),
        )

    if name == "cad_export_sheet_svg":
        return export_technical_sheet_svg(_STATE["doc"], args["out_svg"], sheet=str(args.get("sheet", "A3")))

    if name == "cad_undo_last":
        if not _STATE["history"]:
            return {"undone": False, "reason": "No previous drawing snapshot.", "entity_count": len(_STATE["doc"].entities)}
        before = len(_STATE["doc"].entities)
        _STATE["doc"] = _STATE["history"].pop()
        after = len(_STATE["doc"].entities)
        return {"undone": True, "verified": True, "entities_before": before, "entities_after": after, "delta": after - before}

    if name == "cad_diff_drawings":
        return diff_dxf_files(args["rev_a"], args["rev_b"])

    if name == "cad_profile_file":
        return analyze_file(args["path"]).to_dict()

    if name == "cad_interop_route":
        return recommend_route(
            args["source_app"],
            args["target_app"],
            intent=args.get("intent", "editing"),
            target_dwg_version=args.get("target_dwg_version"),
        ).to_dict()

    if name == "cad_interop_preflight":
        return preflight_compatibility(
            args["source_format"],
            args["target_format"],
            has_pmi=bool(args.get("has_pmi", False)),
            has_feature_history=bool(args.get("has_feature_history", False)),
            has_assembly=bool(args.get("has_assembly", False)),
        )

    if name == "cad_interop_compare":
        ir_a = build_ir_from_file(args["source_file"])
        ir_b = build_ir_from_file(args["converted_file"])
        return validate_fidelity(ir_a, ir_b, bbox_tol_mm=float(args.get("bbox_tol_mm", 0.05))).to_dict()

    if name == "cad_verify_physics_fit":
        d = int(args.get("nominal_mm", 50))
        fit = evaluate_iso_fit(d, "H7", str(args.get("shaft_class", "p6")))
        th = thermal_fit_shift(float(d), fit["min_interference_um"], fit["max_interference_um"], delta_t_k=float(args.get("delta_t_k", 40)))
        lm = press_fit_lame(float(d), float(d) * 2.0, 40.0, fit["min_interference_um"])
        return {"iso_fit": fit, "thermal": th, "lame_min": lm}

    if name == "cad_verify_bezier_error":
        return bezier_arc_radial_error(float(args["radius_mm"]))

    if name == "cad_verify_ci_gates":
        return run_cad_ci_gates(args["path"])

    if name == "cad_collab_create_revision":
        st = CollabStore(args.get("store_dir", "artifacts/collab"))
        existing = [p for p in st.list_projects() if p["name"] == args["project_name"]]
        proj = existing[0] if existing else st.create_project(args["project_name"], args.get("author", "niss"))
        artifacts: dict[str, Any] = {}
        if args.get("file_path"):
            p = Path(args["file_path"])
            artifacts[p.name] = st.put_file(p)
        rev = st.commit_revision(proj["id"], "main", args.get("author", "niss"), args["message"], artifacts=artifacts)
        return {"project": proj, "revision": rev}

    raise KeyError(f"Unknown MCP tool: {name}")


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Handle one MCP JSON-RPC 2.0 request and return the response dict (or None for notifications)."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "cad-lab-mcp", "version": "0.1.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tname = params.get("name", "")
        targs = params.get("arguments") or {}
        try:
            payload = call_tool(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as e:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> int:
    """Run MCP server over stdin/stdout (newline-delimited JSON-RPC 2.0)."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0
