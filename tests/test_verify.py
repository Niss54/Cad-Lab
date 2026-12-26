"""Verification tests validating every analytical calculation in the Zero-Defect CAD research playbook."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from verify import (
    DimensionalityError,
    UnitValue,
    analyze_stackup,
    audit_gdt_standard,
    bezier_arc_radial_error,
    check_bom_parity,
    check_chirality_flip,
    check_dxf_units_header,
    check_euler_poincare,
    check_svg_dpi_scale,
    compute_virtual_condition,
    effective_relative_tolerance,
    evaluate_iso_fit,
    find_muc_linear,
    fuzz_design_bounds,
    press_fit_lame,
    run_cad_ci_gates,
    simulate_sms_lever_clash,
    solve_two_circle_branches,
    thermal_fit_shift,
)

ROOT = Path(__file__).resolve().parents[1]


def test_unit_safety_svg_bezier_creo_dxf_gdt_and_euler() -> None:
    # Unit safety catches incompatible dimensions and 25.4x conversions
    assert math.isclose(UnitValue(1.0, "in").to("mm").magnitude, 25.4, rel_tol=1e-9)
    with pytest.raises(DimensionalityError):
        _ = UnitValue(10.0, "mm") + UnitValue(2.0, "deg")

    # Illustrator 72 DPI -> CSS/Inkscape 96 DPI = -25% (254 -> 190.5 mm)
    svg = check_svg_dpi_scale(72, 96, 254.0)
    assert math.isclose(svg["resulting_mm"], 190.5, abs_tol=1e-3)
    assert math.isclose(svg["percent_error"], -25.0, abs_tol=1e-2)

    # PDF cubic Bezier 90° arc error: R=50mm breaks ±0.01 CNC; R=250mm breaks ±0.05 laser
    b50 = bezier_arc_radial_error(50.0)
    assert math.isclose(b50["max_radial_error_mm"], 0.01363, abs_tol=2e-4)
    assert b50["violates_cnc_tol"] is True
    assert b50["violates_laser_tol"] is False
    b250 = bezier_arc_radial_error(250.0)
    assert math.isclose(b250["max_radial_error_mm"], 0.06813, abs_tol=5e-4)
    assert b250["violates_laser_tol"] is True

    # DXF R12 (AC1009) lacks official $INSUNITS
    dxf_r12 = "0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n0\nENDSEC\n"
    assert check_dxf_units_header(dxf_r12)["is_r12_legacy"] is True
    assert check_dxf_units_header(dxf_r12)["ok"] is False

    # Creo default Relative Accuracy 0.0012 at 1000 mm = 1.2 mm
    creo = effective_relative_tolerance(1000.0)
    assert math.isclose(creo["effective_tolerance_mm"], 1.2, abs_tol=1e-4)
    assert creo["exceeds_vda_4955_gap"] is True

    # GD&T ASME Y14.5-2018 removed Concentricity & missing Ra unit trap
    gdt = audit_gdt_standard("ASME_Y14_5_2018", ["concentricity"], surface_finish_ra=32.0)
    assert gdt["ok"] is False
    codes = {f["code"] for f in gdt["findings"]}
    assert "REMOVED_ASME_2018_SYMBOL" in codes
    assert "AMBIGUOUS_ROUGHNESS_UNIT" in codes

    # Euler-Poincare for a cube: V=8, E=12, F=6, S=1, H=0, R=0 -> 8-12+6 = 2
    assert check_euler_poincare(8, 12, 6)["valid"] is True
    assert check_euler_poincare(8, 12, 5)["valid"] is False


def test_chirality_lock_two_circle_muc_and_fuzzer() -> None:
    # Research example: A=(0,0), B=(100,0), r1=70, r2=60 -> (56.50, ±41.32)
    sol = solve_two_circle_branches((0, 0), (100, 0), 70, 60, expected_chirality=1)
    assert sol["satisfiable"] is True
    assert sol["branch_count"] == 2
    ccw = sol["selected"]["point"]
    assert math.isclose(ccw[0], 56.50, abs_tol=0.02)
    assert math.isclose(ccw[1], 41.32, abs_tol=0.02)

    flip = check_chirality_flip(((0, 0), (100, 0), (56.5, 41.32)), ((0, 0), (100, 0), (56.5, -41.32)))
    assert flip["flipped"] is True

    # MUC isolates the exact two conflicting bounds, leaving unrelated constraint out
    muc = find_muc_linear([
        {"id": "min_w", "var": "w", "op": ">=", "value": 50.0},
        {"id": "max_w", "var": "w", "op": "<=", "value": 40.0},
        {"id": "min_h", "var": "h", "op": ">=", "value": 10.0},
    ])
    assert muc["satisfiable"] is False
    assert set(muc["muc_ids"]) == {"min_w", "max_w"}

    # Parametric fuzzer catches fillet crash boundary Rf >= (W - 2t)/2 with t=10
    fz = fuzz_design_bounds(
        {"W": (40.0, 120.0), "Rf": (2.0, 25.0)},
        lambda p: (p["Rf"] < (p["W"] - 20.0) / 2.0, "fillet_exceeds_inner_width"),
        samples_per_axis=20,
    )
    assert fz["total_states"] == 400
    assert fz["failed_states"] > 0


def test_iso286_stackup_gdt_thermal_lame_and_sms() -> None:
    # Ø50 H7/p6: H7 [0,+25], p6 [+26,+42] -> interference 1..42 µm
    fit_p6 = evaluate_iso_fit(50, "H7", "p6")
    assert fit_p6["fit_type"] == "interference"
    assert fit_p6["min_interference_um"] == 1.0
    assert fit_p6["max_interference_um"] == 42.0

    # Differential thermal expansion at ΔT = 40K (20°C -> 60°C): 50 * 12.1e-6 * 40 * 1000 = 24.2 µm
    th60 = thermal_fit_shift(50.0, 1.0, 42.0, delta_t_k=40.0)
    assert math.isclose(th60["differential_expansion_um"], 24.2, abs_tol=0.1)
    assert th60["slip_risk"] is True
    assert th60["complete_fit_loss"] is False

    # At ΔT = 80K (100°C): 48.4 µm -> complete fit loss!
    th100 = thermal_fit_shift(50.0, 1.0, 42.0, delta_t_k=80.0)
    assert math.isclose(th100["differential_expansion_um"], 48.4, abs_tol=0.1)
    assert th100["complete_fit_loss"] is True

    # DIN 7190 + Lame: H7/p6 min (1 µm) collapses to 0 MPa; H7/s6 min (18 µm) holds ~16.3 MPa / ~12.3 kN
    l_p6 = press_fit_lame(50.0, 100.0, 40.0, 1.0)
    assert math.isclose(l_p6["din7190_smoothing_loss_um"], 7.68, abs_tol=0.05)
    assert l_p6["fit_collapsed"] is True
    assert l_p6["contact_pressure_mpa"] == 0.0

    l_s6 = press_fit_lame(50.0, 100.0, 40.0, 18.0)
    assert l_s6["fit_collapsed"] is False
    assert math.isclose(l_s6["contact_pressure_mpa"], 16.3, abs_tol=0.2)
    assert math.isclose(l_s6["axial_holding_force_kn"], 12.3, abs_tol=0.2)

    # GD&T VC: Ø10.40 (+0.20/0) hole with ⌖ Ø0.20 MMC -> internal VC 10.20 mm, max bonus 0.20 mm
    vc = compute_virtual_condition("internal", 10.40, 10.60, 0.20, actual_size_mm=10.60)
    assert vc["virtual_condition_mm"] == 10.2
    assert vc["bonus_tolerance_mm"] == 0.2

    # 5-part gearbox stack-up
    gb = [
        {"name": "Housing", "nominal": 100.50, "tol": 0.20, "sign": +1},
        {"name": "Bearing1", "nominal": 20.00, "tol": 0.10, "sign": -1},
        {"name": "Gear", "nominal": 35.00, "tol": 0.15, "sign": -1},
        {"name": "Spacer", "nominal": 25.00, "tol": 0.15, "sign": -1},
        {"name": "Bearing2", "nominal": 20.00, "tol": 0.10, "sign": -1},
    ]
    su = analyze_stackup(gb, mc_samples=20_000, mean_shift_sigma=0.0)
    assert su["nominal_gap_mm"] == 0.5
    assert su["worst_case_tol_mm"] == 0.7
    assert su["worst_case_min_gap_mm"] == -0.2
    assert su["bender_min_gap_mm"] > 0.0

    # SMS lever clash detects hidden clashes despite 100% parts inside flatness spec
    sms = simulate_sms_lever_clash(samples=2000, seed=7)
    assert sms["lever_ratio"] == 3.0
    assert sms["clashes"] > 0


def test_ci_gates_and_bom_parity(tmp_path: Path) -> None:
    bom = tmp_path / "bom.csv"
    bom.write_text("part_id,qty\nbracket,1\nbolt_m6,4\n", encoding="utf-8")
    assert check_bom_parity(["bracket", "bolt_m6"], bom).status == "PASS"
    assert check_bom_parity(["bracket"], bom).status == "FAIL"

    res = run_cad_ci_gates(ROOT / "docs" / "print" / "mb169ck_stand" / "part.stl")
    assert res["exit_code"] in (0, 2)
    assert any(g["name"] == "adversarial_thermal_perturbation" for g in res["gates"])
