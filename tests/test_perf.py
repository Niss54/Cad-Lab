"""Unit and integration tests for the Adaptive CAD Performance Platform (`perf/`)."""

from __future__ import annotations

import hashlib
import json
import struct
import zipfile
from pathlib import Path

import pytest

from perf import (
    IncrementalDAG,
    MemoryBudgetManager,
    MissingTopoError,
    SceneComponent,
    TopoId,
    analyze_file,
    analyze_template_dag,
    assess_runtime_health,
    assign_task_aware_lod,
    build_optimization_plan,
    build_template_dag,
    detect_duplicates,
    float32_ulp,
    run_dag_benchmark,
    run_profile_benchmark,
)

ROOT = Path(__file__).resolve().parents[1]


def _write_binary_stl(path: Path, triangles: list[tuple[tuple[float, float, float], ...]]) -> None:
    buf = bytearray(b"test stl".ljust(80, b"\x00"))
    buf += struct.pack("<I", len(triangles))
    for v0, v1, v2 in triangles:
        buf += struct.pack("<3f", 0.0, 0.0, 1.0)
        for v in (v0, v1, v2):
            buf += struct.pack("<3f", *v)
        buf += struct.pack("<H", 0)
    path.write_bytes(bytes(buf))


def test_source_immutability_and_binary_stl(tmp_path: Path) -> None:
    stl = tmp_path / "sample.stl"
    # Includes 1 valid tri, 1 duplicate tri, and 1 degenerate zero-area tri
    t1 = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))
    t_deg = ((0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (10.0, 0.0, 0.0))
    _write_binary_stl(stl, [t1, t1, t_deg])

    before_sha = hashlib.sha256(stl.read_bytes()).hexdigest()
    rep = analyze_file(stl)
    after_sha = hashlib.sha256(stl.read_bytes()).hexdigest()

    assert before_sha == after_sha == rep.source_sha256
    assert rep.read_only is True
    assert rep.format == "stl"
    assert rep.geometry_metrics["triangles"] == 3
    assert rep.geometry_metrics["degenerate_triangles"] == 1
    assert rep.duplicate_signals["duplicate_triangles"] == 1
    assert len(rep.layers) == 6

    plan = build_optimization_plan(rep)
    ids = {a.id for a in plan}
    assert "inspect_degenerate_tris" in ids
    assert "share_duplicate_geometry" in ids
    assert all(a.preserves_exact_geometry and a.reversible and a.requires_approval for a in plan)


def test_float32_ulp_precision_risk_far_from_origin(tmp_path: Path) -> None:
    stl = tmp_path / "utm.stl"
    base = 3_000_000.0
    _write_binary_stl(stl, [((base, 0.0, 0.0), (base + 10.0, 0.0, 0.0), (base, 10.0, 0.0))])
    rep = analyze_file(stl)
    assert float32_ulp(base) >= 0.2
    assert rep.precision_risk["risk"] in ("high", "critical")
    assert any(a.id == "rebase_display_rte" for a in build_optimization_plan(rep))


def test_dxf_inserts_and_layers(tmp_path: Path) -> None:
    dxf = tmp_path / "drawing.dxf"
    dxf.write_text(
        "\n".join([
            "0", "SECTION", "2", "ENTITIES",
            "0", "LINE", "8", "WALLS", "10", "0", "20", "0",
            "0", "INSERT", "8", "BOLTS", "2", "M6_BOLT", "10", "10", "20", "10",
            "0", "INSERT", "8", "BOLTS", "2", "M6_BOLT", "10", "20", "20", "10",
            "0", "INSERT", "8", "BOLTS", "2", "M6_BOLT", "10", "30", "20", "10",
            "0", "HATCH", "8", "FILL", "10", "0", "20", "0",
            "0", "ENDSEC", "0", "EOF",
        ]),
        encoding="utf-8",
    )
    rep = analyze_file(dxf)
    assert rep.format == "dxf"
    assert rep.geometry_metrics["layers_used"] == 3
    assert rep.geometry_metrics["hatches"] == 1
    assert rep.duplicate_signals["repeated_block_inserts"] == 2


def test_step_entity_and_instance_counts(tmp_path: Path) -> None:
    step = tmp_path / "asm.step"
    step.write_text(
        "\n".join([
            "ISO-10303-21;",
            "#1 = PRODUCT('bolt','bolt','',());",
            "#2 = NEXT_ASSEMBLY_USAGE_OCCURRENCE('1','b1','',#1,#1,$);",
            "#3 = NEXT_ASSEMBLY_USAGE_OCCURRENCE('2','b2','',#1,#1,$);",
            "#4 = ADVANCED_FACE('',(),#5,.T.);",
            "#5 = CARTESIAN_POINT('',(1.0,2.0,3.0));",
            "END-ISO-10303-21;",
        ]),
        encoding="utf-8",
    )
    rep = analyze_file(step)
    assert rep.format == "step"
    assert rep.geometry_metrics["products"] == 1
    assert rep.geometry_metrics["assembly_occurrences"] == 2
    assert rep.duplicate_signals["estimated_repeated_instances"] == 1


def test_dwg_honest_handoff(tmp_path: Path) -> None:
    dwg = tmp_path / "plan.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 64)
    rep = analyze_file(dwg)
    assert rep.format == "dwg"
    assert "AutoCAD 2018-2026" in rep.geometry_metrics["dwg_version"]
    assert any(a.id == "sidecar_dwg_sanitize" for a in build_optimization_plan(rep))


def test_3mf_rejects_oversized_entry_count(tmp_path: Path) -> None:
    bad = tmp_path / "bad.3mf"
    with zipfile.ZipFile(bad, "w") as z:
        for i in range(2005):
            z.writestr(f"e/{i}.txt", "x")
    with pytest.raises(ValueError, match="entries"):
        analyze_file(bad)


def test_incremental_dag_backdating_and_missing_topo() -> None:
    dag = IncrementalDAG()
    calls: dict[str, int] = {"a": 0, "b": 0, "c": 0, "independent": 0}

    def eval_a(deps):
        calls["a"] += 1
        # Quantized output: values 1 and 2 both map to 10 (triggers backdating!)
        return 10 if deps["x"] in (1, 2) else 20

    def eval_b(deps):
        calls["b"] += 1
        return deps["a"] * 2

    def eval_c(deps):
        calls["c"] += 1
        return deps["b"] + 1

    def eval_indep(deps):
        calls["independent"] += 1
        return deps["y"] + 5

    dag.set_input("x", 1)
    dag.set_input("y", 100)
    dag.add_node("a", "sketch", ["x"], eval_a, TopoId("a", "sketch", ("x",)))
    dag.add_node("b", "extrude", ["a"], eval_b)
    dag.add_node("c", "fillet", ["b"], eval_c)
    dag.add_node("independent", "pad", ["y"], eval_indep)

    r1 = dag.evaluate_all()
    assert set(r1.recomputed) == {"a", "b", "c", "independent"}

    # Change x from 1 -> 2: node `a` recomputes to SAME output (10) -> BACKDATED!
    # So `b`, `c`, and `independent` must ALL be cache hits!
    assert dag.set_input("x", 2) is True
    r2 = dag.evaluate_all()
    assert r2.recomputed == ["a"]
    assert r2.backdated == ["a"]
    assert set(r2.cache_hits) == {"b", "c", "independent"}
    assert calls == {"a": 2, "b": 1, "c": 1, "independent": 1}

    # Change x from 2 -> 3: `a`, `b`, `c` recompute; `independent` remains cached!
    dag.set_input("x", 3)
    r3 = dag.evaluate_all()
    assert set(r3.recomputed) == {"a", "b", "c"}
    assert "independent" in r3.cache_hits
    assert calls["independent"] == 1

    # Delete upstream node `b`: semantic TopoId must raise MissingTopoError explicitly
    dag.remove_node("b")
    dag.set_input("x", 4)
    with pytest.raises(MissingTopoError, match="ERR_MISSING_TOPO"):
        dag.evaluate_all()


def test_task_aware_lod_preserves_authority_and_priority() -> None:
    comps = [
        SceneComponent("selected_bracket", triangles=10_000, camera_distance=2000.0, is_selected=True),
        SceneComponent("mating_plate", triangles=10_000, camera_distance=1800.0, is_mating_surface=True),
        SceneComponent("related_bolt", triangles=10_000, camera_distance=500.0, is_related_assembly=True),
        SceneComponent("far_cover", triangles=10_000, camera_distance=2500.0),
        SceneComponent("hidden_core", triangles=10_000, camera_distance=100.0, is_visible=False),
    ]
    res = assign_task_aware_lod(comps)
    assert res["authority"] == "viewport_only"
    assert res["exact_geometry_preserved"] is True
    by_id = {d["component_id"]: d["tier"] for d in res["decisions"]}
    assert by_id["selected_bracket"] == "FULL"
    assert by_id["mating_plate"] == "HIGH"
    assert by_id["related_bolt"] == "HIGH"
    assert by_id["far_cover"] == "PROXY"
    assert by_id["hidden_core"] == "PROXY"
    assert res["estimated_triangle_reduction_pct"] > 0


def test_duplicate_geometry_fingerprinting() -> None:
    bolt_a = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    bolt_b_shifted = [(100.0, 50.0, 10.0), (101.0, 50.0, 10.0), (100.0, 51.0, 10.0)]
    bracket = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 5.0, 2.0)]
    rep = detect_duplicates({"bolt_1": bolt_a, "bolt_2": bolt_b_shifted, "bracket": bracket})
    assert rep.total_items == 3
    assert rep.unique_geometries == 2
    assert rep.redundant_copies == 1
    assert rep.groups[0]["count"] == 2


