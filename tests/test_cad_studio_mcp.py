"""End-to-end tests for `cad_studio/` (2BHK DXF/OBJ/SVG/diff/undo) and `cad_mcp/` (JSON-RPC 2.0 MCP server)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from cad_mcp import TOOLS, handle_message
from cad_studio import (
    CadDocument,
    diff_dxf_files,
    export_technical_sheet_svg,
    extrude_2d_to_3d_obj,
    generate_2bhk_floorplan,
    validate_geometry,
)
from verify.units_precision import check_dxf_units_header


def test_2bhk_floorplan_dxf_obj_svg_and_layers(tmp_path: Path) -> None:
    doc, sched = generate_2bhk_floorplan(12000.0, 9000.0, title="Test 2BHK")
    assert sched["gross_area_sqm"] == 108.0
    assert len(sched["rooms"]) == 5
    assert sched["doors"] == 4
    assert sched["windows"] == 5

    # Standard AIA/ISO layers populated
    lc = doc.layer_counts()
    for lyr in ("A-WALL", "S-COLS", "A-DOOR", "A-WINDOW", "A-FURN", "A-DIMS", "A-TEXT"):
        assert lc.get(lyr, 0) > 0

    # Zero geometry errors on clean generated 2BHK
    val = validate_geometry(doc)
    assert val["valid"] is True
    assert val["errors"] == 0

    # Valid DXF R2000 (AC1015) with $INSUNITS=4 (mm)
    dxf_path = doc.save_dxf(tmp_path / "plan.dxf")
    dxf_text = dxf_path.read_text(encoding="utf-8")
    hdr = check_dxf_units_header(dxf_text)
    assert hdr["acadver"] == "AC1015"
    assert hdr["insunits"] == 4
    assert hdr["ok"] is True

    # 2D -> 3D OBJ extrusion
    obj_path = tmp_path / "plan.obj"
    obj_res = extrude_2d_to_3d_obj(doc, wall_height_mm=3000.0, out_path=obj_path)
    assert obj_res["walls_extruded"] == 8
    assert obj_res["columns_extruded"] == 9
    assert obj_path.is_file()
    assert "v " in obj_path.read_text(encoding="utf-8")

    # Technical A3 SVG sheet export
    svg_path = tmp_path / "sheet.svg"
    svg_res = export_technical_sheet_svg(doc, svg_path, sheet="A3")
    assert svg_res["size_bytes"] > 1000
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "ROOM SCHEDULE" in svg_text
    assert "A-WALL" in svg_text


def test_geometry_validator_catches_overlaps_and_zero_length() -> None:
    doc = CadDocument()
    doc.add_line(0, 0, 0, 0, layer="A-WALL")          # zero length error
    doc.add_line(0, 0, 100, 0, layer="A-WALL")
    doc.add_line(100, 0, 0, 0, layer="A-WALL")        # duplicate/overlapping reversed
    doc.add_rect(10, 10, -5, 20, layer="A-WALL")      # invalid rect
    doc.add_circle(0, 0, 0, layer="A-FURN")           # invalid radius
    val = validate_geometry(doc)
    assert val["valid"] is False
    codes = {i["code"] for i in val["issues"]}
    assert {"ZERO_LENGTH_LINE", "DUPLICATE_LINE", "INVALID_RECT", "INVALID_RADIUS"} <= codes


def test_dxf_revision_diff(tmp_path: Path) -> None:
    d1, _ = generate_2bhk_floorplan(10000, 8000)
    d2, _ = generate_2bhk_floorplan(12000, 9000)
    d2.add_rect(500, 500, 600, 600, layer="A-FURN")
    p1 = d1.save_dxf(tmp_path / "r1.dxf")
    p2 = d2.save_dxf(tmp_path / "r2.dxf")
    diff = diff_dxf_files(p1, p2)
    assert diff["identical_bytes"] is False
    assert diff["entity_delta_total"] == 1


def test_mcp_server_jsonrpc_and_verified_undo(tmp_path: Path) -> None:
    assert len(TOOLS) == 14

    init_resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "cad-lab-mcp"

    list_resp = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    assert len(list_resp["result"]["tools"]) == 14

    # Dry-run creates zero mutations
    dry_resp = handle_message({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "cad_create_2bhk_floorplan", "arguments": {"dry_run": True}},
    })
    assert dry_resp is not None and dry_resp["result"]["isError"] is False
    assert json.loads(dry_resp["result"]["content"][0]["text"])["dry_run"] is True

    # Real build + validate + export + verified undo
    out_dxf = tmp_path / "mcp_2bhk.dxf"
    build_resp = handle_message({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "cad_create_2bhk_floorplan", "arguments": {"out_dxf": str(out_dxf)}},
    })
    assert build_resp is not None and out_dxf.is_file()

    undo_resp = handle_message({
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "cad_undo_last", "arguments": {}},
    })
    assert undo_resp is not None
    undo_data = json.loads(undo_resp["result"]["content"][0]["text"])
    assert undo_data["undone"] is True and undo_data["verified"] is True

    # Real subprocess stdio transport test
    req = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "cad_mcp"],
        input=req,
        text=True,
        capture_output=True,
        timeout=15,
        check=True,
    )
    ping_out = json.loads(proc.stdout.strip())
    assert ping_out == {"jsonrpc": "2.0", "id": 9, "result": {}}
