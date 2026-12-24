"""Geometry & Semantic Fidelity Validator, CAD Information Loss Ledger, and Round-Trip Checker.

Key discipline:
- Never treats matching volume/surface-area alone as sufficient proof of geometric equivalence.
- Never labels reconstructed/inferred data as original native intent.
- Round-trip (A -> IR -> B -> IR -> Compare) catches loss introduced during a cycle, AND always
  keeps direct comparison against the original source A mandatory.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from interop.ir import CanonicalCadIR

LedgerStatus = Literal["preserved", "modified", "lost", "reconstructed", "unverified", "not_applicable"]


@dataclass
class LossLedgerEntry:
    information: str
    original: str
    converted: str
    status: LedgerStatus
    evidence: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FidelityReport:
    source_filename: str
    converted_filename: str
    overall_status: Literal["preserved", "partial", "degraded", "unverified"]
    bbox_max_delta: float | None
    units_match: bool
    ledger: list[LossLedgerEntry]
    warnings: list[str] = field(default_factory=list)
    caveat: str = (
        "Summary metrics (volume, area, bbox, counts) detect drift but do NOT alone prove exact "
        "surface-level equivalence; pair with B-Rep/Hausdorff deviation checks where available."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bbox_max_delta(bb_a: dict[str, Any] | None, bb_b: dict[str, Any] | None) -> float | None:
    if not bb_a or not bb_b:
        return None
    sa, sb = bb_a.get("size"), bb_b.get("size")
    if not sa or not sb or len(sa) != 3 or len(sb) != 3:
        return None
    return round(max(abs(float(sa[i]) - float(sb[i])) for i in range(3)), 6)


def _scale_ratio_warning(bb_a: dict[str, Any] | None, bb_b: dict[str, Any] | None) -> str | None:
    if not bb_a or not bb_b:
        return None
    sa, sb = bb_a.get("size"), bb_b.get("size")
    if not sa or not sb:
        return None
    for a, b in zip(sa, sb):
        if a and b:
            ratio = max(float(a), float(b)) / max(1e-9, min(float(a), float(b)))
            if 24.5 <= ratio <= 26.3:
                return f"Detected ~{ratio:.2f}x size ratio — probable mm/inch (25.4x) unit drift!"
    return None


def validate_fidelity(
    source_ir: CanonicalCadIR,
    converted_ir: CanonicalCadIR,
    bbox_tol_mm: float = 0.05,
) -> FidelityReport:
    """Compare source and converted CanonicalCadIRs and produce a CAD Information Loss Ledger."""
    ledger: list[LossLedgerEntry] = []
    warnings: list[str] = []

    # 1. Units check
    units_ok = (source_ir.units == converted_ir.units) or (
        "unknown" in (source_ir.units, converted_ir.units)
    )
    ledger.append(
        LossLedgerEntry(
            information="units",
            original=source_ir.units,
            converted=converted_ir.units,
            status="preserved" if source_ir.units == converted_ir.units else ("unverified" if units_ok else "modified"),
            evidence="ir.units",
        )
    )

    # 2. Bounding-box / geometry drift check
    bb_a = source_ir.geometry.get("bbox")
    bb_b = converted_ir.geometry.get("bbox")
    bb_delta = _bbox_max_delta(bb_a, bb_b)
    drift_warn = _scale_ratio_warning(bb_a, bb_b)
    if drift_warn:
        warnings.append(drift_warn)

    if bb_delta is None:
        geom_status: LedgerStatus = "unverified"
        geom_note = "Missing bounding box in one or both IRs."
    elif bb_delta <= bbox_tol_mm:
        geom_status = "preserved"
        geom_note = f"Max bbox size delta {bb_delta} <= tol {bbox_tol_mm}."
    else:
        geom_status = "modified"
        geom_note = f"Max bbox size delta {bb_delta} exceeds tol {bbox_tol_mm}."
    ledger.append(
        LossLedgerEntry(
            information="solid_geometry_bbox",
            original=str((bb_a or {}).get("size")),
            converted=str((bb_b or {}).get("size")),
            status=geom_status,
            evidence="geometry.bbox.size",
            note=geom_note,
        )
    )

    # 3. Topology / face / watertightness
    fa = source_ir.topology.get("advanced_faces")
    fb = converted_ir.topology.get("advanced_faces")
    if fa is not None or fb is not None:
        t_status: LedgerStatus = "preserved" if fa == fb else ("lost" if fb is None else "modified")
        ledger.append(
            LossLedgerEntry(
                information="brep_topology_faces",
                original=str(fa),
                converted=str(fb),
                status=t_status,
                evidence="topology.advanced_faces",
            )
        )

    # 4. Assembly hierarchy
    n_ca, n_cb = len(source_ir.assembly), len(converted_ir.assembly)
    if n_ca or n_cb:
        if n_ca == n_cb:
            names_a = {c.name for c in source_ir.assembly}
            names_b = {c.name for c in converted_ir.assembly}
            a_status: LedgerStatus = "preserved" if names_a == names_b else "modified"
        elif n_cb == 0:
            a_status = "lost"
        else:
            a_status = "modified"
        ledger.append(
            LossLedgerEntry(
                information="assembly_hierarchy",
                original=f"{n_ca} component(s)",
                converted=f"{n_cb} component(s)",
                status=a_status,
                evidence="assembly",
            )
        )

    # 5. Parametric feature history
    n_fa, n_fb = len(source_ir.features), len(converted_ir.features)
    if n_fa or n_fb:
        if n_fa > 0 and n_fb == 0:
            f_status: LedgerStatus = "lost"
            f_note = "Parametric feature history was dropped during translation."
        elif any(f.origin == "reconstructed_ai" for f in converted_ir.features):
            f_status = "reconstructed"
            f_note = "Contains AI-reconstructed features; NOT original design intent."
        elif n_fa == n_fb:
            f_status = "preserved"
            f_note = ""
        else:
            f_status = "modified"
            f_note = ""
        ledger.append(
            LossLedgerEntry(
                information="feature_history",
                original=f"{n_fa} feature(s)",
                converted=f"{n_fb} feature(s)",
                status=f_status,
                evidence="features",
                note=f_note,
            )
        )

    # 6. PMI / GD&T
    pa = bool(source_ir.pmi.get("present"))
    pb = bool(converted_ir.pmi.get("present"))
    if pa or pb:
        p_status: LedgerStatus = "unverified" if (pa and pb) else ("lost" if pa and not pb else "modified")
        ledger.append(
            LossLedgerEntry(
                information="pmi_gdt",
                original="present" if pa else "absent",
                converted="present" if pb else "absent",
                status=p_status,
                evidence="pmi.token_counts",
                note="Presence matched only; semantic PMI validation requires NIST/OCCT XDE." if p_status == "unverified" else "",
            )
        )

    # 7. Persistent identity map
    id_a = len(source_ir.persistent_ids)
    id_b = len(converted_ir.persistent_ids)
    if id_a or id_b:
        has_recon = any(pid.origin == "reconstructed_heuristic" for pid in converted_ir.persistent_ids)
        if id_a > 0 and id_b == 0:
            i_status: LedgerStatus = "lost"
        elif has_recon:
            i_status = "reconstructed"
        elif id_a == id_b:
            i_status = "preserved"
        else:
            i_status = "modified"
        ledger.append(
            LossLedgerEntry(
                information="persistent_identity",
                original=f"{id_a} id(s)",
                converted=f"{id_b} id(s)",
                status=i_status,
                evidence="persistent_ids",
            )
        )

    statuses = [e.status for e in ledger]
    if "lost" in statuses or "modified" in statuses:
        overall: Literal["preserved", "partial", "degraded", "unverified"] = "degraded" if "lost" in statuses else "partial"
    elif "unverified" in statuses or "reconstructed" in statuses:
        overall = "unverified"
    else:
        overall = "preserved"

    return FidelityReport(
        source_filename=source_ir.source_provenance.get("filename", "source"),
        converted_filename=converted_ir.source_provenance.get("filename", "converted"),
        overall_status=overall,
        bbox_max_delta=bb_delta,
        units_match=units_ok,
        ledger=ledger,
        warnings=warnings,
    )


@dataclass
class RoundTripReport:
    forward_check: FidelityReport
    round_trip_check: FidelityReport
    cycle_summary: str
    direct_source_verified: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "forward_check": self.forward_check.to_dict(),
            "round_trip_check": self.round_trip_check.to_dict(),
            "cycle_summary": self.cycle_summary,
            "direct_source_verified": self.direct_source_verified,
        }


def check_round_trip(
    original_a: CanonicalCadIR,
    intermediate_b: CanonicalCadIR,
    reexported_a: CanonicalCadIR,
    bbox_tol_mm: float = 0.05,
) -> RoundTripReport:
    """Validate BOTH direct forward fidelity (A -> B) and full round-trip fidelity (A -> B -> A)."""
    fwd = validate_fidelity(original_a, intermediate_b, bbox_tol_mm=bbox_tol_mm)
    rt = validate_fidelity(original_a, reexported_a, bbox_tol_mm=bbox_tol_mm)
    summary = (
        f"Forward A->B: {fwd.overall_status} | Round-trip A->B->A: {rt.overall_status}. "
        f"Note: round-trip checks never substitute for direct A->B validation."
    )
    return RoundTripReport(forward_check=fwd, round_trip_check=rt, cycle_summary=summary)
