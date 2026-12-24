"""Adaptive Intelligence & Runtime Safety Modules:
- Approach A: Task-Aware Geometry LOD Planner (viewport-only; exact geometry untouched)
- Approach D: Duplicate Geometry Fingerprinting & Instancing Analysis
- Approach E: Predictive Memory Budget Manager (priority + LRU eviction with active-task protection)
- Approach F: Runtime Health & Crash-Prevention Watchdog (investigates leaks; never blindly hides them)
- Approach G: Reversible, Approval-Gated Optimization Planner
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from perf.profiler import PerformanceReport

LodTier = Literal["FULL", "HIGH", "MEDIUM", "LOW", "PROXY"]
PressureLevel = Literal["normal", "elevated", "high", "critical"]

# Display-only LOD triangle retention ratios (estimates for planning viewport budgets)
LOD_RATIOS: dict[LodTier, float] = {
    "FULL": 1.0,
    "HIGH": 0.65,
    "MEDIUM": 0.30,
    "LOW": 0.10,
    "PROXY": 0.02,
}


@dataclass
class SceneComponent:
    component_id: str
    triangles: int
    camera_distance: float = 100.0
    is_selected: bool = False
    is_mating_surface: bool = False
    is_related_assembly: bool = False
    is_visible: bool = True
    transform_key: str | None = None


@dataclass
class LodDecision:
    component_id: str
    tier: LodTier
    priority_score: float
    original_triangles: int
    estimated_display_triangles: int
    authority: Literal["viewport_only"] = "viewport_only"
    exact_geometry_preserved: bool = True
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def assign_task_aware_lod(
    components: list[SceneComponent],
    near_dist: float = 200.0,
    far_dist: float = 1500.0,
) -> dict[str, Any]:
    """Assign viewport-only LOD tiers using BOTH camera distance AND user engineering task priority.

    Exact B-Rep geometry, measurements, collisions, and manufacturing exports always stay authoritative.
    """
    decisions: list[LodDecision] = []
    orig_total = 0
    disp_total = 0

    for c in components:
        orig_total += c.triangles
        if not c.is_visible and not c.is_selected and not c.is_mating_surface:
            tier: LodTier = "PROXY"
            score = 0.05
            reason = "Hidden unrelated component -> minimum resident proxy."
        elif c.is_selected:
            tier = "FULL"
            score = 1.0
            reason = "Active selected task component -> full visual quality."
        elif c.is_mating_surface:
            tier = "HIGH"
            score = 0.88
            reason = "Mating/interface surface for active task -> high visual quality."
        elif c.is_related_assembly:
            tier = "MEDIUM" if c.camera_distance > far_dist else "HIGH"
            score = 0.72 if tier == "HIGH" else 0.58
            reason = "Connected/related assembly component."
        else:
            # Camera-distance falloff for unrelated visible components
            if c.camera_distance <= near_dist:
                tier = "MEDIUM"
                score = 0.45
                reason = "Unrelated component close to camera."
            elif c.camera_distance <= far_dist:
                tier = "LOW"
                score = 0.25
                reason = "Mid-range unrelated component."
            else:
                tier = "LOW" if c.triangles < 5000 else "PROXY"
                score = 0.12
                reason = "Distant unrelated component."

        est_tris = max(12 if c.triangles >= 12 else c.triangles, int(round(c.triangles * LOD_RATIOS[tier])))
        disp_total += est_tris
        decisions.append(
            LodDecision(
                component_id=c.component_id,
                tier=tier,
                priority_score=round(score, 3),
                original_triangles=c.triangles,
                estimated_display_triangles=est_tris,
                reason=reason,
            )
        )

    reduction_pct = (
        round((1.0 - (disp_total / orig_total)) * 100.0, 2) if orig_total > 0 else 0.0
    )
    return {
        "authority": "viewport_only",
        "exact_geometry_preserved": True,
        "basis": "heuristic_estimate",
        "original_triangles": orig_total,
        "estimated_display_triangles": disp_total,
        "estimated_triangle_reduction_pct": reduction_pct,
        "decisions": [d.to_dict() for d in decisions],
    }


@dataclass
class DuplicateReport:
    total_items: int
    unique_geometries: int
    redundant_copies: int
    groups: list[dict[str, Any]]
    estimated_memory_saved_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def fingerprint_mesh_bytes(vertices: list[tuple[float, float, float]], decimals: int = 3) -> str:
    """Compute a deterministic translation-normalized geometry SHA-256 fingerprint."""
    if not vertices:
        return hashlib.sha256(b"empty").hexdigest()
    # Subtract centroid so identical parts at different positions share the same fingerprint
    n = float(len(vertices))
    cx = sum(v[0] for v in vertices) / n
    cy = sum(v[1] for v in vertices) / n
    cz = sum(v[2] for v in vertices) / n
    norm = sorted(
        (round(v[0] - cx, decimals), round(v[1] - cy, decimals), round(v[2] - cz, decimals))
        for v in vertices
    )
    h = hashlib.sha256()
    for p in norm:
        h.update(struct.pack("<ddd", p[0], p[1], p[2]))
    return h.hexdigest()


def detect_duplicates(named_geometries: dict[str, list[tuple[float, float, float]]], decimals: int = 3) -> DuplicateReport:
    """Group components with identical geometry fingerprints into shared-instance sets."""
    buckets: dict[str, list[str]] = defaultdict(list)
    for name, verts in named_geometries.items():
        fp = fingerprint_mesh_bytes(verts, decimals=decimals)
        buckets[fp].append(name)

    total = len(named_geometries)
    unique = len(buckets)
    redundant = max(0, total - unique)
    groups = [
        {"fingerprint": fp[:16], "count": len(names), "members": sorted(names)}
        for fp, names in buckets.items()
        if len(names) > 1
    ]
    groups.sort(key=lambda g: g["count"], reverse=True)
    saved_ratio = round(redundant / total, 4) if total > 0 else 0.0
    return DuplicateReport(
        total_items=total,
        unique_geometries=unique,
        redundant_copies=redundant,
        groups=groups,
        estimated_memory_saved_ratio=saved_ratio,
    )


@dataclass
class _ResidentChunk:
    chunk_id: str
    size_bytes: int
    priority: float
    lod_tier: LodTier
    last_used_seq: int
    protected: bool = False


class MemoryBudgetManager:
    """Predictive RAM/VRAM chunk budgeter that retains active-task geometry under pressure."""

    def __init__(self, budget_bytes: int) -> None:
        if budget_bytes <= 0:
            raise ValueError("budget_bytes must be positive")
        self.budget_bytes = budget_bytes
        self._chunks: dict[str, _ResidentChunk] = {}
        self._seq = 0

    @property
    def used_bytes(self) -> int:
        return sum(c.size_bytes for c in self._chunks.values())

    @property
    def utilization(self) -> float:
        return self.used_bytes / self.budget_bytes

    def pressure_level(self) -> PressureLevel:
        u = self.utilization
        if u >= 0.95:
            return "critical"
        if u >= 0.85:
            return "high"
        if u >= 0.70:
            return "elevated"
        return "normal"

    def touch(
        self,
        chunk_id: str,
        size_bytes: int,
        priority: float,
        lod_tier: LodTier = "HIGH",
        protected: bool = False,
    ) -> dict[str, Any]:
        """Insert or access a chunk, evicting lowest-priority LRU non-protected chunks if over budget."""
        self._seq += 1
        evicted: list[str] = []

        if chunk_id in self._chunks:
            c = self._chunks[chunk_id]
            c.size_bytes = size_bytes
            c.priority = priority
            c.lod_tier = lod_tier
            c.last_used_seq = self._seq
            c.protected = protected
        else:
            self._chunks[chunk_id] = _ResidentChunk(
                chunk_id=chunk_id,
                size_bytes=size_bytes,
                priority=priority,
                lod_tier=lod_tier,
                last_used_seq=self._seq,
                protected=protected,
            )

        while self.used_bytes > self.budget_bytes:
            candidates = [
                c for c in self._chunks.values() if not c.protected and c.chunk_id != chunk_id
            ]
            if not candidates:
                break
            # Evict lowest priority first, breaking ties by oldest last_used_seq (LRU)
            victim = min(candidates, key=lambda c: (c.priority, c.last_used_seq))
            del self._chunks[victim.chunk_id]
            evicted.append(victim.chunk_id)

        return {
            "chunk_id": chunk_id,
            "evicted": evicted,
            "used_bytes": self.used_bytes,
            "budget_bytes": self.budget_bytes,
            "utilization": round(self.utilization, 4),
            "pressure": self.pressure_level(),
            "over_budget": self.used_bytes > self.budget_bytes,
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "resident_chunks": len(self._chunks),
            "used_bytes": self.used_bytes,
            "budget_bytes": self.budget_bytes,
            "utilization": round(self.utilization, 4),
            "pressure": self.pressure_level(),
        }


def assess_runtime_health(
    ram_percent: float | None = None,
    vram_percent: float | None = None,
    gdi_objects: int | None = None,
    longest_op_s: float | None = None,
) -> dict[str, Any]:
    """Evaluate runtime crash-risk conditions without blindly hiding resource leaks."""
    warnings: list[dict[str, str]] = []
    overall: PressureLevel = "normal"

    def _bump(level: PressureLevel) -> None:
        nonlocal overall
        order = {"normal": 0, "elevated": 1, "high": 2, "critical": 3}
        if order[level] > order[overall]:
            overall = level

    if ram_percent is not None:
        if ram_percent >= 92:
            _bump("critical")
            warnings.append({"metric": "ram_percent", "level": "critical", "advice": "Evict non-active display caches and pause background prefetches before OS swapping causes freezes."})
        elif ram_percent >= 80:
            _bump("high")
            warnings.append({"metric": "ram_percent", "level": "high", "advice": "Reduce mesh cache budget and downgrade distant viewport LOD."})

    if vram_percent is not None:
        if vram_percent >= 92:
            _bump("critical")
            warnings.append({"metric": "vram_percent", "level": "critical", "advice": "Throttle new GPU chunk uploads and evict inactive high-res viewport buffers."})
        elif vram_percent >= 82:
            _bump("high")
            warnings.append({"metric": "vram_percent", "level": "high", "advice": "Switch unrelated assembly components to LOW/PROXY display LOD."})

    if gdi_objects is not None:
        if gdi_objects >= 8500:
            _bump("critical")
            warnings.append({
                "metric": "gdi_objects",
                "level": "critical",
                "advice": "Approaching Windows 10,000 GDI handle default limit. Save work and restart host CAD session; investigate handle leaks (e.g., add-ins or unclosed documents) rather than blindly raising GDIProcessHandleQuota.",
            })
        elif gdi_objects >= 6500:
            _bump("elevated")
            warnings.append({
                "metric": "gdi_objects",
                "level": "elevated",
                "advice": "Monitor GDI object growth over time to catch resource leaks early before editing stability is affected.",
            })

    if longest_op_s is not None and longest_op_s >= 30.0:
        _bump("high" if longest_op_s >= 120.0 else "elevated")
        warnings.append({
            "metric": "longest_op_s",
            "level": "high" if longest_op_s >= 120.0 else "elevated",
            "advice": "Long-running CAD operation detected. Consider running inside an isolated worker process with timeout and cancellation support.",
        })

    return {
        "overall_status": overall,
        "metrics": {
            "ram_percent": ram_percent,
            "vram_percent": vram_percent,
            "gdi_objects": gdi_objects,
            "longest_op_s": longest_op_s,
        },
        "warnings": warnings,
    }


@dataclass
class OptimizationAction:
    id: str
    title: str
    layer: str
    action_type: str
    risk: Literal["safe_reversible", "requires_review"]
    rationale: str
    preserves_exact_geometry: bool = True
    reversible: bool = True
    requires_approval: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_optimization_plan(report: PerformanceReport) -> list[OptimizationAction]:
    """Produce a safe, reversible, approval-gated optimization plan from a PerformanceReport."""
    actions: list[OptimizationAction] = []
    geom = report.geometry_metrics
    prec = report.precision_risk
    dupes = report.duplicate_signals

    if prec.get("risk") in ("medium", "high", "critical"):
        actions.append(
            OptimizationAction(
                id="rebase_display_rte",
                title="Enable CPU double-precision origin rebase (RTC/RTE) for viewport",
                layer="gpu_rendering",
                action_type="viewport_transform",
                risk="safe_reversible",
                rationale=prec.get("note", "Geometry coordinates are far from origin and lose float32 precision on GPU."),
            )
        )

    tris = geom.get("triangles") or 0
    if tris > 25_000:
        actions.append(
            OptimizationAction(
                id="task_aware_lod",
                title="Apply Task-Aware viewport LOD while keeping exact source authoritative",
                layer="gpu_rendering",
                action_type="display_lod",
                risk="safe_reversible",
                rationale=f"File contains {tris:,} triangles; reducing detail on unrelated/distant parts reduces viewport cost without altering engineering geometry.",
            )
        )

    if geom.get("degenerate_triangles", 0) > 0:
        actions.append(
            OptimizationAction(
                id="inspect_degenerate_tris",
                title="Review degenerate zero-area triangles in a separate validated copy",
                layer="geometry_complexity",
                action_type="copy_validation",
                risk="requires_review",
                rationale=f"Detected {geom['degenerate_triangles']:,} zero-area triangles. Never auto-delete without validating against original source.",
            )
        )

    rep_signal = (
        dupes.get("instanced_extra_copies")
        or dupes.get("estimated_repeated_instances")
        or dupes.get("repeated_block_inserts")
        or dupes.get("duplicate_triangles")
        or 0
    )
    if rep_signal > 0:
        actions.append(
            OptimizationAction(
                id="share_duplicate_geometry",
                title="Deduplicate repeated geometry into shared buffers with transforms",
                layer="ram_memory",
                action_type="instancing_cache",
                risk="safe_reversible",
                rationale=f"Detected {rep_signal:,} repeated geometry/instance signal(s); sharing display buffers avoids redundant memory allocation.",
            )
        )

    if report.format == "dwg":
        actions.append(
            OptimizationAction(
                id="sidecar_dwg_sanitize",
                title="Run read-only copy through AutoCAD Core Console (accoreconsole) audit & purge",
                layer="software_architecture",
                action_type="sidecar_copy",
                risk="requires_review",
                rationale="Inspect and remove orphaned DGN linetypes, RegApps, and excess annotative scales on a separate copy before reopening.",
            )
        )

    if report.format == "design_template":
        depth = geom.get("dag", {}).get("depth", 0)
        if depth >= 3 or geom.get("expensive_ops", 0) >= 2:
            actions.append(
                OptimizationAction(
                    id="enable_incremental_dag",
                    title="Enable Salsa-style incremental DAG evaluation with backdating",
                    layer="cpu_computation",
                    action_type="compute_cache",
                    risk="safe_reversible",
                    rationale=f"Parametric template has DAG depth {depth} and {geom.get('expensive_ops', 0)} expensive op(s); unchanged branches can reuse cached results.",
                )
            )

    if report.format == "step":
        actions.append(
            OptimizationAction(
                id="sidecar_occt_validate",
                title="Validate STEP topology with OpenCASCADE in isolated worker process",
                layer="geometry_complexity",
                action_type="sidecar_validation",
                risk="safe_reversible",
                rationale="Check B-Rep validity and generate a separate lightweight display proxy without modifying the authoritative STEP file.",
            )
        )

    # Always recommend baseline profiling if any layer is unknown
    if any(l.basis == "needs_runtime_profiling" for l in report.layers):
        actions.append(
            OptimizationAction(
                id="capture_runtime_baseline",
                title="Capture runtime profiler baseline (CPU/RAM/VRAM/P95 frame time)",
                layer="software_architecture",
                action_type="telemetry",
                risk="safe_reversible",
                rationale="One or more layers cannot be diagnosed statically; measure real runtime behavior before changing hardware or CAD settings.",
            )
        )

    return actions