def test_memory_budget_protects_active_task() -> None:
    mgr = MemoryBudgetManager(budget_bytes=100)
    mgr.touch("active", size_bytes=60, priority=1.0, lod_tier="FULL", protected=True)
    mgr.touch("bg_low", size_bytes=30, priority=0.1, lod_tier="LOW")
    out = mgr.touch("bg_new", size_bytes=35, priority=0.5, lod_tier="MEDIUM")
    assert "bg_low" in out["evicted"]
    assert "active" not in out["evicted"]
    assert mgr.used_bytes == 95


def test_watchdog_gdi_investigates_leaks() -> None:
    h = assess_runtime_health(ram_percent=55.0, gdi_objects=9100, longest_op_s=45.0)
    assert h["overall_status"] == "critical"
    gdi_warn = next(w for w in h["warnings"] if w["metric"] == "gdi_objects")
    assert "investigate handle leaks" in gdi_warn["advice"]


def test_real_repo_cad_files_and_benchmarks() -> None:
    stl = ROOT / "docs" / "print" / "mb169ck_stand" / "part.stl"
    t3mf = ROOT / "docs" / "print" / "mb169ck_stand" / "part.3mf"
    step = ROOT / "docs" / "print" / "mb169ck_stand" / "part.step"
    tpl = ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"

    for f in (stl, t3mf, step, tpl):
        rep = analyze_file(f)
        assert rep.read_only is True
        assert len(rep.source_sha256) == 64
        assert len(rep.layers) == 6

    tpl_data = json.loads(tpl.read_text(encoding="utf-8"))
    stats = analyze_template_dag(tpl_data)
    assert stats["nodes"] == len(tpl_data["ops"])
    assert stats["has_cycle"] is False

    prof_bench = run_profile_benchmark(step, warmup=1, repeats=3)
    assert prof_bench.repeats == 3
    assert prof_bench.median_ms >= 0.0
    assert prof_bench.peak_python_bytes > 0

    dag_bench = run_dag_benchmark(tpl, repeats=5)
    assert dag_bench["baseline"]["repeats"] == 5
    if dag_bench["candidate"] is not None:
        assert dag_bench["comparison"] is not None


