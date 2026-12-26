"""CAD Studio tools: geometry validator, 2D->3D OBJ extrusion, DXF revision diff & A3 SVG sheet export."""

from __future__ import annotations

import html
import math
from collections import Counter
from pathlib import Path
from typing import Any

from cad_studio.dxf_engine import CadDocument
from perf.profiler import analyze_file


def validate_geometry(doc: CadDocument) -> dict[str, Any]:
    """Detect zero-length lines, invalid rectangles/radii, duplicate/overlapping segments & unknown layers."""
    issues: list[dict[str, Any]] = []
    seen_lines: set[tuple[str, float, float, float, float]] = set()
    seen_rects: set[tuple[str, float, float, float, float]] = set()

    for idx, e in enumerate(doc.entities):
        t = e.get("type")
        lyr = e.get("layer", "0")
        if lyr not in doc.layers:
            issues.append({"index": idx, "severity": "warn", "code": "UNKNOWN_LAYER", "message": f"Layer {lyr!r} is undefined."})

        if t == "LINE":
            x1, y1, x2, y2 = e["x1"], e["y1"], e["x2"], e["y2"]
            if math.hypot(x2 - x1, y2 - y1) <= 1e-6:
                issues.append({"index": idx, "severity": "error", "code": "ZERO_LENGTH_LINE", "message": "Line has zero length."})
            p1 = (round(x1, 2), round(y1, 2))
            p2 = (round(x2, 2), round(y2, 2))
            key = (lyr, *(p1 + p2 if p1 <= p2 else p2 + p1))
            if key in seen_lines:
                issues.append({"index": idx, "severity": "warn", "code": "DUPLICATE_LINE", "message": f"Overlapping duplicate line on {lyr}."})
            else:
                seen_lines.add(key)

        elif t == "RECT":
            x, y, w, h = e["x"], e["y"], e["w"], e["h"]
            if w <= 0 or h <= 0:
                issues.append({"index": idx, "severity": "error", "code": "INVALID_RECT", "message": f"Rectangle has non-positive size ({w} x {h})."})
            rkey = (lyr, round(x, 2), round(y, 2), round(w, 2), round(h, 2))
            if rkey in seen_rects:
                issues.append({"index": idx, "severity": "warn", "code": "DUPLICATE_RECT", "message": f"Overlapping duplicate rectangle on {lyr}."})
            else:
                seen_rects.add(rkey)

        elif t in ("CIRCLE", "ARC"):
            if e.get("r", 0) <= 0:
                issues.append({"index": idx, "severity": "error", "code": "INVALID_RADIUS", "message": "Circle/Arc radius must be > 0."})

    errors = sum(1 for i in issues if i["severity"] == "error")
    warnings = sum(1 for i in issues if i["severity"] == "warn")
    return {
        "valid": errors == 0,
        "entity_count": len(doc.entities),
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
    }


