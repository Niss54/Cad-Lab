"""CLI for Zero-Defect CAD Verification Engine: `python -m verify <command>`."""

from __future__ import annotations

import argparse
import json
import sys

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
from verify.units_precision import bezier_arc_radial_error, check_svg_dpi_scale, effective_relative_tolerance


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m verify", description="Cad-Lab Zero-Defect Verification CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ci = sub.add_parser("ci", help="Run Hardware CI/CD gates on a CAD file")
    p_ci.add_argument("file")

    p_fit = sub.add_parser("fit", help="Evaluate ISO 286 fit + thermal + DIN 7190/Lame press-fit")
    p_fit.add_argument("--d", type=int, default=50, choices=[25, 50])
    p_fit.add_argument("--shaft", default="p6")
    p_fit.add_argument("--dt", type=float, default=40.0)

    p_bz = sub.add_parser("bezier", help="Compute PDF cubic Bezier 90-degree arc radial error")
    p_bz.add_argument("radius_mm", type=float)

    sub.add_parser("all-demos", help="Run all verified numerical proofs from the research playbook")

    args = parser.parse_args(argv)

    if args.cmd == "ci":
        out = run_cad_ci_gates(args.file)
        print(json.dumps(out, indent=2))
        return 0 if out["exit_code"] in (0, 2) else out["exit_code"]

    if args.cmd == "fit":
        fit = evaluate_iso_fit(args.d, "H7", args.shaft)
        th = thermal_fit_shift(float(args.d), fit["min_interference_um"], fit["max_interference_um"], delta_t_k=args.dt)
        lm = press_fit_lame(float(args.d), float(args.d) * 2.0, 40.0, fit["min_interference_um"])
        print(json.dumps({"iso_fit": fit, "thermal": th, "lame_min": lm}, indent=2))
        return 0

    if args.cmd == "bezier":
        print(json.dumps(bezier_arc_radial_error(args.radius_mm), indent=2))
        return 0

    if args.cmd == "all-demos":
        gearbox = [
            {"name": "Housing", "nominal": 100.50, "tol": 0.20, "sign": +1},
            {"name": "Bearing1", "nominal": 20.00, "tol": 0.10, "sign": -1},
            {"name": "Gear", "nominal": 35.00, "tol": 0.15, "sign": -1},
            {"name": "Spacer", "nominal": 25.00, "tol": 0.15, "sign": -1},
            {"name": "Bearing2", "nominal": 20.00, "tol": 0.10, "sign": -1},
        ]
        out = {
            "svg_72_to_96": check_svg_dpi_scale(72, 96, 254.0),
            "bezier_50mm": bezier_arc_radial_error(50.0),
            "bezier_250mm": bezier_arc_radial_error(250.0),
            "creo_rel_acc_1000mm": effective_relative_tolerance(1000.0),
            "two_circle_branches": solve_two_circle_branches((0, 0), (100, 0), 70, 60, expected_chirality=1),
            "muc_demo": find_muc_linear([
                {"id": "c_min_w", "var": "w", "op": ">=", "value": 50.0},
                {"id": "c_max_w", "var": "w", "op": "<=", "value": 40.0},
                {"id": "c_h", "var": "h", "op": ">=", "value": 10.0},
            ]),
            "gearbox_stackup": analyze_stackup(gearbox, mc_samples=20_000, mean_shift_sigma=0.0),
            "gdt_vc_hole": compute_virtual_condition("internal", 10.40, 10.60, 0.20, actual_size_mm=10.60),
            "thermal_50_h7p6_60c": thermal_fit_shift(50.0, 1.0, 42.0, delta_t_k=40.0),
            "lame_50_h7p6_min": press_fit_lame(50.0, 100.0, 40.0, 1.0),
            "lame_50_h7s6_min": press_fit_lame(50.0, 100.0, 40.0, 18.0),
            "sms_lever_clash": simulate_sms_lever_clash(),
        }
        print(json.dumps(out, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