def test_incremental_dag_custom_hash_fn_backdates_distinct_objects() -> None:
    """Simulates CadQuery Solid objects: distinct object identity, identical geometry fingerprint -> backdate!"""

    class FakeSolid:
        def __init__(self, vol: float) -> None:
            self.vol = vol

    dag = IncrementalDAG()
    downstream_calls = 0

    def hash_solid(s: FakeSolid) -> str:
        return f"vol:{round(s.vol, 4)}"

    def make_base(deps):
        # Always yields volume 100.0 for both x=1 and x=2, but returns a NEW FakeSolid object each time
        return FakeSolid(100.0 if deps["x"] in (1, 2) else 250.0)

    def make_fillet(deps):
        nonlocal downstream_calls
        downstream_calls += 1
        return FakeSolid(deps["base"].vol - 5.0)

    dag.set_input("x", 1)
    dag.add_node("base", "box", ["x"], make_base, hash_fn=hash_solid)
    dag.add_node("fillet", "fillet", ["base"], make_fillet, hash_fn=hash_solid)

    r1 = dag.evaluate_all()
    assert set(r1.recomputed) == {"base", "fillet"}
    assert downstream_calls == 1

    # Change x: 1 -> 2 -> new FakeSolid(100.0), same fingerprint -> backdated, fillet skipped!
    dag.set_input("x", 2)
    r2 = dag.evaluate_all()
    assert r2.recomputed == ["base"]
    assert r2.backdated == ["base"]
    assert r2.cache_hits == ["fillet"]
    assert downstream_calls == 1

    # Change x: 2 -> 3 -> volume changes to 250.0 -> fillet recomputes!
    dag.set_input("x", 3)
    r3 = dag.evaluate_all()
    assert set(r3.recomputed) == {"base", "fillet"}
    assert downstream_calls == 2
