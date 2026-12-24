"""Provenance-Preserving Canonical CAD Intermediate Representation (CAD-IR).

Separately represents:
- Exact geometry & mesh metrics (via perf.profiler / native Rust & C++ sidecars)
- Topology counts (faces, edges, vertices, shells, solids, watertightness)
- Assembly graph (components, occurrences, names)
- Parametric features (when present in structured sources like DesignTemplate JSON)
- Metadata & PMI presence signals
- Source provenance (app hint, format, schema, SHA-256, timestamp)
- Persistent identity map (source_id -> canonical_id with confidence + origin tag)
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from interop.router import FormatInfo, detect_format
from perf.profiler import analyze_file

IdentityOrigin = Literal["source_native", "step_product_id", "reconstructed_heuristic"]


@dataclass
class IRPersistentId:
    canonical_id: str
    source_id: str
    kind: Literal["component", "feature", "param", "body"]
    origin: IdentityOrigin
    confidence: float = 1.0


@dataclass
class IRComponent:
    canonical_id: str
    name: str
    source_id: str
    instance_count: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class IRFeature:
    canonical_id: str
    op: str
    source_id: str
    deps: list[str] = field(default_factory=list)
    origin: Literal["original_parametric", "reconstructed_ai"] = "original_parametric"
    confidence: float = 1.0


@dataclass
class CanonicalCadIR:
    schema_version: str
    source_provenance: dict[str, Any]
    units: str
    geometry: dict[str, Any]
    topology: dict[str, Any]
    assembly: list[IRComponent]
    features: list[IRFeature]
    params: dict[str, Any]
    metadata: dict[str, Any]
    pmi: dict[str, Any]
    persistent_ids: list[IRPersistentId]
    extensions: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canon_id(prefix: str, key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


_STEP_PRODUCT_RE = re.compile(rb"#(\d+)\s*=\s*PRODUCT\s*\(\s*'([^']*)'\s*,\s*'([^']*)'")
_STEP_PMI_TOKENS = (
    b"DIMENSIONAL_SIZE",
    b"GEOMETRIC_TOLERANCE",
    b"DATUM_FEATURE",
    b"DRAUGHTING_CALLOUT",
    b"FLATNESS_TOLERANCE",
    b"POSITION_TOLERANCE",
)
_STEP_UNIT_RE = re.compile(rb"SI_UNIT\s*\(\s*([^,]*)\s*,\s*\.METRE\.")


def _enrich_step_ir(data: bytes) -> tuple[list[IRComponent], list[IRPersistentId], dict[str, Any], str]:
    comps: list[IRComponent] = []
    pids: list[IRPersistentId] = []
    for m in _STEP_PRODUCT_RE.finditer(data):
        ent_id = m.group(1).decode("ascii", errors="ignore")
        prod_name = m.group(3).decode("utf-8", errors="ignore") or m.group(2).decode("utf-8", errors="ignore") or f"product_{ent_id}"
        cid = _canon_id("cmp", f"step:{ent_id}:{prod_name}")
        comps.append(IRComponent(canonical_id=cid, name=prod_name, source_id=f"#{ent_id}"))
        pids.append(IRPersistentId(canonical_id=cid, source_id=f"#{ent_id}", kind="component", origin="step_product_id", confidence=1.0))

    pmi_hits: dict[str, int] = {}
    for tok in _STEP_PMI_TOKENS:
        cnt = data.count(tok)
        if cnt:
            pmi_hits[tok.decode("ascii").lower()] = cnt

    unit = "unknown"
    um = _STEP_UNIT_RE.search(data)
    if um:
        prefix = um.group(1).decode("ascii", errors="ignore").upper()
        if "MILLI" in prefix:
            unit = "mm"
        elif "$" in prefix:
            unit = "m"

    pmi = {
        "present": bool(pmi_hits),
        "semantic_validation": "requires_nist_or_occt_xde" if pmi_hits else "none_detected",
        "token_counts": pmi_hits,
    }
    return comps, pids, pmi, unit


def build_ir_from_file(path: str | Path, format_info: FormatInfo | None = None) -> CanonicalCadIR:
    """Build a CanonicalCadIR from a CAD file read-only without mutating the source."""
    p = Path(path).resolve()
    finfo = format_info or detect_format(p)
    raw = p.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()

    # Reuse perf.profiler where format is natively supported (also invokes Rust/C++ sidecars for STL!)
    geometry: dict[str, Any] = {}
    topology: dict[str, Any] = {}
    assembly: list[IRComponent] = []
    features: list[IRFeature] = []
    params: dict[str, Any] = {}
    metadata: dict[str, Any] = {"filename": p.name, "size_bytes": len(raw)}
    pmi: dict[str, Any] = {"present": False, "semantic_validation": "none_detected", "token_counts": {}}
    pids: list[IRPersistentId] = []
    units = "unknown"
    extensions: dict[str, Any] = {}

    supported_by_profiler = {"stl", "obj", "3mf", "step", "dxf", "dwg", "design_template"}
    if finfo.format_id in supported_by_profiler:
        rep = analyze_file(p)
        gm = rep.geometry_metrics
        geometry = {
            "bbox": gm.get("bbox"),
            "triangles": gm.get("triangles"),
            "estimated_gpu_buffer_bytes": gm.get("estimated_gpu_buffer_bytes"),
            "engine": gm.get("engine", "python_stdlib"),
            "precision_risk": rep.precision_risk,
        }
        topology = {
            "advanced_faces": gm.get("advanced_faces"),
            "edges": gm.get("edges"),
            "manifold_solids": gm.get("manifold_solids"),
            "degenerate_triangles": gm.get("degenerate_triangles"),
            "cpp_topology": gm.get("cpp_topology"),
        }
        metadata["duplicate_signals"] = rep.duplicate_signals
        if finfo.format_id == "step":
            assembly, pids, pmi, units = _enrich_step_ir(raw)
        elif finfo.format_id == "design_template":
            tpl = json.loads(raw.decode("utf-8"))
            units = "mm"
            for pr in tpl.get("params", []):
                pname = pr.get("name", "")
                params[pname] = pr
                cid = _canon_id("prm", f"caliper:{pname}")
                pids.append(IRPersistentId(canonical_id=cid, source_id=pname, kind="param", origin="source_native", confidence=1.0))
            for op in tpl.get("ops", []):
                oid = op.get("id", "")
                deps = [str(op[k]) for k in ("target", "a", "b") if k in op]
                cid = _canon_id("ftr", f"caliper:{oid}")
                features.append(IRFeature(canonical_id=cid, op=op.get("op", "op"), source_id=oid, deps=deps, origin="original_parametric", confidence=1.0))
                pids.append(IRPersistentId(canonical_id=cid, source_id=oid, kind="feature", origin="source_native", confidence=1.0))
            extensions["device_pose"] = tpl.get("device_pose")
            extensions["output"] = tpl.get("output")
        elif finfo.format_id in ("stl", "obj", "3mf"):
            units = "unitless_assume_mm" if finfo.format_id == "stl" else "file_declared_or_mm"
        elif finfo.format_id == "dxf":
            metadata["layers_used"] = gm.get("layers_used")
            metadata["hatches"] = gm.get("hatches")
            metadata["inserts"] = gm.get("inserts")
    else:
        extensions["note"] = f"Deep geometry parsing for {finfo.format_id!r} requires adapter {finfo.adapter!r}."

    provenance = {
        "source_path": str(p),
        "filename": p.name,
        "format": finfo.format_id,
        "schema_version": finfo.schema_version,
        "adapter": finfo.adapter,
        "requires_commercial_sdk": finfo.requires_commercial_sdk,
        "detected_app_hint": finfo.detected_app_hint,
        "source_sha256": sha,
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }

    return CanonicalCadIR(
        schema_version="cad-lab.ir.v1",
        source_provenance=provenance,
        units=units,
        geometry=geometry,
        topology=topology,
        assembly=assembly,
        features=features,
        params=params,
        metadata=metadata,
        pmi=pmi,
        persistent_ids=pids,
        extensions=extensions,
    )
