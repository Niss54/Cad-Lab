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
        "bhk": 2,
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


def generate_bhk_floorplan(
    bhk: int = 3,
    width_mm: float | None = None,
    depth_mm: float | None = None,
    wall_t_mm: float = 230.0,
    inner_wall_t_mm: float = 115.0,
    title: str | None = None,
) -> tuple[CadDocument, dict[str, Any]]:
    """Parametric architectural planner supporting 1BHK, 2BHK, 3BHK, and 4BHK+ floor plans."""
    bhk = max(1, min(5, int(bhk)))
    if bhk == 2:
        return generate_2bhk_floorplan(
            width_mm=width_mm or 12000.0,
            depth_mm=depth_mm or 9000.0,
            wall_t_mm=wall_t_mm,
            inner_wall_t_mm=inner_wall_t_mm,
            title=title or "2BHK Architectural Floor Plan",
        )

    # Smart architectural footprint defaults based on BHK count
    default_dims = {1: (9000.0, 7000.0), 3: (15000.0, 11000.0), 4: (18000.0, 12000.0), 5: (21000.0, 13000.0)}
    dw, dd = default_dims.get(bhk, (15000.0, 11000.0))
    W = float(width_mm or dw)
    D = float(depth_mm or dd)
    if W < 7000 or D < 6000:
        raise ValueError(f"{bhk}BHK floor plan requires at least 7000 mm x 6000 mm footprint.")

    plan_title = title or f"{bhk}BHK Architectural Floor Plan"
    doc = CadDocument(title=plan_title, units="mm")
    doc.checkpoint()

    # Structural exterior walls
    doc.add_rect(0, 0, W, wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(0, D - wall_t_mm, W, wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(0, wall_t_mm, wall_t_mm, D - 2 * wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(W - wall_t_mm, wall_t_mm, wall_t_mm, D - 2 * wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)

    split_x = W * (0.45 if bhk >= 3 else 0.52)
    mid_y = D * 0.50
    doc.add_rect(split_x, wall_t_mm, inner_wall_t_mm, D - 2 * wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
    doc.add_rect(wall_t_mm, mid_y, split_x - wall_t_mm, inner_wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)

    # Rooms list for calculation schedule
    rooms: list[dict[str, Any]] = []
    # Left wing: Living/Dining (bottom) + Kitchen/Utility (top)
    liv_w = split_x - wall_t_mm
    liv_d = mid_y - wall_t_mm
    rooms.append({
        "name": "Living & Dining",
        "w_m": round(liv_w / 1000.0, 2),
        "d_m": round(liv_d / 1000.0, 2),
        "cx": split_x * 0.50,
        "cy": mid_y * 0.52,
    })
    bath_w = min(2800.0, liv_w * 0.42)
    kit_w = liv_w - bath_w - inner_wall_t_mm
    kit_d = D - mid_y - inner_wall_t_mm - wall_t_mm
    doc.add_rect(split_x - bath_w, mid_y + inner_wall_t_mm, inner_wall_t_mm, kit_d, layer="A-WALL", role="wall", height_mm=3000)
    rooms.append({"name": "Kitchen & Utility", "w_m": round(kit_w / 1000.0, 2), "d_m": round(kit_d / 1000.0, 2), "cx": wall_t_mm + kit_w * 0.50, "cy": mid_y + inner_wall_t_mm + kit_d * 0.50})
    rooms.append({"name": "Common Bath", "w_m": round(bath_w / 1000.0, 2), "d_m": round(kit_d / 1000.0, 2), "cx": split_x - bath_w * 0.50, "cy": mid_y + inner_wall_t_mm + kit_d * 0.50})

    # Right wing: divide evenly into `bhk` bedrooms across upper/lower rows
    right_x = split_x + inner_wall_t_mm
    right_w = W - wall_t_mm - right_x
    if bhk == 1:
        rooms.append({"name": "Master Bedroom", "w_m": round(right_w / 1000.0, 2), "d_m": round((D - 2 * wall_t_mm) / 1000.0, 2), "cx": right_x + right_w * 0.50, "cy": D * 0.50})
        _add_door(doc, right_x, D * 0.40, 900, orientation="E")
        _add_window(doc, right_x + right_w * 0.30, D - wall_t_mm, 1500, horizontal=True, thick=wall_t_mm)
    else:
        doc.add_rect(right_x, mid_y, right_w, inner_wall_t_mm, layer="A-WALL", role="wall", height_mm=3000)
        top_count = (bhk + 1) // 2
        bot_count = bhk - top_count
        upper_d = D - mid_y - inner_wall_t_mm - wall_t_mm
        lower_d = mid_y - wall_t_mm
        for idx in range(top_count):
            seg_w = (right_w - (top_count - 1) * inner_wall_t_mm) / top_count
            rx = right_x + idx * (seg_w + inner_wall_t_mm)
            if idx > 0:
                doc.add_rect(rx - inner_wall_t_mm, mid_y + inner_wall_t_mm, inner_wall_t_mm, upper_d, layer="A-WALL", role="wall", height_mm=3000)
            rname = "Master Bedroom" if idx == 0 else f"Bedroom {idx + 1}"
            rooms.append({"name": rname, "w_m": round(seg_w / 1000.0, 2), "d_m": round(upper_d / 1000.0, 2), "cx": rx + seg_w * 0.50, "cy": mid_y + inner_wall_t_mm + upper_d * 0.50})
            doc.add_rect(rx + seg_w * 0.20, D - wall_t_mm - 2050, min(1800, seg_w * 0.55), 1950, layer="A-FURN")
            _add_window(doc, rx + seg_w * 0.25, D - wall_t_mm, min(1500, seg_w * 0.45), horizontal=True, thick=wall_t_mm)
        for idx in range(bot_count):
            seg_w = (right_w - (bot_count - 1) * inner_wall_t_mm) / bot_count
            rx = right_x + idx * (seg_w + inner_wall_t_mm)
            if idx > 0:
                doc.add_rect(rx - inner_wall_t_mm, wall_t_mm, inner_wall_t_mm, lower_d, layer="A-WALL", role="wall", height_mm=3000)
            rname = f"Bedroom {top_count + idx + 1}"
            rooms.append({"name": rname, "w_m": round(seg_w / 1000.0, 2), "d_m": round(lower_d / 1000.0, 2), "cx": rx + seg_w * 0.50, "cy": wall_t_mm + lower_d * 0.50})
            doc.add_rect(rx + seg_w * 0.20, wall_t_mm + 120, min(1650, seg_w * 0.55), 1900, layer="A-FURN")
            _add_window(doc, rx + seg_w * 0.25, 0, min(1500, seg_w * 0.45), horizontal=True, thick=wall_t_mm)
        _add_door(doc, right_x, mid_y + 700, 900, orientation="E")
        _add_door(doc, right_x, mid_y * 0.40, 900, orientation="E")

    # Main door & living/kitchen fixtures
    _add_door(doc, W * 0.14, wall_t_mm, 1050, orientation="N")
    _add_door(doc, split_x - bath_w + inner_wall_t_mm, mid_y + 650, 750, orientation="E")
    _add_window(doc, W * 0.24, 0, 1800, horizontal=True, thick=wall_t_mm)
    _add_window(doc, W * 0.10, D - wall_t_mm, 1400, horizontal=True, thick=wall_t_mm)
    doc.add_rect(550, 950, 2400, 850, layer="A-FURN")
    doc.add_rect(950, 2100, 1400, 650, layer="A-FURN")
    doc.add_rect(wall_t_mm + 100, D - wall_t_mm - 650, min(2600, kit_w - 200), 600, layer="A-FURN")

    # Structural column grid (S-COLS)
    col_s = 300.0
    xs = [0.0, split_x - col_s / 2, W - col_s]
    ys = [0.0, mid_y - col_s / 2, D - col_s]
    for cx in xs:
        for cy in ys:
            doc.add_rect(cx, cy, col_s, col_s, layer="S-COLS", role="column", height_mm=3000)

    # Room labels + area calculation
    total_carpet_sqm = 0.0
    for rm in rooms:
        area = round(rm["w_m"] * rm["d_m"], 2)
        rm["area_sqm"] = area
        rm["area_sqft"] = round(area * 10.7639, 1)
        total_carpet_sqm += area
        doc.add_text(rm["cx"], rm["cy"], f"{rm['name']} ({area:.1f} m2)", height=210.0, layer="A-TEXT")

    # Non-overlapping exterior dimension chains
    doc.add_dimension_h(0, W, -720, f"{W:.0f} mm", layer="A-DIMS")
    doc.add_dimension_h(0, split_x, -390, f"{split_x:.0f} mm", layer="A-DIMS")
    doc.add_line(split_x, -390, W, -390, layer="A-DIMS")
    doc.add_line(W, -550, W, -230, layer="A-DIMS")
    doc.add_text((split_x + W) / 2.0, -262, f"{W - split_x:.0f} mm", height=180.0, layer="A-DIMS")
    doc.add_dimension_v(0, D, -760, f"{D:.0f} mm", layer="A-DIMS")

    gross = round((W * D) / 1e6, 2)
    schedule = {
        "title": plan_title,
        "bhk": bhk,
        "footprint_mm": [W, D],
        "gross_area_sqm": gross,
        "total_carpet_sqm": round(total_carpet_sqm, 2),
        "total_carpet_sqft": round(total_carpet_sqm * 10.7639, 1),
        "wall_area_deduction_sqm": round(max(0.0, gross - total_carpet_sqm), 2),
        "rooms": rooms,
        "doors": 3 if bhk == 1 else 4,
        "windows": 2 + bhk + 1,
        "columns": len(xs) * len(ys),
    }
    doc.metadata = schedule
    return doc, schedule
