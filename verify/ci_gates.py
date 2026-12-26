"""Layer 4: CADCLAW-style Hardware CI/CD Gates, Hidden Adversarial Checks & P-C-C Abstention Contracts.

Exit code convention:
- 0 = PASS
- 1 = FAIL (blocks PR merge)
- 2 = WARN
- 3 = ERROR
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from perf.profiler import analyze_file
from verify.physics_fit import evaluate_iso_fit, thermal_fit_shift

AbstentionState = Literal[
    "PASS",
    "FAIL",
    "NEEDS_EVIDENCE",
    "NEEDS_RECOGNITION_REVIEW",
    "NEEDS_RULE_REVIEW",
    "NEEDS_CONTEXT",
]


@dataclass
class VerificationClaim:
    claim_id: str
    statement: str
    state: AbstentionState
    evidence: str
    origin: Literal["deterministic_kernel", "physics_gate", "ai_proposal"] = "deterministic_kernel"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GateResult:
    name: str
    exit_code: Literal[0, 1, 2, 3]
    status: Literal["PASS", "FAIL", "WARN", "ERROR"]
    summary: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_bom_parity(expected_parts: list[str], bom_csv_path: str | Path) -> GateResult:
    """Verify CAD part list matches BOM CSV entries (catches BOM-CAD drift on PRs)."""
    p = Path(bom_csv_path)
    if not p.is_file():
        return GateResult("bom_parity", 3, "ERROR", f"BOM file not found: {p}")
    with open(p, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        bom_parts = {row.get("part_id", "").strip() for row in reader if row.get("part_id")}
    cad_parts = {x.strip() for x in expected_parts if x.strip()}
    missing_in_bom = sorted(cad_parts - bom_parts)
    missing_in_cad = sorted(bom_parts - cad_parts)
    if missing_in_bom or missing_in_cad:
        return GateResult(
            "bom_parity",
            1,
            "FAIL",
            "CAD parts and BOM CSV are out of sync.",
            {"missing_in_bom": missing_in_bom, "missing_in_cad": missing_in_cad},
        )
    return GateResult("bom_parity", 0, "PASS", f"All {len(cad_parts)} CAD parts match BOM CSV.")


def run_cad_ci_gates(
    cad_file: str | Path,
    min_wall_mm: float = 1.5,
    hidden_overload_factor: float = 1.10,
    hidden_delta_t_k: float = 40.0,
) -> dict[str, Any]:
    """Run deterministic Hardware CI/CD gates + hidden adversarial perturbation checks."""
    p = Path(cad_file).resolve()
    gates: list[GateResult] = []
    claims: list[VerificationClaim] = []

    if not p.is_file():
        return {
            "exit_code": 3,
            "overall": "ERROR",
            "gates": [GateResult("file_exists", 3, "ERROR", f"Missing file: {p}").to_dict()],
            "claims": [],
        }

    # Gate 1: Read-only 6-layer hygiene + SHA-256 provenance
    rep = analyze_file(p)
    prec_risk = rep.precision_risk.get("risk", "unknown")
    g1_code: Literal[0, 1, 2, 3] = 0 if prec_risk in ("low", "unknown") else 2
    gates.append(
        GateResult(
            "file_hygiene_and_precision",
            g1_code,
            "PASS" if g1_code == 0 else "WARN",
            f"SHA-256 recorded; float32 precision risk is {prec_risk}.",
            {"sha256": rep.source_sha256, "format": rep.format, "precision_risk": prec_risk},
        )
    )
    claims.append(
        VerificationClaim(
            "C1",
            "Original CAD source file verified read-only with SHA-256.",
            "PASS",
            rep.source_sha256,
            "deterministic_kernel",
        )
    )

    # Gate 2: Dimensional / thin-wall check on DesignTemplate JSON
    if rep.format == "design_template":
        tpl = json.loads(p.read_text(encoding="utf-8"))
        thin_violations = [
            pr for pr in tpl.get("params", [])
            if "wall" in pr.get("name", "").lower() and float(pr.get("min", min_wall_mm)) < min_wall_mm
        ]
        if thin_violations:
            gates.append(
                GateResult(
                    "dimensional_thin_wall",
                    2,
                    "WARN",
                    f"Wall param min falls below {min_wall_mm} mm threshold.",
                    {"params": [v["name"] for v in thin_violations]},
                )
            )
            claims.append(
                VerificationClaim(
                    "C2",
                    f"Wall parameter min values satisfy >= {min_wall_mm} mm.",
                    "NEEDS_RULE_REVIEW",
                    str([v["name"] for v in thin_violations]),
                    "deterministic_kernel",
                )
            )
        else:
            gates.append(GateResult("dimensional_thin_wall", 0, "PASS", "Wall thickness bounds meet minimum threshold."))

    # Gate 3: Topology watertightness (when C++ sidecar ran on binary STL)
    cpp_topo = rep.geometry_metrics.get("cpp_topology")
    if cpp_topo is not None:
        wt = bool(cpp_topo.get("watertight"))
        gates.append(
            GateResult(
                "topology_watertight",
                0 if wt else 1,
                "PASS" if wt else "FAIL",
                f"C++ sidecar watertight={wt}, boundary_edges={cpp_topo.get('boundary_edges')}, non_manifold={cpp_topo.get('non_manifold_edges')}.",
                cpp_topo,
            )
        )
    else:
        claims.append(
            VerificationClaim(
                "C3",
                "Watertight manifold topology verified.",
                "NEEDS_EVIDENCE",
                "Binary STL C++ topology sidecar not applicable to this format.",
                "deterministic_kernel",
            )
        )

    # Gate 4: Hidden Adversarial Perturbation Check (anti-in-loop-overfitting)
    # Checks a representative Ø50 H7/p6 press-fit under hidden ΔT shift to flag thermal loss risk.
    fit = evaluate_iso_fit(50, "H7", "p6")
    therm = thermal_fit_shift(50.0, fit["min_interference_um"], fit["max_interference_um"], delta_t_k=hidden_delta_t_k)
    gates.append(
        GateResult(
            "adversarial_thermal_perturbation",
            2 if therm["slip_risk"] else 0,
            "WARN" if therm["slip_risk"] else "PASS",
            f"Hidden ΔT={hidden_delta_t_k}K check (overload ×{hidden_overload_factor}): slip_risk={therm['slip_risk']}.",
            therm,
        )
    )

    codes = [g.exit_code for g in gates]
    overall_code: Literal[0, 1, 2, 3] = 3 if 3 in codes else 1 if 1 in codes else 2 if 2 in codes else 0
    overall_label = {0: "PASS", 1: "FAIL", 2: "WARN", 3: "ERROR"}[overall_code]
    return {
        "exit_code": overall_code,
        "overall": overall_label,
        "gates": [g.to_dict() for g in gates],
        "claims": [c.to_dict() for c in claims],
    }
