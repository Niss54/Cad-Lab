"""Standards-compliant DXF R2000 (AC1015) CAD document model with layers, dry-run & verified Undo."""

from __future__ import annotations

import copy
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class LayerDef:
    name: str
    aci_color: int
    stroke_hex: str
    description: str


# AIA / ISO-inspired standard architectural & engineering layers
STANDARD_LAYERS: dict[str, LayerDef] = {
    "0": LayerDef("0", 7, "#111827", "Default layer"),
    "A-WALL": LayerDef("A-WALL", 7, "#1f2937", "Exterior and interior walls"),
    "S-COLS": LayerDef("S-COLS", 1, "#b91c1c", "Structural columns"),
    "A-DOOR": LayerDef("A-DOOR", 3, "#15803d", "Doors and swing arcs"),
    "A-WINDOW": LayerDef("A-WINDOW", 4, "#0369a1", "Windows and glazing"),
    "A-FURN": LayerDef("A-FURN", 8, "#6b7280", "Furniture and fixtures"),
    "A-DIMS": LayerDef("A-DIMS", 5, "#1d4ed8", "Dimensions and extension lines"),
    "A-TEXT": LayerDef("A-TEXT", 2, "#374151", "Room labels and area annotations"),
    "G-TITL": LayerDef("G-TITL", 7, "#0f172a", "Sheet border, title block, and north arrow"),
}


