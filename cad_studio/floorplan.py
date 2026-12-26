"""Parametric 2BHK Architectural Floor Plan Generator (like Stitch for AutoCAD)."""

from __future__ import annotations

from typing import Any

from cad_studio.dxf_engine import CadDocument


def _add_door(doc: CadDocument, x: float, y: float, width: float, orientation: str = "E", layer: str = "A-DOOR") -> None:
    """Draw a door leaf + 90-degree swing arc."""
    if orientation == "N":
        doc.add_line(x, y, x, y + width, layer=layer)
        doc.add_arc(x, y, width, 0.0, 90.0, layer=layer)
    elif orientation == "E":
        doc.add_line(x, y, x + width, y, layer=layer)
        doc.add_arc(x, y, width, 0.0, 90.0, layer=layer)
    elif orientation == "S":
        doc.add_line(x, y, x, y - width, layer=layer)
        doc.add_arc(x, y, width, 270.0, 360.0, layer=layer)
    else:
        doc.add_line(x, y, x - width, y, layer=layer)
        doc.add_arc(x, y, width, 90.0, 180.0, layer=layer)


def _add_window(doc: CadDocument, x: float, y: float, length: float, horizontal: bool = True, thick: float = 230.0, layer: str = "A-WINDOW") -> None:
    if horizontal:
        doc.add_rect(x, y, length, thick, layer=layer, role="window")
        doc.add_line(x, y + thick / 2.0, x + length, y + thick / 2.0, layer=layer)
    else:
        doc.add_rect(x, y, thick, length, layer=layer, role="window")
        doc.add_line(x + thick / 2.0, y, x + thick / 2.0, y + length, layer=layer)


