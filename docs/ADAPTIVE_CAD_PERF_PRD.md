# Adaptive CAD Performance Platform — Engineering PRD

**Author:** niss  
**Repository:** `https://github.com/Niss54/Cad-Lab`  
**Status:** Phase 0–3 core foundation implemented in `perf/` and `api/perf.py`

---

## 1. Problem Statement & Core Hypothesis

Heavy 2D drawings and large 3D CAD assemblies cause lag, UI freezes, and crashes across six distinct bottleneck layers:

1. **Geometry & file complexity** — high triangle/face counts, degenerate geometry, orphaned metadata.
2. **CPU & computation** — sequential parametric rebuild chains, constraint solving, expensive boolean/fillet ops.
3. **GPU & rendering** — tessellation bloat, draw-call pressure, IEEE 754 `float32` coordinate precision collapse far from origin.
4. **RAM & memory** — duplicate geometry copies, unshared meshes, unbounded caches, allocation spikes.
5. **Storage & I/O** — large files, slow disk reads, network/SMB lock contention.
6. **Software architecture** — blocking UI threads, full linear recomputation, poor caching, resource/handle leaks.

**Core Research Hypothesis (*Attention-Aware Predictive CAD Runtime*):**  
> CAD software should allocate computational and visual resources according to engineering task relevance, predicted user interaction, dependency impact, and real hardware budgets — rather than treating every component equally or blindly assuming every slowdown is a GPU problem.

---

## 2. Hard Safety Rules & Evidence Discipline

1. **Original source files remain authoritative.** The profiler opens files read-only and records their SHA-256 hash. Display LODs never replace exact B-Rep geometry, measurements, collision checks, or manufacturing exports.
2. **No blind auto-healing or auto-deletion.** Any cleanup/defeaturing runs on a separate validated copy and requires explicit user approval.
3. **Every assessment states its evidence basis:** `measured`, `heuristic_estimate`, or `needs_runtime_profiling`.
4. **Zero fabricated benchmarks.** All timings/deltas come from reproducible runs (`time.perf_counter_ns()` + `tracemalloc`) on the actual host.
5. **Explicit corrections to common overclaims:**
   - Do **not** blindly bump Windows `GDIProcessHandleQuota` to hide leaks — monitor GDI handles and investigate growth above 6,500–8,500 first.
   - Do **not** assume a universal `pagefile = 2× RAM` rule or a universal Parasolid `1 km` limit without primary vendor documentation.
   - Do **not** port exact B-Rep Surface-Surface Intersection (SSI) onto GPUs blindly (keep exact topology on CPU; use GPU for culling, rendering, LOD, sparse grids).
   - Do **not** assume free open-source STEP-to-XKT conversion in xeokit (check commercial vs community licensing per format).
   - Do **not** rewrite a full industrial Parasolid competitor in Rust for MVP.

---

## 3. System Architecture

```mermaid
flowchart TD
    IN["Input CAD Files (STL / OBJ / 3MF / STEP / DXF / DWG / DesignTemplate JSON)"] --> PROF["perf/profiler.py\nRead-Only 6-Layer Profiler + SHA-256 + float32 ULP"]
    PROF --> PLAN["perf/optimizer.py\nReversible Approval-Gated Optimization Planner"]
    PROF --> DAG["perf/dag.py\nSalsa-Style Incremental DAG + Backdating + TopoId"]
    PROF --> LOD["perf/optimizer.py\nTask-Aware LOD Planner (viewport_only)"]
    PROF --> DUP["perf/optimizer.py\nDuplicate Geometry Fingerprinting"]
    MEM["perf/optimizer.py\nPredictive MemoryBudgetManager + Health Watchdog"] --> LOD
    BENCH["perf/benchmark.py\nWarmup + P50/P95/P99 + tracemalloc Harness"] --> PROF
    BENCH --> DAG
    API["api/perf.py (/perf/*)"] --> PROF
    API --> DAG
    API --> LOD
    API --> MEM
```

---

## 4. Module Boundaries

