"""Layer 3: ISO 286-2 Fits, Tolerance Stack-Up (WC/RSS/Bender/MC), GD&T VC, Thermal, DIN 7190/Lame & SMS GRF."""

from __future__ import annotations

import math
import random
from typing import Any

# Verified ISO 286-2 hole-basis deviation tables (values in micrometers, µm)
ISO_286_FITS: dict[str, dict[str, tuple[float, float]]] = {
    "25": {
        "H7": (0.0, 21.0),
        "g6": (-20.0, -7.0),
        "h6": (-13.0, 0.0),
        "p6": (22.0, 35.0),
        "s6": (35.0, 48.0),
    },
    "50": {
        "H7": (0.0, 25.0),
        "g6": (-25.0, -9.0),
        "h6": (-16.0, 0.0),
        "p6": (26.0, 42.0),
        "s6": (43.0, 59.0),
    },
}


def evaluate_iso_fit(nominal_mm: int, hole_class: str = "H7", shaft_class: str = "p6") -> dict[str, Any]:
    """Compute min/max clearance (positive) or interference (negative) for verified ISO 286-2 fits."""
    tbl = ISO_286_FITS.get(str(nominal_mm))
    if not tbl or hole_class not in tbl or shaft_class not in tbl:
        raise ValueError(f"Unsupported ISO 286 lookup: Ø{nominal_mm} {hole_class}/{shaft_class}")
    h_lo, h_hi = tbl[hole_class]
    s_lo, s_hi = tbl[shaft_class]
    # Clearance = hole - shaft; negative values mean interference
    min_clearance_um = h_lo - s_hi
    max_clearance_um = h_hi - s_lo
    if min_clearance_um >= 0:
        fit_type = "clearance"
    elif max_clearance_um <= 0:
        fit_type = "interference"
    else:
        fit_type = "transition"
    return {
        "nominal_mm": nominal_mm,
        "designation": f"Ø{nominal_mm} {hole_class}/{shaft_class}",
        "fit_type": fit_type,
        "hole_deviation_um": [h_lo, h_hi],
        "shaft_deviation_um": [s_lo, s_hi],
        "min_clearance_um": round(min_clearance_um, 2),
        "max_clearance_um": round(max_clearance_um, 2),
        "min_interference_um": round(max(0.0, -max_clearance_um), 2),
        "max_interference_um": round(max(0.0, -min_clearance_um), 2),
    }


def analyze_stackup(
    contributors: list[dict[str, Any]],
    mc_samples: int = 50_000,
    mean_shift_sigma: float = 0.0,
    distribution: str = "normal",
    seed: int = 42,
) -> dict[str, Any]:
    """1D tolerance stack-up: Worst-Case, Standard RSS, Bender 1.5x Modified RSS, and Monte Carlo DPMO.

    Each contributor: `{"name": str, "nominal": float, "tol": float, "sign": +1 | -1}`.
    """
    nom_gap = sum(float(c["sign"]) * float(c["nominal"]) for c in contributors)
    wc_tol = sum(abs(float(c["tol"])) for c in contributors)
    rss_tol = math.sqrt(sum(float(c["tol"]) ** 2 for c in contributors))
    bender_tol = 1.5 * rss_tol

    rng = random.Random(seed)
    fails = 0
    for _ in range(mc_samples):
        gap = 0.0
        for c in contributors:
            sign = float(c["sign"])
            nom = float(c["nominal"])
            tol = abs(float(c["tol"]))
            if distribution == "uniform":
                val = nom + rng.uniform(-tol, tol)
            else:
                sigma = tol / 3.0
                # Shift mean unfavorably along -sign to test tool-wear/setup drift
                shifted = nom - sign * mean_shift_sigma * sigma
                val = rng.gauss(shifted, sigma)
            gap += sign * val
        if gap < 0.0:
            fails += 1

    dpmo = round((fails / mc_samples) * 1_000_000.0, 1) if mc_samples else 0.0
    return {
        "nominal_gap_mm": round(nom_gap, 4),
        "worst_case_tol_mm": round(wc_tol, 4),
        "worst_case_min_gap_mm": round(nom_gap - wc_tol, 4),
        "rss_tol_mm": round(rss_tol, 4),
        "rss_min_gap_mm": round(nom_gap - rss_tol, 4),
        "bender_tol_mm": round(bender_tol, 4),
        "bender_min_gap_mm": round(nom_gap - bender_tol, 4),
        "mc_samples": mc_samples,
        "mc_distribution": distribution,
        "mc_mean_shift_sigma": mean_shift_sigma,
        "mc_failures": fails,
        "mc_dpmo": dpmo,
    }


def compute_virtual_condition(
    feature_type: str,
    mmc_size_mm: float,
    lmc_size_mm: float,
    geo_tol_at_mmc_mm: float,
    actual_size_mm: float | None = None,
) -> dict[str, Any]:
    """Compute GD&T Virtual Condition (VC) and MMC bonus tolerance."""
    if feature_type == "internal":
        vc = mmc_size_mm - geo_tol_at_mmc_mm
        bonus = (actual_size_mm - mmc_size_mm) if actual_size_mm is not None else (lmc_size_mm - mmc_size_mm)
    elif feature_type == "external":
        vc = mmc_size_mm + geo_tol_at_mmc_mm
        bonus = (mmc_size_mm - actual_size_mm) if actual_size_mm is not None else (mmc_size_mm - lmc_size_mm)
    else:
        raise ValueError("feature_type must be 'internal' or 'external'")
    bonus = max(0.0, bonus)
    return {
        "feature_type": feature_type,
        "mmc_size_mm": round(mmc_size_mm, 4),
        "lmc_size_mm": round(lmc_size_mm, 4),
        "virtual_condition_mm": round(vc, 4),
        "bonus_tolerance_mm": round(bonus, 4),
        "total_geo_tolerance_mm": round(geo_tol_at_mmc_mm + bonus, 4),
    }


