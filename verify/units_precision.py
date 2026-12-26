"""Layer 1: Unit type-safety, 2D scale traps, PDF Bezier arc error, GD&T audit & Euler-Poincare checks."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

# Unit scale tables to SI base units (stdlib, zero-dependency Pint-style safety)
_UNITS: dict[str, tuple[str, float]] = {
    "mm": ("length", 1e-3),
    "cm": ("length", 1e-2),
    "m": ("length", 1.0),
    "in": ("length", 0.0254),
    "mil": ("length", 2.54e-5),
    "um": ("length", 1e-6),
    "uin": ("length", 2.54e-8),
    "deg": ("angle", math.pi / 180.0),
    "rad": ("angle", 1.0),
    "k": ("temp_delta", 1.0),
    "c": ("temp_delta", 1.0),
    "mpa": ("pressure", 1e6),
    "gpa": ("pressure", 1e9),
    "pa": ("pressure", 1.0),
    "n": ("force", 1.0),
    "kn": ("force", 1e3),
}


class DimensionalityError(TypeError):
    """Raised when incompatible physical units are mixed (prevents silent 25.4x / 40x disasters)."""


@dataclass(frozen=True)
class UnitValue:
    magnitude: float
    unit: str

    def __post_init__(self) -> None:
        key = self.unit.lower()
        if key not in _UNITS:
            raise ValueError(f"Unknown unit: {self.unit!r}")

    @property
    def dimension(self) -> str:
        return _UNITS[self.unit.lower()][0]

    def to(self, target_unit: str) -> "UnitValue":
        tkey = target_unit.lower()
        if tkey not in _UNITS:
            raise ValueError(f"Unknown target unit: {target_unit!r}")
        dim_src, fac_src = _UNITS[self.unit.lower()]
        dim_dst, fac_dst = _UNITS[tkey]
        if dim_src != dim_dst:
            raise DimensionalityError(
                f"Cannot convert {self.unit!r} ({dim_src}) to {target_unit!r} ({dim_dst})."
            )
        return UnitValue(self.magnitude * fac_src / fac_dst, target_unit)

    def __add__(self, other: "UnitValue") -> "UnitValue":
        if not isinstance(other, UnitValue):
            raise DimensionalityError("Bare float addition refused; wrap numbers in UnitValue to prevent unit drift.")
        converted = other.to(self.unit)
        return UnitValue(self.magnitude + converted.magnitude, self.unit)


def check_svg_dpi_scale(source_dpi: float, target_dpi: float, nominal_mm: float = 254.0) -> dict[str, Any]:
    """Detect Illustrator (72 DPI) <-> CSS/Inkscape (96 DPI) silent SVG scale traps."""
    if source_dpi <= 0 or target_dpi <= 0:
        raise ValueError("DPI values must be positive.")
    scale = source_dpi / target_dpi
    resulting_mm = nominal_mm * scale
    pct_error = (scale - 1.0) * 100.0
    return {
        "source_dpi": source_dpi,
        "target_dpi": target_dpi,
        "scale_factor": round(scale, 6),
        "nominal_mm": nominal_mm,
        "resulting_mm": round(resulting_mm, 4),
        "percent_error": round(pct_error, 2),
        "risk": "critical" if abs(pct_error) > 0.5 else "low",
    }


def bezier_arc_radial_error(
    radius_mm: float,
    k: float = 4.0 * (math.sqrt(2.0) - 1.0) / 3.0,
    cnc_tol_mm: float = 0.01,
    laser_tol_mm: float = 0.05,
) -> dict[str, Any]:
    """Analytical maximum radial error of a 90-degree cubic Bezier arc approximation.

    - Standard PDF constant k = 4*(sqrt(2)-1)/3 ≈ 0.55228 -> max error ≈ 2.7253e-4 * R
    - Optimal minimax k ≈ 0.551915 -> max error ≈ 1.9608e-4 * R
    """
    if radius_mm < 0:
        raise ValueError("radius_mm must be >= 0")
    # Control points for unit 90° arc from (1,0) to (0,1): P0=(1,0), P1=(1,k), P2=(k,1), P3=(0,1)
    # Sample densely to find exact max |dist(B(t), origin) - 1|
    max_err_unit = 0.0
    steps = 2000
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * 1.0 + 3 * (mt**2) * t * 1.0 + 3 * mt * (t**2) * k + (t**3) * 0.0
        y = (mt**3) * 0.0 + 3 * (mt**2) * t * k + 3 * mt * (t**2) * 1.0 + (t**3) * 1.0
        err = abs(math.hypot(x, y) - 1.0)
        if err > max_err_unit:
            max_err_unit = err

    max_err_mm = max_err_unit * radius_mm
    return {
        "radius_mm": radius_mm,
        "control_k": round(k, 6),
        "max_radial_error_ratio": max_err_unit,
        "max_radial_error_mm": round(max_err_mm, 5),
        "violates_cnc_tol": max_err_mm > cnc_tol_mm,
        "violates_laser_tol": max_err_mm > laser_tol_mm,
        "cnc_tol_mm": cnc_tol_mm,
        "laser_tol_mm": laser_tol_mm,
        "advice": (
            "Do NOT generate precision CNC/laser circular toolpaths from PDF cubic Bezier arcs; "
            "export true analytic arcs via STEP/DXF R2000+."
            if max_err_mm > cnc_tol_mm
            else "Within CNC tolerance at this radius."
        ),
    }


def check_dxf_units_header(dxf_text: str) -> dict[str, Any]:
    """Check DXF version and presence of official $INSUNITS metadata (absent in DXF R12 / AC1009)."""
    m_ver = re.search(r"\$ACADVER\s*\r?\n\s*1\s*\r?\n\s*(AC\d{4})", dxf_text)
    ver = m_ver.group(1) if m_ver else "UNKNOWN"
    m_unit = re.search(r"\$INSUNITS\s*\r?\n\s*70\s*\r?\n\s*(\d+)", dxf_text)
    insunits = int(m_unit.group(1)) if m_unit else None
    is_r12 = ver == "AC1009"
    issues: list[str] = []
    if is_r12:
        issues.append("DXF R12 (AC1009) lacks official $INSUNITS metadata; CAM readers may silently mis-scale units.")
    if insunits in (None, 0):
        issues.append("Missing or unitless ($INSUNITS=0) declaration; export DXF R2000 (AC1015+) with explicit units.")
    return {
        "acadver": ver,
        "insunits": insunits,
        "is_r12_legacy": is_r12,
        "ok": len(issues) == 0,
        "issues": issues,
    }


def effective_relative_tolerance(
    part_diagonal_mm: float,
    relative_accuracy: float = 0.0012,
    vda_max_gap_mm: float = 0.01,
    parasolid_tol_mm: float = 1e-5,
) -> dict[str, Any]:
    """Calculate effective modeling tolerance under PTC Creo-style Relative Accuracy (default 0.0012)."""
    eff_mm = part_diagonal_mm * relative_accuracy
    return {
        "part_diagonal_mm": part_diagonal_mm,
        "relative_accuracy": relative_accuracy,
        "effective_tolerance_mm": round(eff_mm, 5),
        "exceeds_vda_4955_gap": eff_mm > vda_max_gap_mm,
        "ratio_vs_parasolid": round(eff_mm / parasolid_tol_mm, 1),
        "advice": (
            f"Relative accuracy {relative_accuracy} yields {eff_mm:.3f} mm effective tolerance — "
            f"switch template to Absolute Accuracy (e.g. 0.001 mm) before modeling or STEP export."
            if eff_mm > vda_max_gap_mm
            else "Within VDA 4955 gap threshold."
        ),
    }


def audit_gdt_standard(
    standard: Literal["ASME_Y14_5_2018", "ISO_GPS", "UNSPECIFIED"],
    symbols_used: list[str],
    surface_finish_unit: str | None = None,
    surface_finish_ra: float | None = None,
) -> dict[str, Any]:
    """Catch critical ASME Y14.5-2018 vs ISO GPS inter-standard traps."""
    findings: list[dict[str, str]] = []
    syms = {s.strip().lower() for s in symbols_used}

    if standard == "UNSPECIFIED":
        findings.append({
            "severity": "critical",
            "code": "MISSING_STANDARD",
            "message": "Title block does not lock ASME Y14.5-2018 or ISO 8015; size-vs-form default (Rule #1 Envelope vs Independency) is ambiguous.",
        })
    elif standard == "ASME_Y14_5_2018":
        removed = sorted(syms & {"concentricity", "symmetry"})
        if removed:
            findings.append({
                "severity": "error",
                "code": "REMOVED_ASME_2018_SYMBOL",
                "message": f"Symbols {removed} were removed in ASME Y14.5-2018; replace with Position, Runout, or Profile.",
            })

    if surface_finish_ra is not None and not surface_finish_unit:
        findings.append({
            "severity": "critical",
            "code": "AMBIGUOUS_ROUGHNESS_UNIT",
            "message": f"Ra {surface_finish_ra} lacks unit (µin vs µm). Confusing ASME µin with ISO µm causes a 40x roughness error!",
        })
    elif surface_finish_unit and surface_finish_unit.lower() in ("uin", "µin") and surface_finish_ra is not None:
        um = surface_finish_ra * 0.0254
        findings.append({
            "severity": "info",
            "code": "ROUGHNESS_CONVERTED",
            "message": f"Ra {surface_finish_ra} µin = {um:.3f} µm (explicitly label standard/unit).",
        })

    has_error = any(f["severity"] in ("critical", "error") for f in findings)
    return {
        "standard": standard,
        "ok": not has_error,
        "findings": findings,
    }


def check_euler_poincare(
    vertices: int,
    edges: int,
    faces: int,
    shells: int = 1,
    holes: int = 0,
    inner_loops: int = 0,
) -> dict[str, Any]:
    """Verify exact Euler-Poincare topological invariant: V - E + F = 2*(S - H) + R."""
    lhs = vertices - edges + faces
    rhs = 2 * (shells - holes) + inner_loops
    return {
        "lhs_v_minus_e_plus_f": lhs,
        "rhs_2s_minus_2h_plus_r": rhs,
        "valid": lhs == rhs,
        "delta": lhs - rhs,
    }
