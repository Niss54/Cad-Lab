"""Adaptive CAD Performance Platform core package.

Implements the research-backed, safety-first performance layer for Cad-Lab:
- Phase 0: Read-only 6-layer CAD Performance Profiler (STL, OBJ, 3MF, STEP, DXF, DWG, DesignTemplate JSON)
- Phase 1: Reversible, approval-gated Optimization Planner (never mutates original CAD files)
- Phase 2: Task-Aware LOD Planner (viewport-only) & Duplicate Geometry Fingerprinting
- Phase 3: Salsa-style Incremental Rebuild DAG with Red-Green verification, backdating, and semantic TopoIds
- Phase 4: Predictive Memory Budget Manager & Runtime Health Watchdog
- Benchmark Harness: Reproducible, honest timing + tracemalloc measurements (zero fabricated numbers)
"""

from perf.benchmark import BenchmarkResult, compare_benchmarks, run_dag_benchmark, run_profile_benchmark
from perf.dag import IncrementalDAG, IncrementalReport, MissingTopoError, TopoId, analyze_template_dag, build_template_dag
from perf.native import analyze_stl_rust, check_stl_topology_cpp, native_capabilities
from perf.optimizer import (
    DuplicateReport,
    LodDecision,
    MemoryBudgetManager,
    OptimizationAction,
    SceneComponent,
    assess_runtime_health,
    assign_task_aware_lod,
    build_optimization_plan,
    detect_duplicates,
)
from perf.profiler import LayerAssessment, PerformanceReport, analyze_file, float32_ulp

__all__ = [
    "BenchmarkResult",
    "DuplicateReport",
    "IncrementalDAG",
    "IncrementalReport",
    "LayerAssessment",
    "LodDecision",
    "MemoryBudgetManager",
    "MissingTopoError",
    "OptimizationAction",
    "PerformanceReport",
    "SceneComponent",
    "TopoId",
    "analyze_file",
    "analyze_stl_rust",
    "analyze_template_dag",
    "assess_runtime_health",
    "assign_task_aware_lod",
    "build_optimization_plan",
    "build_template_dag",
    "check_stl_topology_cpp",
    "compare_benchmarks",
    "detect_duplicates",
    "float32_ulp",
    "native_capabilities",
    "run_dag_benchmark",
    "run_profile_benchmark",
]