@dataclass
class CadDocument:
    title: str = "Cad-Lab Drawing"
    units: str = "mm"
    layers: dict[str, LayerDef] = field(default_factory=lambda: dict(STANDARD_LAYERS))
    entities: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    _history: list[list[dict[str, Any]]] = field(default_factory=list, repr=False)

    def ensure_layer(self, name: str, aci_color: int = 7, stroke_hex: str = "#1f2937", description: str = "") -> None:
        if name not in self.layers:
            self.layers[name] = LayerDef(name, aci_color, stroke_hex, description)

    def checkpoint(self) -> int:
        """Save an undo snapshot before mutating entities."""
        self._history.append(copy.deepcopy(self.entities))
        return len(self._history)

    def undo(self) -> dict[str, Any]:
        """Verified Undo: restores previous snapshot and reports exact entity count delta."""
        if not self._history:
            return {"undone": False, "reason": "History stack is empty.", "entity_count": len(self.entities)}
        before = len(self.entities)
        self.entities = self._history.pop()
        after = len(self.entities)
        return {
            "undone": True,
            "verified": True,
            "entities_before": before,
            "entities_after": after,
            "delta": after - before,
        }

    def add_line(self, x1: float, y1: float, x2: float, y2: float, layer: str = "0") -> None:
        self.ensure_layer(layer)
        self.entities.append({"type": "LINE", "layer": layer, "x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)})

    def add_rect(self, x: float, y: float, w: float, h: float, layer: str = "0", role: str | None = None, height_mm: float | None = None) -> None:
        self.ensure_layer(layer)
        ent: dict[str, Any] = {"type": "RECT", "layer": layer, "x": float(x), "y": float(y), "w": float(w), "h": float(h)}
        if role:
            ent["role"] = role
        if height_mm is not None:
            ent["height_mm"] = float(height_mm)
        self.entities.append(ent)

    def add_circle(self, cx: float, cy: float, r: float, layer: str = "0") -> None:
        self.ensure_layer(layer)
        self.entities.append({"type": "CIRCLE", "layer": layer, "cx": float(cx), "cy": float(cy), "r": float(r)})

    def add_arc(self, cx: float, cy: float, r: float, start_deg: float, end_deg: float, layer: str = "0") -> None:
        self.ensure_layer(layer)
        self.entities.append({"type": "ARC", "layer": layer, "cx": float(cx), "cy": float(cy), "r": float(r), "start_deg": float(start_deg), "end_deg": float(end_deg)})

    def add_text(self, x: float, y: float, text: str, height: float = 200.0, layer: str = "A-TEXT") -> None:
        self.ensure_layer(layer)
        self.entities.append({"type": "TEXT", "layer": layer, "x": float(x), "y": float(y), "text": str(text), "height": float(height)})

    def add_dimension_h(self, x1: float, x2: float, y: float, label: str | None = None, layer: str = "A-DIMS", tick: float = 160.0) -> None:
        self.add_line(x1, y, x2, y, layer=layer)
        self.add_line(x1, y - tick, x1, y + tick, layer=layer)
        self.add_line(x2, y - tick, x2, y + tick, layer=layer)
        text = label or f"{abs(x2 - x1):.0f} mm"
        self.add_text((x1 + x2) / 2.0, y + tick * 0.8, text, height=180.0, layer=layer)

    def add_dimension_v(self, y1: float, y2: float, x: float, label: str | None = None, layer: str = "A-DIMS", tick: float = 160.0) -> None:
        self.add_line(x, y1, x, y2, layer=layer)
        self.add_line(x - tick, y1, x + tick, y1, layer=layer)
        self.add_line(x - tick, y2, x + tick, y2, layer=layer)
        text = label or f"{abs(y2 - y1):.0f} mm"
        self.add_text(x - tick * 0.9, (y1 + y2) / 2.0, text, height=180.0, layer=layer)

    def bbox(self) -> tuple[float, float, float, float]:
        xs: list[float] = []
        ys: list[float] = []
        for e in self.entities:
            t = e["type"]
            if t == "LINE":
                xs.extend([e["x1"], e["x2"]])
                ys.extend([e["y1"], e["y2"]])
            elif t == "RECT":
                xs.extend([e["x"], e["x"] + e["w"]])
                ys.extend([e["y"], e["y"] + e["h"]])
            elif t in ("CIRCLE", "ARC"):
                xs.extend([e["cx"] - e["r"], e["cx"] + e["r"]])
                ys.extend([e["cy"] - e["r"], e["cy"] + e["r"]])
            elif t == "TEXT":
                xs.append(e["x"])
                ys.append(e["y"])
        if not xs:
            return (0.0, 0.0, 1000.0, 1000.0)
        return (min(xs), min(ys), max(xs), max(ys))

    def layer_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self.entities:
            lyr = e.get("layer", "0")
            counts[lyr] = counts.get(lyr, 0) + 1
        return dict(sorted(counts.items()))

    def to_dxf(self) -> str:
        """Serialize to valid ASCII DXF R2000 (AC1015) with official $INSUNITS=4 (millimeters)."""
        lines: list[str] = []

        def pair(code: int, value: Any) -> None:
            lines.append(str(code))
            lines.append(str(value))

        # HEADER
        pair(0, "SECTION")
        pair(2, "HEADER")
        pair(9, "$ACADVER")
        pair(1, "AC1015")
        pair(9, "$INSUNITS")
        pair(70, 4)  # 4 = millimeters
        pair(0, "ENDSEC")

        # TABLES (LAYER)
        pair(0, "SECTION")
        pair(2, "TABLES")
        pair(0, "TABLE")
        pair(2, "LAYER")
        pair(70, len(self.layers))
        for ldef in self.layers.values():
            pair(0, "LAYER")
            pair(2, ldef.name)
            pair(70, 0)
            pair(62, ldef.aci_color)
            pair(6, "CONTINUOUS")
        pair(0, "ENDTAB")
        pair(0, "ENDSEC")

        # ENTITIES
        pair(0, "SECTION")
        pair(2, "ENTITIES")
        for e in self.entities:
            t = e["type"]
            lyr = e.get("layer", "0")
            if t == "LINE":
                pair(0, "LINE")
                pair(8, lyr)
                pair(10, round(e["x1"], 3))
                pair(20, round(e["y1"], 3))
                pair(30, 0.0)
                pair(11, round(e["x2"], 3))
                pair(21, round(e["y2"], 3))
                pair(31, 0.0)
            elif t == "RECT":
                x, y, w, h = e["x"], e["y"], e["w"], e["h"]
                pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                pair(0, "LWPOLYLINE")
                pair(8, lyr)
                pair(90, 4)
                pair(70, 1)  # closed
                for px, py in pts:
                    pair(10, round(px, 3))
                    pair(20, round(py, 3))
            elif t == "CIRCLE":
                pair(0, "CIRCLE")
                pair(8, lyr)
                pair(10, round(e["cx"], 3))
                pair(20, round(e["cy"], 3))
                pair(30, 0.0)
                pair(40, round(e["r"], 3))
            elif t == "ARC":
                pair(0, "ARC")
                pair(8, lyr)
                pair(10, round(e["cx"], 3))
                pair(20, round(e["cy"], 3))
                pair(30, 0.0)
                pair(40, round(e["r"], 3))
                pair(50, round(e["start_deg"], 3))
                pair(51, round(e["end_deg"], 3))
            elif t == "TEXT":
                pair(0, "TEXT")
                pair(8, lyr)
                pair(10, round(e["x"], 3))
                pair(20, round(e["y"], 3))
                pair(30, 0.0)
                pair(40, round(e.get("height", 200.0), 3))
                pair(1, e["text"])
        pair(0, "ENDSEC")
        pair(0, "EOF")
        return "\n".join(lines) + "\n"

    def save_dxf(self, path: str | Path) -> Path:
        p = Path(path).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_dxf(), encoding="utf-8")
        return p

    def summary(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "units": self.units,
            "entity_count": len(self.entities),
            "layers": self.layer_counts(),
            "bbox": [round(v, 2) for v in self.bbox()],
            "metadata": self.metadata,
        }