def thermal_fit_shift(
    nominal_d_mm: float,
    min_interference_um: float,
    max_interference_um: float,
    alpha_shaft: float = 11.5e-6,
    alpha_hub: float = 23.6e-6,
    delta_t_k: float = 40.0,
) -> dict[str, Any]:
    """Compute differential thermal expansion ΔD_th = D * (α_hub - α_shaft) * ΔT in micrometers."""
    delta_alpha = alpha_hub - alpha_shaft
    expansion_um = nominal_d_mm * delta_alpha * delta_t_k * 1000.0
    eff_min = min_interference_um - expansion_um
    eff_max = max_interference_um - expansion_um
    return {
        "nominal_d_mm": nominal_d_mm,
        "delta_t_k": delta_t_k,
        "delta_alpha_per_k": delta_alpha,
        "differential_expansion_um": round(expansion_um, 2),
        "effective_min_interference_um": round(eff_min, 2),
        "effective_max_interference_um": round(eff_max, 2),
        "slip_risk": eff_min <= 0.0,
        "complete_fit_loss": eff_max <= 0.0,
    }


def press_fit_lame(
    d_mm: float,
    d_outer_mm: float,
    length_mm: float,
    nominal_interference_um: float,
    rz_shaft_um: float = 3.2,
    rz_hub_um: float = 6.4,
    e_gpa: float = 210.0,
    mu: float = 0.12,
) -> dict[str, Any]:
    """DIN 7190 roughness flattening loss + Lame thick-walled press-fit contact pressure & holding force."""
    if d_outer_mm <= d_mm:
        raise ValueError("d_outer_mm must be greater than d_mm")
    smoothing_loss_um = 0.8 * (rz_shaft_um + rz_hub_um)
    eff_interf_um = max(0.0, nominal_interference_um - smoothing_loss_um)
    delta_mm = eff_interf_um * 1e-3
    # Same-material Lame contact pressure (MPa): p = E * delta / (2*d) * (1 - (d/d_o)^2)
    e_mpa = e_gpa * 1000.0
    p_mpa = (e_mpa * delta_mm / (2.0 * d_mm)) * (1.0 - (d_mm / d_outer_mm) ** 2)
    axial_force_n = math.pi * d_mm * length_mm * mu * p_mpa
    return {
        "nominal_interference_um": round(nominal_interference_um, 2),
        "din7190_smoothing_loss_um": round(smoothing_loss_um, 2),
        "effective_interference_um": round(nominal_interference_um - smoothing_loss_um, 2),
        "contact_pressure_mpa": round(p_mpa, 2),
        "axial_holding_force_kn": round(axial_force_n / 1000.0, 2),
        "fit_collapsed": eff_interf_um <= 0.0,
    }


def simulate_sms_lever_clash(
    flange_width_mm: float = 50.0,
    arm_height_mm: float = 150.0,
    nominal_tip_clearance_mm: float = 0.150,
    flatness_spec_mm: float = 0.050,
    samples: int = 2000,
    seed: int = 7,
) -> dict[str, Any]:
    """Simplified Skin Model Shapes (SMS) lever-arm form-deviation check inside flatness spec.

    Generates smooth spatially correlated surface height profiles bounded within `flatness_spec_mm`
    on both mating faces, computes tilt angle across `flange_width_mm`, and projects tip clearance.
    """
    rng = random.Random(seed)
    clashes = 0
    max_tilt_mrad = 0.0
    worst_clearance = nominal_tip_clearance_mm
    half_flat = flatness_spec_mm / 2.0

    for _ in range(samples):
        # Smooth correlated deviation across left/right flange edges bounded within flatness spec
        z_left = rng.uniform(-half_flat, half_flat)
        z_right = rng.uniform(-half_flat, half_flat)
        z2_left = rng.uniform(-half_flat, half_flat)
        z2_right = rng.uniform(-half_flat, half_flat)
        diff_left = z_left - z2_left
        diff_right = z_right - z2_right
        # Difference-surface slope creates worst-case tilt theta ≈ |diff_right - diff_left| / flange_width
        tilt_rad = abs(diff_right - diff_left) / flange_width_mm
        tip_shift = tilt_rad * arm_height_mm
        clearance = nominal_tip_clearance_mm - tip_shift
        if tilt_rad * 1000.0 > max_tilt_mrad:
            max_tilt_mrad = tilt_rad * 1000.0
        if clearance < worst_clearance:
            worst_clearance = clearance
        if clearance < 0.0:
            clashes += 1

    return {
        "samples": samples,
        "nominal_tip_clearance_mm": nominal_tip_clearance_mm,
        "flatness_spec_mm": flatness_spec_mm,
        "lever_ratio": round(arm_height_mm / flange_width_mm, 2),
        "clashes": clashes,
        "clash_rate_pct": round((clashes / samples) * 100.0, 2) if samples else 0.0,
        "max_tilt_mrad": round(max_tilt_mrad, 3),
        "worst_tip_clearance_mm": round(worst_clearance, 4),
        "note": "Simplified 2D edge-difference SMS proxy; full 3D registration uses GRF + convex-hull support.",
    }
