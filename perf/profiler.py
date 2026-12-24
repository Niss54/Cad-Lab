"""Phase 0: Read-only CAD Performance Profiler & Sidecar Inspector.

Every file is opened read-only and fingerprinted with SHA-256 so the original
authoritative CAD source is never modified. Every bottleneck assessment is
explicitly labeled with its evidence basis:
- "measured": computed directly from the file bytes, structure, or OS counters
- "heuristic_estimate": derived rule-of-thumb risk signal (not a runtime timing)
- "needs_runtime_profiling": cannot be determined statically from the file alone
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

Severity = Literal["low", "medium", "high", "critical", "unknown"]
EvidenceBasis = Literal["measured", "heuristic_estimate", "needs_runtime_profiling"]

# Safety caps matching api/imports.py for untrusted 3MF archives
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_UNZIPPED_BYTES = 400 * 1024 * 1024
MAX_ZIP_RATIO = 150

# DWG version header map (official Autodesk magic prefixes)
DWG_VERSIONS = {
    b"AC1015": "AutoCAD 2000/2000i/2002",
    b"AC1018": "AutoCAD 2004/2005/2006",
    b"AC1021": "AutoCAD 2007/2008/2009",
    b"AC1024": "AutoCAD 2010/2011/2012",
    b"AC1027": "AutoCAD 2013/2014/2015/2016/2017",
    b"AC1032": "AutoCAD 2018-2026",
}


@dataclass
class LayerAssessment:
    layer: str
    severity: Severity
    basis: EvidenceBasis
    summary: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class PerformanceReport:
    path: str
    filename: str
    format: str
    size_bytes: int
    source_sha256: str
    read_only: bool
    read_time_ms: float
    parse_time_ms: float
    geometry_metrics: dict[str, Any]
    precision_risk: dict[str, Any]
    duplicate_signals: dict[str, Any]
    layers: list[LayerAssessment]
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def float32_ulp(value: float) -> float:
    """Return the exact IEEE 754 binary32 ULP (step between adjacent float32 values) at `value`."""
    if not math.isfinite(value):
        return float("inf")
    packed = struct.pack("<f", max(-3.4e38, min(3.4e38, float(value))))
    f32 = struct.unpack("<f", packed)[0]
    bits = struct.unpack("<I", packed)[0] & 0x7FFFFFFF
    if bits == 0x7F800000:
        return float("inf")
    next_bits = (bits + 1) if bits < 0x7F7FFFFF else bits - 1
    f32_next = struct.unpack("<f", struct.pack("<I", next_bits))[0]
    return abs(f32_next - abs(f32))


def _assess_precision(max_abs_coord: float | None, assumed_unit: str = "mm") -> dict[str, Any]:
    """Evaluate IEEE 754 float32 coordinate precision loss when geometry is far from (0,0,0)."""
    if max_abs_coord is None or not math.isfinite(max_abs_coord):
        return {
            "max_abs_coord": None,
            "unit": assumed_unit,
            "float32_ulp": None,
            "risk": "unknown",
            "basis": "needs_runtime_profiling",
            "note": "No coordinate bounds extracted from this file format.",
        }
    ulp = float32_ulp(max_abs_coord)
    # In mm: ULP >= 0.1 mm affects precision snapping; >= 1.0 mm causes visible jitter
    if assumed_unit == "m":
        ulp_mm = ulp * 1000.0
    else:
        ulp_mm = ulp
    if ulp_mm >= 1.0:
        risk = "critical"
    elif ulp_mm >= 0.1:
        risk = "high"
    elif ulp_mm >= 0.01:
        risk = "medium"
    else:
        risk = "low"
    if risk == "low":
        note = (
            f"At |coord|={max_abs_coord:,.3f} {assumed_unit}, binary32 ULP is {ulp:.6f} {assumed_unit} "
            f"(~{ulp_mm:.6f} mm). Coordinates are near origin; float32 GPU precision is healthy."
        )
    else:
        note = (
            f"At |coord|={max_abs_coord:,.3f} {assumed_unit}, binary32 ULP is {ulp:.6f} {assumed_unit} "
            f"(~{ulp_mm:.4f} mm). Use CPU double-precision rebase (RTC) or split-translation RTE for GPU viewports."
        )
    return {
        "max_abs_coord": round(max_abs_coord, 4),
        "unit": assumed_unit,
        "float32_ulp": ulp,
        "float32_ulp_mm_est": round(ulp_mm, 6),
        "risk": risk,
        "basis": "measured",
        "note": note,
    }


def _update_bbox(
    bbox: list[float] | None, x: float, y: float, z: float
) -> list[float]:
    if bbox is None:
        return [x, y, z, x, y, z]
    if x < bbox[0]:
        bbox[0] = x
    if y < bbox[1]:
        bbox[1] = y
    if z < bbox[2]:
        bbox[2] = z
    if x > bbox[3]:
        bbox[3] = x
    if y > bbox[4]:
        bbox[4] = y
    if z > bbox[5]:
        bbox[5] = z
    return bbox


def _bbox_summary(bbox: list[float] | None) -> dict[str, Any]:
    if bbox is None:
        return {"min": None, "max": None, "size": None, "max_abs_coord": None}
    mn = [round(bbox[0], 4), round(bbox[1], 4), round(bbox[2], 4)]
    mx = [round(bbox[3], 4), round(bbox[4], 4), round(bbox[5], 4)]
    size = [round(mx[i] - mn[i], 4) for i in range(3)]
    max_abs = max(abs(v) for v in bbox)
    return {"min": mn, "max": mx, "size": size, "max_abs_coord": max_abs}


def _triangle_area(v0: tuple[float, float, float], v1: tuple[float, float, float], v2: tuple[float, float, float]) -> float:
    ax, ay, az = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
    bx, by, bz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
    cx = ay * bz - az * by
    cy = az * bx - ax * bz
    cz = ax * by - ay * bx
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def _quantized_tri_sig(
    v0: tuple[float, float, float],
    v1: tuple[float, float, float],
    v2: tuple[float, float, float],
    decimals: int = 3,
) -> tuple[tuple[float, float, float], ...]:
    pts = [
        (round(p[0], decimals), round(p[1], decimals), round(p[2], decimals))
        for p in (v0, v1, v2)
    ]
    pts.sort()
    return tuple(pts)


def _parse_stl(data: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    is_binary = False
    tri_count = 0
    if len(data) >= 84:
        (declared,) = struct.unpack_from("<I", data, 80)
        if len(data) == 84 + 50 * declared:
            is_binary = True
            tri_count = declared

    bbox: list[float] | None = None
    degenerate = 0
    unique_tris: set[tuple[tuple[float, float, float], ...]] = set()
    unique_verts: set[tuple[float, float, float]] = set()
    # Cap duplicate hash tracking on huge meshes to keep profiler memory bounded
    track_dupes = tri_count <= 250_000 or not is_binary
    duplicate_tris = 0

    if is_binary:
        offset = 84
        for _ in range(tri_count):
            vals = struct.unpack_from("<12fH", data, offset)
            offset += 50
            v0 = (vals[3], vals[4], vals[5])
            v1 = (vals[6], vals[7], vals[8])
            v2 = (vals[9], vals[10], vals[11])
            bbox = _update_bbox(bbox, *v0)
            bbox = _update_bbox(bbox, *v1)
            bbox = _update_bbox(bbox, *v2)
            if _triangle_area(v0, v1, v2) <= 1e-12:
                degenerate += 1
            if track_dupes:
                for p in (v0, v1, v2):
                    unique_verts.add((round(p[0], 3), round(p[1], 3), round(p[2], 3)))
                sig = _quantized_tri_sig(v0, v1, v2)
                if sig in unique_tris:
                    duplicate_tris += 1
                else:
                    unique_tris.add(sig)
    else:
        text = data.decode("utf-8", errors="ignore")
        verts: list[tuple[float, float, float]] = []
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("vertex "):
                parts = s.split()
                if len(parts) >= 4:
                    try:
                        p = (float(parts[1]), float(parts[2]), float(parts[3]))
                    except ValueError:
                        continue
                    verts.append(p)
                    bbox = _update_bbox(bbox, *p)
                    if len(verts) == 3:
                        tri_count += 1
                        if _triangle_area(verts[0], verts[1], verts[2]) <= 1e-12:
                            degenerate += 1
                        if tri_count <= 250_000:
                            for q in verts:
                                unique_verts.add((round(q[0], 3), round(q[1], 3), round(q[2], 3)))
                            sig = _quantized_tri_sig(verts[0], verts[1], verts[2])
                            if sig in unique_tris:
                                duplicate_tris += 1
                            else:
                                unique_tris.add(sig)
                        verts.clear()

    bb = _bbox_summary(bbox)
    # Estimate unpacked GPU vertex+normal buffer (9 floats + 9 floats? standard unindexed 3 verts * (3 pos + 3 norm) * 4 bytes)
    est_gpu_bytes = tri_count * 3 * 6 * 4
    geom = {
        "encoding": "binary" if is_binary else "ascii",
        "triangles": tri_count,
        "unique_quantized_vertices": len(unique_verts) if unique_verts else None,
        "degenerate_triangles": degenerate,
        "bbox": bb,
        "estimated_gpu_buffer_bytes": est_gpu_bytes,
    }
    dupes = {
        "tracking_complete": track_dupes and tri_count <= 250_000,
        "duplicate_triangles": duplicate_tris if (track_dupes and tri_count <= 250_000) else None,
        "note": "Exact quantized (1e-3) triangle signature match." if tri_count <= 250_000 else "Skipped full triangle dedup above 250k triangles to bound RAM.",
    }
    return geom, dupes


def _parse_obj(data: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    text = data.decode("utf-8", errors="ignore")
    vertices = 0
    normals = 0
    uvs = 0
    faces = 0
    tri_est = 0
    objects: set[str] = set()
    groups: set[str] = set()
    bbox: list[float] | None = None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("v "):
            vertices += 1
            parts = s.split()
            if len(parts) >= 4:
                try:
                    bbox = _update_bbox(bbox, float(parts[1]), float(parts[2]), float(parts[3]))
                except ValueError:
                    pass
        elif s.startswith("vn "):
            normals += 1
        elif s.startswith("vt "):
            uvs += 1
        elif s.startswith("f "):
            faces += 1
            n = len(s.split()) - 1
            tri_est += max(1, n - 2)
        elif s.startswith("o "):
            objects.add(s[2:].strip())
        elif s.startswith("g "):
            groups.add(s[2:].strip())
    geom = {
        "vertices": vertices,
        "normals": normals,
        "texcoords": uvs,
        "faces": faces,
        "triangles": tri_est,
        "objects": len(objects),
        "groups": len(groups),
        "bbox": _bbox_summary(bbox),
        "estimated_gpu_buffer_bytes": tri_est * 3 * 6 * 4,
    }
    dupes = {
        "tracking_complete": False,
        "duplicate_objects": None,
        "note": "OBJ object instancing requires mesh-level canonicalization; use perf.optimizer.detect_duplicates.",
    }
    return geom, dupes


def _parse_3mf(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    with zipfile.ZipFile(path, "r") as z:
        infos = z.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"3MF archive has {len(infos)} entries (limit {MAX_ZIP_ENTRIES}).")
        total_unzipped = sum(i.file_size for i in infos)
        total_packed = max(1, sum(i.compress_size for i in infos))
        if total_unzipped > MAX_ZIP_UNZIPPED_BYTES or (total_unzipped / total_packed) > MAX_ZIP_RATIO:
            raise ValueError(
                f"3MF archive exceeds safety limits ({total_unzipped:,} bytes unpacked from {total_packed:,} packed)."
            )

        model_entries = [i.filename for i in infos if i.filename.lower().endswith(".model")]
        total_verts = 0
        total_tris = 0
        objects_count = 0
        build_item_refs: Counter[str] = Counter()
        bbox: list[float] | None = None

        for name in model_entries:
            xml_bytes = z.read(name)
            root = ET.fromstring(xml_bytes)
            for elem in root.iter():
                tag = elem.tag.rsplit("}", 1)[-1]
                if tag == "vertex":
                    total_verts += 1
                    try:
                        bbox = _update_bbox(
                            bbox,
                            float(elem.attrib["x"]),
                            float(elem.attrib["y"]),
                            float(elem.attrib["z"]),
                        )
                    except (KeyError, ValueError):
                        pass
                elif tag == "triangle":
                    total_tris += 1
                elif tag == "object":
                    objects_count += 1
                elif tag == "item":
                    oid = elem.attrib.get("objectid")
                    if oid:
                        build_item_refs[oid] += 1

    reused_objects = sum(1 for _, c in build_item_refs.items() if c > 1)
    extra_instances = sum(c - 1 for c in build_item_refs.values() if c > 1)
    geom = {
        "zip_entries": len(infos),
        "uncompressed_bytes": total_unzipped,
        "compression_ratio": round(total_unzipped / total_packed, 2),
        "model_files": len(model_entries),
        "objects": objects_count,
        "vertices": total_verts,
        "triangles": total_tris,
        "bbox": _bbox_summary(bbox),
        "estimated_gpu_buffer_bytes": total_tris * 3 * 6 * 4,
    }
    dupes = {
        "tracking_complete": True,
        "reused_object_ids": reused_objects,
        "instanced_extra_copies": extra_instances,
        "note": "Counted 3MF <build><item objectid=...> references sharing the same <object>.",
    }
    return geom, dupes


_STEP_ENTITY_RE = re.compile(rb"#\d+\s*=\s*([A-Z0-9_]+)\s*\(")
_STEP_POINT_RE = re.compile(
    rb"CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s*,\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s*,\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s*\)"
)


def _parse_step(data: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    counts: Counter[str] = Counter()
    for m in _STEP_ENTITY_RE.finditer(data):
        counts[m.group(1).decode("ascii", errors="ignore")] += 1

    bbox: list[float] | None = None
    point_samples = 0
    for m in _STEP_POINT_RE.finditer(data):
        try:
            x, y, z = float(m.group(1)), float(m.group(2)), float(m.group(3))
            bbox = _update_bbox(bbox, x, y, z)
            point_samples += 1
        except ValueError:
            pass
        if point_samples >= 100_000:
            break

    total_entities = sum(counts.values())
    products = counts.get("PRODUCT", 0)
    occurrences = counts.get("NEXT_ASSEMBLY_USAGE_OCCURRENCE", 0)
    faces = counts.get("ADVANCED_FACE", 0)
    solids = counts.get("MANIFOLD_SOLID_BREP", 0)
    bspline_surfs = counts.get("B_SPLINE_SURFACE", 0) + counts.get("B_SPLINE_SURFACE_WITH_KNOTS", 0)
    bspline_curves = counts.get("B_SPLINE_CURVE", 0) + counts.get("B_SPLINE_CURVE_WITH_KNOTS", 0)
    repeated_estimate = max(0, occurrences - products) if occurrences > 0 and products > 0 else 0

    geom = {
        "total_entities": total_entities,
        "products": products,
        "assembly_occurrences": occurrences,
        "manifold_solids": solids,
        "advanced_faces": faces,
        "edges": counts.get("EDGE_CURVE", 0),
        "cartesian_points": counts.get("CARTESIAN_POINT", 0),
        "bspline_surfaces": bspline_surfs,
        "bspline_curves": bspline_curves,
        "top_entities": dict(counts.most_common(12)),
        "bbox": _bbox_summary(bbox),
    }
    dupes = {
        "tracking_complete": True,
        "products": products,
        "assembly_occurrences": occurrences,
        "estimated_repeated_instances": repeated_estimate,
        "note": "Structural STEP heuristic: assembly occurrences exceeding unique PRODUCT definitions.",
    }
    return geom, dupes


def _parse_dxf(data: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    text = data.decode("utf-8", errors="ignore")
    lines = text.splitlines()
    entity_counts: Counter[str] = Counter()
    insert_blocks: Counter[str] = Counter()
    layers: set[str] = set()
    section: str | None = None
    bbox: list[float] | None = None
    cur_x = cur_y = cur_z = None
    in_entity: str | None = None

    i = 0
    n = len(lines)
    while i + 1 < n:
        code = lines[i].strip()
        val = lines[i + 1].strip()
        i += 2
        if code == "0" and val == "SECTION":
            section = None
            continue
        if code == "2" and section is None:
            section = val
            continue
        if code == "0" and val == "ENDSEC":
            section = None
            in_entity = None
            continue
        if section == "ENTITIES":
            if code == "0":
                if cur_x is not None and cur_y is not None:
                    bbox = _update_bbox(bbox, cur_x, cur_y, cur_z or 0.0)
                cur_x = cur_y = cur_z = None
                in_entity = val
                entity_counts[val] += 1
            elif code == "8" and val:
                layers.add(val)
            elif in_entity == "INSERT" and code == "2" and val:
                insert_blocks[val] += 1
            elif code == "10":
                try:
                    cur_x = float(val)
                except ValueError:
                    pass
            elif code == "20":
                try:
                    cur_y = float(val)
                except ValueError:
                    pass
            elif code == "30":
                try:
                    cur_z = float(val)
                except ValueError:
                    pass

    if cur_x is not None and cur_y is not None:
        bbox = _update_bbox(bbox, cur_x, cur_y, cur_z or 0.0)

    total_inserts = sum(insert_blocks.values())
    unique_blocks = len(insert_blocks)
    repeated_inserts = max(0, total_inserts - unique_blocks)
    geom = {
        "total_entities": sum(entity_counts.values()),
        "layers_used": len(layers),
        "hatches": entity_counts.get("HATCH", 0),
        "inserts": total_inserts,
        "unique_inserted_blocks": unique_blocks,
        "top_entities": dict(entity_counts.most_common(12)),
        "bbox": _bbox_summary(bbox),
    }
    dupes = {
        "tracking_complete": True,
        "unique_blocks": unique_blocks,
        "total_block_inserts": total_inserts,
        "repeated_block_inserts": repeated_inserts,
        "note": "Counted DXF INSERT block references.",
    }
    return geom, dupes


def _parse_dwg(data: bytes) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    magic = data[:6]
    version = DWG_VERSIONS.get(magic, f"Unknown ({magic.decode('ascii', errors='replace')})")
    notes = [
        "Proprietary binary DWG internals are not parsed by stdlib alone.",
        "For full AUDIT / RegApp purge / orphaned DGN cleanup / coordinate rebase, configure AutoCAD Core Console (accoreconsole.exe) as the Sidecar worker or export a DXF copy.",
    ]
    geom = {
        "dwg_magic": magic.decode("ascii", errors="replace"),
        "dwg_version": version,
        "native_entity_inspection": "requires_accoreconsole_or_oda",
    }
    dupes = {
        "tracking_complete": False,
        "note": "Requires accoreconsole.exe or DXF conversion for block-insert duplicate inspection.",
    }
    return geom, dupes, notes


def _parse_design_template(data: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    from perf.dag import analyze_template_dag

    tpl = json.loads(data.decode("utf-8"))
    dag_stats = analyze_template_dag(tpl)
    op_counts: Counter[str] = Counter(op.get("op", "unknown") for op in tpl.get("ops", []))
    expensive_ops = sum(op_counts.get(k, 0) for k in ("union", "cut", "intersect", "fillet", "chamfer", "shell", "loft"))
    geom = {
        "kind": "caliper_design_template",
        "params": len(tpl.get("params", [])),
        "ops": len(tpl.get("ops", [])),
        "expensive_ops": expensive_ops,
        "op_counts": dict(op_counts),
        "dag": dag_stats,
        "bbox": _bbox_summary(None),
    }
    dupes = {
        "tracking_complete": True,
        "note": "Parametric template inspected via dependency DAG; no duplicate mesh bodies.",
    }
    return geom, dupes


def _build_layers(
    fmt: str,
    size_bytes: int,
    read_ms: float,
    geom: dict[str, Any],
    precision: dict[str, Any],
    dupes: dict[str, Any],
) -> list[LayerAssessment]:
    layers: list[LayerAssessment] = []

    # 1. Geometry & file complexity
    tris = geom.get("triangles") or 0
    faces = geom.get("advanced_faces") or 0
    entities = geom.get("total_entities") or 0
    ops = geom.get("ops") or 0
    if fmt in ("stl", "obj", "3mf"):
        sev: Severity = "critical" if tris > 1_000_000 else "high" if tris > 200_000 else "medium" if tris > 25_000 else "low"
        layers.append(LayerAssessment("geometry_complexity", sev, "measured", f"{tris:,} triangles measured.", {"triangles": tris}))
    elif fmt == "step":
        sev = "high" if faces > 2000 or entities > 100_000 else "medium" if faces > 300 or entities > 15_000 else "low"
        layers.append(LayerAssessment("geometry_complexity", sev, "measured", f"{entities:,} STEP entities, {faces:,} advanced faces.", {"total_entities": entities, "advanced_faces": faces}))
    elif fmt == "dxf":
        sev = "high" if entities > 50_000 else "medium" if entities > 10_000 else "low"
        layers.append(LayerAssessment("geometry_complexity", sev, "measured", f"{entities:,} DXF entities across {geom.get('layers_used', 0)} layers.", {"total_entities": entities, "layers_used": geom.get("layers_used", 0)}))
    elif fmt == "design_template":
        exp_ops = geom.get("expensive_ops", 0)
        sev = "high" if exp_ops >= 8 or ops >= 20 else "medium" if exp_ops >= 3 or ops >= 10 else "low"
        layers.append(LayerAssessment("geometry_complexity", sev, "measured", f"{ops} parametric ops ({exp_ops} boolean/fillet/shell/loft).", {"ops": ops, "expensive_ops": exp_ops}))
    else:
        layers.append(LayerAssessment("geometry_complexity", "unknown", "needs_runtime_profiling", "Binary DWG requires accoreconsole or DXF export to measure entity complexity.", {}))

    # 2. CPU & computation
    if fmt == "design_template":
        depth = geom.get("dag", {}).get("depth", 0)
        exp_ops = geom.get("expensive_ops", 0)
        sev = "high" if depth >= 8 or exp_ops >= 6 else "medium" if depth >= 4 or exp_ops >= 3 else "low"
        layers.append(LayerAssessment("cpu_computation", sev, "measured", f"Dependency DAG depth {depth}; incremental rebuild can avoid recomputing untouched branches.", {"dag_depth": depth, "expensive_ops": exp_ops}))
    elif fmt == "step":
        bsplines = geom.get("bspline_surfaces", 0) + geom.get("bspline_curves", 0)
        sev = "high" if bsplines > 500 else "medium" if bsplines > 50 else "low"
        layers.append(LayerAssessment("cpu_computation", sev, "heuristic_estimate", f"{bsplines:,} B-spline curves/surfaces increase B-Rep rebuild and meshing cost.", {"bsplines": bsplines}))
    else:
        layers.append(LayerAssessment("cpu_computation", "unknown", "needs_runtime_profiling", "Exact rebuild/constraint CPU cost requires a live host CAD trace.", {}))

    # 3. GPU & rendering
    est_gpu = geom.get("estimated_gpu_buffer_bytes")
    prec_risk = precision.get("risk", "unknown")
    if est_gpu is not None:
        gpu_mb = est_gpu / (1024 * 1024)
        sev = "high" if gpu_mb > 128 or prec_risk in ("high", "critical") else "medium" if gpu_mb > 16 or prec_risk == "medium" else "low"
        layers.append(
            LayerAssessment(
                "gpu_rendering",
                sev,
                "heuristic_estimate",
                f"Estimated unindexed vertex+normal buffer ~{gpu_mb:.2f} MB; float32 precision risk is {prec_risk}.",
                {"estimated_gpu_buffer_mb": round(gpu_mb, 3), "precision_risk": prec_risk},
            )
        )
    else:
        sev = "high" if prec_risk in ("high", "critical") else "unknown"
        basis: EvidenceBasis = "heuristic_estimate" if prec_risk in ("high", "critical") else "needs_runtime_profiling"
        layers.append(
            LayerAssessment(
                "gpu_rendering",
                sev,
                basis,
                f"Frame time requires runtime profiling; float32 precision risk is {prec_risk}.",
                {"precision_risk": prec_risk},
            )
        )

    # 4. RAM & memory
    mb = size_bytes / (1024 * 1024)
    extra_inst = (
        dupes.get("instanced_extra_copies")
        or dupes.get("estimated_repeated_instances")
        or dupes.get("repeated_block_inserts")
        or 0
    )
    if mb > 250 or extra_inst > 500:
        ram_sev: Severity = "high"
    elif mb > 50 or extra_inst > 50:
        ram_sev = "medium"
    else:
        ram_sev = "low"
    layers.append(
        LayerAssessment(
            "ram_memory",
            ram_sev,
            "heuristic_estimate",
            f"On-disk footprint {mb:.2f} MB; repeated/instanced signals: {extra_inst}. Live peak RAM requires runtime profiling.",
            {"file_mb": round(mb, 3), "repeated_instance_signal": extra_inst},
        )
    )

    # 5. Storage & I/O
    io_sev: Severity = "high" if mb > 200 or read_ms > 500 else "medium" if mb > 50 or read_ms > 100 else "low"
    layers.append(
        LayerAssessment(
            "storage_io",
            io_sev,
            "measured",
            f"Local read-only load of {size_bytes:,} bytes took {read_ms:.2f} ms.",
            {"size_bytes": size_bytes, "read_time_ms": round(read_ms, 3)},
        )
    )

    # 6. Software architecture
    if fmt == "design_template":
        fanout = geom.get("dag", {}).get("max_fanout", 0)
        sev = "medium" if fanout >= 3 else "low"
        layers.append(
            LayerAssessment(
                "software_architecture",
                sev,
                "measured",
                f"DAG supports incremental red-green evaluation with backdating (max fan-out {fanout}).",
                {"max_fanout": fanout},
            )
        )
    elif fmt == "dwg":
        layers.append(
            LayerAssessment(
                "software_architecture",
                "unknown",
                "needs_runtime_profiling",
                "Run Sidecar accoreconsole sanitization to inspect RegApps, DGN linetypes, and annotative scales.",
                {},
            )
        )
    else:
        layers.append(
            LayerAssessment(
                "software_architecture",
                "unknown",
                "needs_runtime_profiling",
                "Host CAD blocking/UI thread behavior and GDI handle churn require live session telemetry.",
                {},
            )
        )

    return layers


def analyze_file(path: str | Path) -> PerformanceReport:
    """Safely inspect a CAD file in read-only mode and return a 6-layer PerformanceReport."""
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"CAD file not found: {p}")

    t_read0 = time.perf_counter_ns()
    with open(p, "rb") as f:
        data = f.read()
    read_ms = (time.perf_counter_ns() - t_read0) / 1e6
    sha = hashlib.sha256(data).hexdigest()

    suffix = p.suffix.lower()
    notes: list[str] = []
    t_parse0 = time.perf_counter_ns()

    if suffix == ".stl":
        fmt = "stl"
        # Prefer compiled native Rust fast-parser + C++20 topology sidecar when available!
        rust_res = None
        cpp_res = None
        try:
            from perf.native import analyze_stl_rust, check_stl_topology_cpp

            rust_res = analyze_stl_rust(p)
        except Exception as e:
            notes.append(f"Rust native STL parser unavailable/fallback used: {e}")

        if rust_res is not None:
            geom = {
                "engine": rust_res["engine"],
                "encoding": rust_res["encoding"],
                "triangles": rust_res["triangles"],
                "unique_quantized_vertices": rust_res["unique_quantized_vertices"],
                "degenerate_triangles": rust_res["degenerate_triangles"],
                "bbox": rust_res["bbox"] or _bbox_summary(None),
                "estimated_gpu_buffer_bytes": rust_res["triangles"] * 3 * 6 * 4,
                "native_read_time_ms": rust_res["read_time_ms"],
                "native_parse_time_ms": rust_res["parse_time_ms"],
            }
            dupes = {
                "tracking_complete": rust_res["tracking_complete"],
                "duplicate_triangles": rust_res["duplicate_triangles"],
                "note": "Computed by compiled Rust release binary (cad_fast_rs).",
            }
            if rust_res["encoding"] == "binary":
                try:
                    cpp_res = check_stl_topology_cpp(p)
                except Exception as e:
                    notes.append(f"C++ topology sidecar unavailable: {e}")
                if cpp_res is not None:
                    geom["cpp_topology"] = {
                        "engine": cpp_res["engine"],
                        "unique_edges": cpp_res["unique_edges"],
                        "boundary_edges": cpp_res["boundary_edges"],
                        "non_manifold_edges": cpp_res["non_manifold_edges"],
                        "watertight": cpp_res["watertight"],
                        "signed_volume": cpp_res["signed_volume"],
                        "parse_time_ms": cpp_res["parse_time_ms"],
                    }
        else:
            geom, dupes = _parse_stl(data)
            geom["engine"] = "python_stdlib"
    elif suffix == ".obj":
        fmt = "obj"
        geom, dupes = _parse_obj(data)
    elif suffix == ".3mf":
        fmt = "3mf"
        geom, dupes = _parse_3mf(p)
    elif suffix in (".step", ".stp"):
        fmt = "step"
        geom, dupes = _parse_step(data)
    elif suffix == ".dxf":
        fmt = "dxf"
        geom, dupes = _parse_dxf(data)
    elif suffix == ".dwg":
        fmt = "dwg"
        geom, dupes, dwg_notes = _parse_dwg(data)
        notes.extend(dwg_notes)
    elif suffix == ".json":
        fmt = "design_template"
        geom, dupes = _parse_design_template(data)
    else:
        raise ValueError(f"Unsupported format {suffix!r}. Supported: .stl, .obj, .3mf, .step, .stp, .dxf, .dwg, .json")

    parse_ms = (time.perf_counter_ns() - t_parse0) / 1e6
    max_abs = (geom.get("bbox") or {}).get("max_abs_coord")
    precision = _assess_precision(max_abs, assumed_unit="mm")
    layers = _build_layers(fmt, len(data), read_ms, geom, precision, dupes)

    # Confirm original file untouched if read_only invariant holds (no writes performed)
    return PerformanceReport(
        path=str(p),
        filename=p.name,
        format=fmt,
        size_bytes=len(data),
        source_sha256=sha,
        read_only=True,
        read_time_ms=round(read_ms, 3),
        parse_time_ms=round(parse_ms, 3),
        geometry_metrics=geom,
        precision_risk=precision,
        duplicate_signals=dupes,
        layers=layers,
        notes=notes,
    )