| Module | Responsibility | External Deps |
|---|---|---|
| `perf/profiler.py` | Read-only parsing for STL (bin/ASCII), OBJ, 3MF (zip-bomb guarded), STEP (ISO-10303-21 entity & assembly heuristic), DXF (entities/layers/INSERT/HATCH), DWG (header version + `accoreconsole` recommendation), Caliper `DesignTemplate` JSON; IEEE 754 `float32` ULP precision analyzer; 6-layer bottleneck report. | Python 3.12 stdlib |
| `perf/dag.py` | `IncrementalDAG` with monotonic revision counter, Red-Green verification (`changed_at` / `verified_at`), output-hash **backdating**, provenance-based `TopoId` (`MissingTopoError` on deleted upstream nodes), `build_template_dag()` / `analyze_template_dag()`. | Python 3.12 stdlib |
| `perf/optimizer.py` | `assign_task_aware_lod()` (`FULL`/`HIGH`/`MEDIUM`/`LOW`/`PROXY`, `viewport_only`), `detect_duplicates()` (centroid-normalized SHA-256), `MemoryBudgetManager` (active-task protection + priority/LRU eviction), `assess_runtime_health()`, `build_optimization_plan()`. | Python 3.12 stdlib |
| `perf/benchmark.py` | Repeatable warmup + `perf_counter_ns` + `tracemalloc` harness reporting exact median/P95/P99/min/max and `compare_benchmarks()` deltas. | Python 3.12 stdlib |
| `perf/cli.py` | `python -m perf {analyze,plan,bench,dag-demo} <file>`. | Python 3.12 stdlib |
| `api/perf.py` | FastAPI router mounted at `/perf` (`/health`, `/samples`, `/analyze-sample`, `/analyze`, `/lod`, `/dag`). | FastAPI, Pydantic, optional `psutil` |

---

## 5. API Contract (`/perf`)

- `GET /perf/health` — Returns runtime pressure status (`normal`/`elevated`/`high`/`critical`), memory metrics (when `psutil` is installed), and actionable warnings.
- `GET /perf/samples` — Lists bundled CAD files under `docs/print`, `exports`, and `grammar/examples`.
- `POST /perf/analyze-sample` — Profiles a safe repo-relative sample path (path-traversal rejected) and returns `{report, plan}`.
- `POST /perf/analyze` — Multipart upload (50 MB cap, temp dir deleted automatically), returns `{report, plan}`.
- `POST /perf/lod` — Accepts scene components with task flags (`is_selected`, `is_mating_surface`, `is_related_assembly`, `is_visible`) and camera distance; returns viewport-only LOD decisions + estimated triangle reduction.
- `POST /perf/dag` — Analyzes a `DesignTemplate` JSON dependency graph and optionally simulates editing a single parameter to report `recomputed`, `cache_hits`, and `backdated` nodes.

---

## 6. Phased Execution Roadmap & Acceptance Criteria

| Phase | Deliverable | Acceptance Criteria | Status |
|---|---|---|---|
| **0** | 6-layer read-only profiler & benchmark harness | Exact SHA-256 immutability, evidence labels on every layer, reproducible P50/P95/P99 + `tracemalloc` output, passes pytest on repo CAD files. | **Implemented** |
| **1** | Sidecar preprocessing & reversible plan | Never mutates source files; flags zip bombs, degenerate triangles, far-from-origin float32 risk, DWG `accoreconsole` handoff, STEP OCCT validation handoff. | **Core implemented** (host `accoreconsole` / OCCT workers are next integration) |
| **2** | Task-Aware LOD + duplicate fingerprinting | Selected/mating parts retain `FULL`/`HIGH` quality; unrelated distant/hidden parts downgrade; `authority == "viewport_only"` invariant enforced; centroid-normalized duplicate grouping verified. | **Core implemented** |
| **3** | Incremental DAG + semantic `TopoId` | Single-param edit recomputes only affected subgraph; identical output hash triggers backdating; deleted dependency raises `MissingTopoError`. | **Core implemented** (wire into `grammar/compile.py` CadQuery cache next) |
| **4** | Predictive memory manager & watchdog | Protected active chunks never evicted during normal overflow; GDI warning investigates leaks before quota changes. | **Core implemented** |
| **5** | Benchmark datasets & UI integration | Collect real heavy DWG/STEP/STL/assembly fixtures; integrate `/perf` panel into `ui/src/`; compare host open/rebuild/P95 frame time before vs after with confidence intervals. | **Planned** |
| **6** | Experimental R&D | Optional B-Rep GNN recommender (read-only suggestions, never auto-delete) and hybrid SDF/Manifold backend for lattice/mesh workloads. | **Future R&D** |
