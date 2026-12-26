"""Zero-Defect CAD Verification Engine (`verify/`) for Cad-Lab.

Implements the 4-layer neuro-symbolic & physics-aware verification stack:
- Layer 1 (`units_precision`): Dimensional unit safety (no 25.4x drift), SVG 72/96 DPI trap,
  PDF cubic Bezier arc error, DXF R12 header check, VDA/Creo accuracy drift, GD&T standard audit,
  and Euler-Poincare topological check.
- Layer 2 (`constraints`): Chirality-locked signed determinants (+1 CCW / -1 CW), two-circle
  branch solver, Minimal Unsatisfiable Core (MUC) & Maximal Satisfiable Subset (MSS) isolation,
  and parametric domain fuzzing.
- Layer 3 (`physics_fit`): ISO 286-2 fits, 1D Worst-Case / RSS / Bender 1.5x / shifted-mean Monte Carlo
  stack-up, GD&T Virtual Condition & Bonus Tolerance, differential thermal expansion, DIN 7190
  roughness flattening + Lame press-fit pressure/force, and Skin Model Shapes (SMS) lever-arm clash.
- Layer 4 (`ci_gates`): CADCLAW-style PR CI/CD gates (0=PASS, 1=FAIL, 2=WARN, 3=ERROR), BOM parity,
  hidden adversarial perturbation checks (anti-in-loop-overfitting), and P-C-C abstention contracts.
"""

from verify.ci_gates import (
    AbstentionState,
    GateResult,
    VerificationClaim,
    check_bom_parity,
    run_cad_ci_gates,
)
from verify.constraints import (
    check_chirality_flip,
    chirality_sign,
    find_muc_linear,
    fuzz_design_bounds,
    orientation_determinant_2d,
    solve_two_circle_branches,
)
from verify.physics_fit import (
    ISO_286_FITS,
    analyze_stackup,
    compute_virtual_condition,
    evaluate_iso_fit,
    press_fit_lame,
    simulate_sms_lever_clash,
    thermal_fit_shift,
)
from verify.units_precision import (
    DimensionalityError,
    UnitValue,
    audit_gdt_standard,
    bezier_arc_radial_error,
    check_dxf_units_header,
    check_euler_poincare,
    check_svg_dpi_scale,
    effective_relative_tolerance,
)

__all__ = [
    "AbstentionState",
    "DimensionalityError",
    "GateResult",
    "ISO_286_FITS",
    "UnitValue",
    "VerificationClaim",
    "analyze_stackup",
    "audit_gdt_standard",
    "bezier_arc_radial_error",
    "check_bom_parity",
    "check_chirality_flip",
    "check_dxf_units_header",
    "check_euler_poincare",
    "check_svg_dpi_scale",
    "chirality_sign",
    "compute_virtual_condition",
    "effective_relative_tolerance",
    "evaluate_iso_fit",
    "find_muc_linear",
    "fuzz_design_bounds",
    "orientation_determinant_2d",
    "press_fit_lame",
    "run_cad_ci_gates",
    "simulate_sms_lever_clash",
    "solve_two_circle_branches",
    "thermal_fit_shift",
]
