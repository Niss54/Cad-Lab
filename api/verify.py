"""Zero-Defect CAD Verification API routes (`/verify/*`)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from verify.ci_gates import run_cad_ci_gates
from verify.constraints import find_muc_linear, solve_two_circle_branches
from verify.physics_fit import (
    analyze_stackup,
    compute_virtual_condition,
    evaluate_iso_fit,
    press_fit_lame,
    simulate_sms_lever_clash,
    thermal_fit_shift,
)
from verify.units_precision import (
    audit_gdt_standard,
    bezier_arc_radial_error,
    check_svg_dpi_scale,
    effective_relative_tolerance,
)

router = APIRouter(prefix="/verify", tags=["verify"])


class BezierRequest(BaseModel):
    radius_mm: float = Field(ge=0.0)


class FitPhysicsRequest(BaseModel):
    nominal_mm: Literal[25, 50] = 50
    hole_class: str = "H7"
    shaft_class: str = "p6"
    delta_t_k: float = 40.0
    alpha_shaft: float = 11.5e-6
    alpha_hub: float = 23.6e-6
    d_outer_mm: float = 100.0
    length_mm: float = 40.0
    rz_shaft_um: float = 3.2
    rz_hub_um: float = 6.4


class StackupRequest(BaseModel):
    contributors: list[dict[str, Any]] = Field(min_length=1)
    mc_samples: int = Field(default=20_000, ge=100, le=200_000)
    mean_shift_sigma: float = Field(default=0.0, ge=0.0, le=3.0)
    distribution: Literal["normal", "uniform"] = "normal"


class MucRequest(BaseModel):
    constraints: list[dict[str, Any]] = Field(min_length=1)


class GdtAuditRequest(BaseModel):
    standard: Literal["ASME_Y14_5_2018", "ISO_GPS", "UNSPECIFIED"]
    symbols_used: list[str] = Field(default_factory=list)
    surface_finish_unit: str | None = None
    surface_finish_ra: float | None = None


@router.post("/bezier")
async def verify_bezier(body: BezierRequest) -> dict[str, Any]:
    return bezier_arc_radial_error(body.radius_mm)


@router.get("/svg-trap")
async def verify_svg_trap(source_dpi: float = 72.0, target_dpi: float = 96.0, nominal_mm: float = 254.0) -> dict[str, Any]:
    return check_svg_dpi_scale(source_dpi, target_dpi, nominal_mm)


@router.get("/creo-accuracy")
async def verify_creo_accuracy(diagonal_mm: float = 1000.0, rel_acc: float = 0.0012) -> dict[str, Any]:
    return effective_relative_tolerance(diagonal_mm, rel_acc)


@router.post("/physics-fit")
async def verify_physics_fit(body: FitPhysicsRequest) -> dict[str, Any]:
    try:
        iso = evaluate_iso_fit(body.nominal_mm, body.hole_class, body.shaft_class)
    except ValueError as e:
        raise HTTPException(400, str(e))
    therm = thermal_fit_shift(
        float(body.nominal_mm),
        iso["min_interference_um"],
        iso["max_interference_um"],
        alpha_shaft=body.alpha_shaft,
        alpha_hub=body.alpha_hub,
        delta_t_k=body.delta_t_k,
    )
    lame = press_fit_lame(
        float(body.nominal_mm),
        body.d_outer_mm,
        body.length_mm,
        iso["min_interference_um"],
        rz_shaft_um=body.rz_shaft_um,
        rz_hub_um=body.rz_hub_um,
    )
    return {"iso_fit": iso, "thermal": therm, "lame_min": lame}


@router.post("/stackup")
async def verify_stackup(body: StackupRequest) -> dict[str, Any]:
    return analyze_stackup(
        body.contributors,
        mc_samples=body.mc_samples,
        mean_shift_sigma=body.mean_shift_sigma,
        distribution=body.distribution,
    )


@router.post("/muc")
async def verify_muc(body: MucRequest) -> dict[str, Any]:
    return find_muc_linear(body.constraints)


@router.post("/gdt-audit")
async def verify_gdt(body: GdtAuditRequest) -> dict[str, Any]:
    return audit_gdt_standard(
        body.standard,
        body.symbols_used,
        surface_finish_unit=body.surface_finish_unit,
        surface_finish_ra=body.surface_finish_ra,
    )


@router.get("/sms-lever")
async def verify_sms_lever(
    flange_width_mm: float = 50.0,
    arm_height_mm: float = 150.0,
    nominal_tip_clearance_mm: float = 0.150,
    flatness_spec_mm: float = 0.050,
) -> dict[str, Any]:
    return simulate_sms_lever_clash(flange_width_mm, arm_height_mm, nominal_tip_clearance_mm, flatness_spec_mm)


@router.get("/sample-ci")
async def verify_sample_ci() -> dict[str, Any]:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return run_cad_ci_gates(root / "docs" / "print" / "mb169ck_stand" / "part.stl")