def _add_box_obj(verts: list[str], faces: list[str], x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> None:
    base = len(verts) + 1
    corners = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    for vx, vy, vz in corners:
        verts.append(f"v {vx:.3f} {vy:.3f} {vz:.3f}")
    quads = [
        (0, 3, 2, 1),  # bottom
        (4, 5, 6, 7),  # top
        (0, 1, 5, 4),  # front
        (2, 3, 7, 6),  # back
        (0, 4, 7, 3),  # left
        (1, 2, 6, 5),  # right
    ]
    for a, b, c, d in quads:
        faces.append(f"f {base+a} {base+b} {base+c} {base+d}")


def extrude_2d_to_3d_obj(
    doc: CadDocument,
    wall_height_mm: float = 3000.0,
    slab_thickness_mm: float = 150.0,
    out_path: str | Path | None = None,
) -> dict[str, Any]:
    """Convert 2D wall/column RECT entities + floor slab into a 3D Wavefront OBJ mesh."""
    verts: list[str] = []
    faces: list[str] = []
    walls_extruded = 0
    cols_extruded = 0

    # Derive floor slab from A-WALL/S-COLS extents only
    wx0, wy0, wx1, wy1 = math.inf, math.inf, -math.inf, -math.inf
    for e in doc.entities:
        if e.get("type") == "RECT" and e.get("layer") in ("A-WALL", "S-COLS"):
            wx0 = min(wx0, e["x"])
            wy0 = min(wy0, e["y"])
            wx1 = max(wx1, e["x"] + e["w"])
            wy1 = max(wy1, e["y"] + e["h"])
            h = float(e.get("height_mm") or wall_height_mm)
            _add_box_obj(verts, faces, e["x"], e["y"], 0.0, e["x"] + e["w"], e["y"] + e["h"], h)
            if e["layer"] == "A-WALL":
                walls_extruded += 1
            else:
                cols_extruded += 1

    if math.isfinite(wx0):
        _add_box_obj(verts, faces, wx0, wy0, -slab_thickness_mm, wx1, wy1, 0.0)

    obj_text = "\n".join([f"# Cad-Lab 2D-to-3D Extrusion: {doc.title}"] + verts + faces) + "\n"
    saved_to: str | None = None
    if out_path is not None:
        p = Path(out_path).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(obj_text, encoding="utf-8")
        saved_to = str(p)

    return {
        "walls_extruded": walls_extruded,
        "columns_extruded": cols_extruded,
        "vertices": len(verts),
        "faces": len(faces),
        "wall_height_mm": wall_height_mm,
        "saved_to": saved_to,
        "obj_bytes": len(obj_text.encode("utf-8")),
    }


def diff_dxf_files(path_a: str | Path, path_b: str | Path) -> dict[str, Any]:
    """Compare two DXF revisions using read-only profiling."""
    ra = analyze_file(path_a)
    rb = analyze_file(path_b)
    ga, gb = ra.geometry_metrics, rb.geometry_metrics
    ea = Counter(ga.get("top_entities", {}))
    eb = Counter(gb.get("top_entities", {}))
    all_keys = sorted(set(ea) | set(eb))
    entity_deltas = {k: eb[k] - ea[k] for k in all_keys if eb[k] != ea[k]}
    return {
        "rev_a": {"file": ra.filename, "sha256": ra.source_sha256, "total_entities": ga.get("total_entities", 0), "layers": ga.get("layers_used", 0)},
        "rev_b": {"file": rb.filename, "sha256": rb.source_sha256, "total_entities": gb.get("total_entities", 0), "layers": gb.get("layers_used", 0)},
        "identical_bytes": ra.source_sha256 == rb.source_sha256,
        "entity_delta_total": (gb.get("total_entities", 0) - ga.get("total_entities", 0)),
        "entity_type_deltas": entity_deltas,
        "layer_delta": (gb.get("layers_used", 0) - ga.get("layers_used", 0)),
    }


def export_technical_sheet_svg(
    doc: CadDocument,
    out_path: str | Path,
    sheet: str = "A3",
) -> dict[str, Any]:
    """Render a crisp A3 technical drawing sheet (`.svg`, print-to-PDF ready) with title block & layer legend."""
    canvas_w, canvas_h = (1600, 1131) if sheet.upper() == "A3" else (1123, 794)
    min_x, min_y, max_x, max_y = doc.bbox()
    plan_w = max(1.0, max_x - min_x)
    plan_h = max(1.0, max_y - min_y)

    margin = 70
    legend_w = 280
    draw_w = canvas_w - 2 * margin - legend_w - 30
    draw_h = canvas_h - 2 * margin - 80
    scale = min(draw_w / plan_w, draw_h / plan_h)

    def sx(x: float) -> float:
        return margin + 20 + (x - min_x) * scale

    def sy(y: float) -> float:
        # Flip Y so architectural +Y points UP on sheet
        return margin + draw_h - (y - min_y) * scale

    els: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" height="{canvas_h}" viewBox="0 0 {canvas_w} {canvas_h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<rect x="24" y="24" width="{canvas_w-48}" height="{canvas_h-48}" fill="none" stroke="#0f172a" stroke-width="2.5"/>',
        f'<rect x="34" y="34" width="{canvas_w-68}" height="{canvas_h-68}" fill="none" stroke="#334155" stroke-width="1"/>',
    ]

    for e in doc.entities:
        t = e["type"]
        lyr = e.get("layer", "0")
        color = doc.layers.get(lyr).stroke_hex if lyr in doc.layers else "#111827"
        sw = 2.0 if lyr in ("A-WALL", "S-COLS") else 1.2 if lyr in ("A-DOOR", "A-WINDOW") else 0.9
        if t == "LINE":
            els.append(f'<line x1="{sx(e["x1"]):.2f}" y1="{sy(e["y1"]):.2f}" x2="{sx(e["x2"]):.2f}" y2="{sy(e["y2"]):.2f}" stroke="{color}" stroke-width="{sw}"/>')
        elif t == "RECT":
            fill = "#cbd5e1" if lyr == "S-COLS" else "#e2e8f0" if lyr == "A-WALL" else "none"
            x = sx(e["x"])
            y = sy(e["y"] + e["h"])
            w = e["w"] * scale
            h = e["h"] * scale
            els.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}" stroke="{color}" stroke-width="{sw}"/>')
        elif t == "CIRCLE":
            els.append(f'<circle cx="{sx(e["cx"]):.2f}" cy="{sy(e["cy"]):.2f}" r="{e["r"]*scale:.2f}" fill="none" stroke="{color}" stroke-width="{sw}"/>')
        elif t == "ARC":
            r = e["r"] * scale
            a1 = math.radians(e["start_deg"])
            a2 = math.radians(e["end_deg"])
            x1 = sx(e["cx"] + e["r"] * math.cos(a1))
            y1 = sy(e["cy"] + e["r"] * math.sin(a1))
            x2 = sx(e["cx"] + e["r"] * math.cos(a2))
            y2 = sy(e["cy"] + e["r"] * math.sin(a2))
            els.append(f'<path d="M {x1:.2f} {y1:.2f} A {r:.2f} {r:.2f} 0 0 0 {x2:.2f} {y2:.2f}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-dasharray="4 3"/>')
        elif t == "TEXT":
            fs = max(9.0, min(14.0, e.get("height", 180.0) * scale * 0.9))
            els.append(f'<text x="{sx(e["x"]):.2f}" y="{sy(e["y"]):.2f}" font-family="Arial,sans-serif" font-size="{fs:.1f}" text-anchor="middle" fill="{color}">{html.escape(e["text"])}</text>')

    # Sidebar legend & title block
    tx = canvas_w - margin - legend_w + 10
    els.append(f'<rect x="{tx}" y="{margin}" width="{legend_w}" height="{canvas_h - 2*margin}" fill="#f8fafc" stroke="#0f172a" stroke-width="1.2"/>')
    els.append(f'<text x="{tx+16}" y="{margin+32}" font-family="Arial,sans-serif" font-size="16" font-weight="bold" fill="#0f172a">{html.escape(doc.title)}</text>')
    els.append(f'<text x="{tx+16}" y="{margin+56}" font-family="Arial,sans-serif" font-size="12" fill="#475569">Sheet: {sheet} | Units: {doc.units} | By: niss</text>')
    els.append(f'<line x1="{tx}" y1="{margin+74}" x2="{tx+legend_w}" y2="{margin+74}" stroke="#cbd5e1"/>')
    els.append(f'<text x="{tx+16}" y="{margin+98}" font-family="Arial,sans-serif" font-size="12" font-weight="bold" fill="#0f172a">LAYERS</text>')
    ly = margin + 122
    for lname, cnt in doc.layer_counts().items():
        col = doc.layers.get(lname).stroke_hex if lname in doc.layers else "#111827"
        els.append(f'<rect x="{tx+16}" y="{ly-10}" width="12" height="12" fill="{col}"/>')
        els.append(f'<text x="{tx+36}" y="{ly}" font-family="monospace" font-size="11" fill="#1e293b">{html.escape(lname)}: {cnt}</text>')
        ly += 20

    if doc.metadata.get("rooms"):
        ly += 14
        els.append(f'<line x1="{tx}" y1="{ly-12}" x2="{tx+legend_w}" y2="{ly-12}" stroke="#cbd5e1"/>')
        els.append(f'<text x="{tx+16}" y="{ly+6}" font-family="Arial,sans-serif" font-size="12" font-weight="bold" fill="#0f172a">ROOM SCHEDULE</text>')
        ly += 28
        for rm in doc.metadata["rooms"]:
            els.append(f'<text x="{tx+16}" y="{ly}" font-family="Arial,sans-serif" font-size="11" fill="#334155">{html.escape(rm["name"])}: {rm["area_sqm"]} m² ({rm["area_sqft"]} ft²)</text>')
            ly += 19
        els.append(f'<text x="{tx+16}" y="{ly+10}" font-family="Arial,sans-serif" font-size="12" font-weight="bold" fill="#0f172a">Total Carpet: {doc.metadata.get("total_carpet_sqm")} m²</text>')

    els.append("</svg>")
    p = Path(out_path).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(els) + "\n", encoding="utf-8")
    return {"saved_to": str(p), "sheet": sheet, "scale": round(scale, 5), "size_bytes": p.stat().st_size}