def generate_2bhk_floorplan(
    width_mm: float = 12000.0,
    depth_mm: float = 9000.0,
    wall_t_mm: float = 230.0,
    inner_wall_t_mm: float = 115.0,
    title: str = "2BHK Architectural Floor Plan",
) -> tuple[CadDocument, dict[str, Any]]:
    """Generate a complete, layered 2BHK residential floor plan with doors, windows, furniture & dims."""
    if width_mm < 7000 or depth_mm < 6000:
        raise ValueError("2BHK floor plan requires at least 7000 mm x 6000 mm footprint.")

    doc = CadDocument(title=title, units="mm")
    doc.checkpoint()

    # Parametric room split
    split_x = width_mm * 0.56       # Living + Kitchen on left, 2 Bedrooms on right
    mid_y = depth_mm * 0.50         # Lower / Upper zones
    bath_w = width_mm * 0.22        # Shared/attached bath strip between upper & lower

    # --- 1. Exterior walls (A-WALL) ---
    doc.add_rect(0, 0, width_mm, wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(0, depth_mm - wall_t_mm, width_mm, wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(0, wall_t_mm, wall_t_mm, depth_mm - 2 * wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(width_mm - wall_t_mm, wall_t_mm, wall_t_mm, depth_mm - 2 * wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)

    # --- 2. Interior partition walls (A-WALL) ---
    doc.add_rect(split_x, wall_t_mm, inner_wall_t_mm, depth_mm - 2 * wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(split_x + inner_wall_t_mm, mid_y, width_mm - wall_t_mm - split_x - inner_wall_t_mm, inner_wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(wall_t_mm, mid_y, split_x - wall_t_mm, inner_wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    # Bathroom partition in upper-left next to kitchen
    doc.add_rect(split_x - bath_w, mid_y + inner_wall_t_mm, inner_wall_t_mm, depth_mm - wall_t_mm - mid_y - inner_wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)

    # --- 3. Structural columns (S-COLS) ---
    col_s = 300.0
    col_pts = [
        (0, 0),
        (split_x - col_s / 2, 0),
        (width_mm - col_s, 0),
        (0, mid_y - col_s / 2),
        (split_x - col_s / 2, mid_y - col_s / 2),
        (width_mm - col_s, mid_y - col_s / 2),
        (0, depth_mm - col_s),
        (split_x - col_s / 2, depth_mm - col_s),
        (width_mm - col_s, depth_mm - col_s),
    ]
    for cx, cy in col_pts:
        doc.add_rect(cx, cy, col_s, col_s, layer="S-COLS", role="column", height_mm=3000)

    # --- 4. Doors (A-DOOR) ---
    _add_door(doc, width_mm * 0.20, wall_t_mm, 1000, orientation="N")               # Main entrance
    _add_door(doc, split_x + inner_wall_t_mm, mid_y * 0.42, 900, orientation="E")   # Bedroom 2
    _add_door(doc, split_x + inner_wall_t_mm, mid_y + 900, 900, orientation="E")    # Master Bedroom
    _add_door(doc, split_x - bath_w + inner_wall_t_mm, mid_y + 800, 750, orientation="E")  # Bathroom

    # --- 5. Windows (A-WINDOW) ---
    _add_window(doc, width_mm * 0.34, 0, 1800, horizontal=True, thick=wall_t_mm)            # Living South
    _add_window(doc, width_mm * 0.14, depth_mm - wall_t_mm, 1400, horizontal=True, thick=wall_t_mm)  # Kitchen North
    _add_window(doc, width_mm * 0.72, 0, 1500, horizontal=True, thick=wall_t_mm)            # Bedroom 2 South
    _add_window(doc, width_mm * 0.72, depth_mm - wall_t_mm, 1600, horizontal=True, thick=wall_t_mm)  # Master North
    _add_window(doc, 0, mid_y * 0.35, 1200, horizontal=False, thick=wall_t_mm)              # Living West

    # --- 6. Furniture & Fixtures (A-FURN) ---
    # Living room sofa + coffee table + TV console
    doc.add_rect(600, 1000, 2400, 850, layer="A-FURN")
    doc.add_rect(1000, 2150, 1400, 650, layer="A-FURN")
    doc.add_rect(4200, 600, 450, 1800, layer="A-FURN")
    # Dining table
    doc.add_rect(3500, 2900, 1800, 950, layer="A-FURN")
    # Kitchen counter + sink + hob
    doc.add_rect(wall_t_mm + 80, depth_mm - wall_t_mm - 650, 2800, 600, layer="A-FURN")
    doc.add_circle(950, depth_mm - wall_t_mm - 350, 160, layer="A-FURN")
    doc.add_circle(2150, depth_mm - wall_t_mm - 350, 120, layer="A-FURN")
    # Bathroom WC + basin + shower tray
    bx = split_x - bath_w + inner_wall_t_mm
    doc.add_rect(bx + 200, depth_mm - wall_t_mm - 950, 850, 850, layer="A-FURN")
    doc.add_circle(bx + 1550, depth_mm - wall_t_mm - 450, 220, layer="A-FURN")
    doc.add_rect(bx + 1350, mid_y + 1800, 500, 650, layer="A-FURN")
    # Master Bedroom bed + wardrobe
    doc.add_rect(split_x + 900, depth_mm - wall_t_mm - 2100, 1800, 2000, layer="A-FURN")
    doc.add_rect(width_mm - wall_t_mm - 650, mid_y + 500, 600, 2200, layer="A-FURN")
    # Bedroom 2 bed + wardrobe
    doc.add_rect(split_x + 900, wall_t_mm + 120, 1600, 1950, layer="A-FURN")
    doc.add_rect(width_mm - wall_t_mm - 650, 1400, 600, 1900, layer="A-FURN")

    # --- 7. Room labels & area schedule (A-TEXT) ---
    rooms = [
        {"name": "Living & Dining", "w_m": (split_x - wall_t_mm) / 1000.0, "d_m": (mid_y - wall_t_mm) / 1000.0, "cx": split_x * 0.48, "cy": mid_y * 0.56},
        {"name": "Kitchen", "w_m": (split_x - bath_w - wall_t_mm) / 1000.0, "d_m": (depth_mm - mid_y - wall_t_mm) / 1000.0, "cx": (split_x - bath_w) * 0.48, "cy": mid_y + (depth_mm - mid_y) * 0.48},
        {"name": "Common Bath", "w_m": (bath_w - inner_wall_t_mm) / 1000.0, "d_m": (depth_mm - mid_y - wall_t_mm) / 1000.0, "cx": split_x - bath_w * 0.50, "cy": mid_y + (depth_mm - mid_y) * 0.50},
        {"name": "Master Bedroom", "w_m": (width_mm - split_x - wall_t_mm) / 1000.0, "d_m": (depth_mm - mid_y - wall_t_mm) / 1000.0, "cx": split_x + (width_mm - split_x) * 0.52, "cy": mid_y + (depth_mm - mid_y) * 0.45},
        {"name": "Bedroom 2", "w_m": (width_mm - split_x - wall_t_mm) / 1000.0, "d_m": (mid_y - wall_t_mm) / 1000.0, "cx": split_x + (width_mm - split_x) * 0.52, "cy": mid_y * 0.52},
    ]
    total_carpet_sqm = 0.0
    for rm in rooms:
        area_sqm = round(rm["w_m"] * rm["d_m"], 2)
        rm["area_sqm"] = area_sqm
        rm["area_sqft"] = round(area_sqm * 10.7639, 1)
        total_carpet_sqm += area_sqm
        doc.add_text(rm["cx"], rm["cy"], f"{rm['name']} ({area_sqm:.1f} m2)", height=210.0, layer="A-TEXT")

    # --- 8. Exterior Dimensions (A-DIMS) ---
    doc.add_dimension_h(0, width_mm, -700, f"{width_mm:.0f} mm", layer="A-DIMS")
    doc.add_dimension_h(0, split_x, -380, f"{split_x:.0f} mm", layer="A-DIMS")
    doc.add_line(split_x, -380, width_mm, -380, layer="A-DIMS")
    doc.add_line(width_mm, -540, width_mm, -220, layer="A-DIMS")
    doc.add_text((split_x + width_mm) / 2.0, -252, f"{width_mm - split_x:.0f} mm", height=180.0, layer="A-DIMS")
    doc.add_dimension_v(0, depth_mm, -750, f"{depth_mm:.0f} mm", layer="A-DIMS")
    doc.add_dimension_v(0, mid_y, -420, f"{mid_y:.0f} mm", layer="A-DIMS")
    doc.add_line(-420, mid_y, -420, depth_mm, layer="A-DIMS")
    doc.add_line(-580, depth_mm, -260, depth_mm, layer="A-DIMS")
    doc.add_text(-564, (mid_y + depth_mm) / 2.0, f"{depth_mm - mid_y:.0f} mm", height=180.0, layer="A-DIMS")

    schedule = {
        "title": title,
        "footprint_mm": [width_mm, depth_mm],
        "gross_area_sqm": round((width_mm * depth_mm) / 1e6, 2),
        "total_carpet_sqm": round(total_carpet_sqm, 2),
        "total_carpet_sqft": round(total_carpet_sqm * 10.7639, 1),
        "rooms": rooms,
        "doors": 4,
        "windows": 5,
        "columns": len(col_pts),
    }
    doc.metadata = schedule
    return doc, schedule
