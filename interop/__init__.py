"""Loss-Aware Intelligent CAD Interoperability Platform (`interop/`) for Cad-Lab.

Implements the research-grounded, provenance-preserving interoperability layer:
- Format & version detection (STEP AP203/AP214/AP242, IGES, Parasolid XT, DWG, DXF, STL, OBJ, 3MF, DesignTemplate JSON, native hints)
- Target-version & intent-aware Format Router (viewing / editing / manufacturing / archival)
- Preflight Compatibility Analyzer (predicts preserved / partial / lost / unverified BEFORE conversion)
- Provenance-Preserving Canonical CAD-IR (exact geometry metadata, topology, assembly graph, metadata, PMI, parametric nodes, persistent ID map)
- CAD Information Loss Ledger (strictly distinguishes original vs reconstructed vs lost vs unverified)
- Geometry & Semantic Fidelity Validator + Round-Trip Checker (A -> IR -> B -> IR -> Compare + direct A vs final check)
"""

from interop.ir import CanonicalCadIR, IRComponent, IRFeature, IRPersistentId, build_ir_from_file
from interop.router import FormatInfo, RouteRecommendation, detect_format, preflight_compatibility, recommend_route
from interop.validator import (
    FidelityReport,
    LossLedgerEntry,
    RoundTripReport,
    check_round_trip,
    validate_fidelity,
)

__all__ = [
    "CanonicalCadIR",
    "FidelityReport",
    "FormatInfo",
    "IRComponent",
    "IRFeature",
    "IRPersistentId",
    "LossLedgerEntry",
    "RoundTripReport",
    "RouteRecommendation",
    "build_ir_from_file",
    "check_round_trip",
    "detect_format",
    "preflight_compatibility",
    "recommend_route",
    "validate_fidelity",
]
