"""Tests and verification for native Rust (`cad_fast_rs`), C++ (`cad_sidecar`), and AutoCAD sidecar."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from integrations.autocad.run_accoreconsole import run_dwg_sanitize
from perf.native import analyze_stl_rust, check_stl_topology_cpp, cpp_binary, rust_binary
from perf.profiler import analyze_file


def _write_binary_stl(path: Path, triangles: list[tuple[tuple[float, float, float], ...]]) -> None:
    buf = bytearray(b"cad-lab native test".ljust(80, b"\x00"))
    buf += struct.pack("<I", len(triangles))
    for v0, v1, v2 in triangles:
        buf += struct.pack("<3f", 0.0, 0.0, 1.0)
        for v in (v0, v1, v2):
            buf += struct.pack("<3f", *v)
        buf += struct.pack("<H", 0)
    path.write_bytes(bytes(buf))


def _unit_cube_tris(include_top: bool = True) -> list[tuple[tuple[float, float, float], ...]]:
    p000, p100, p110, p010 = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)
    p001, p101, p111, p011 = (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (1.0, 1.0, 1.0), (0.0, 1.0, 1.0)
    tris = [
        # bottom (-Z)
        (p000, p010, p110), (p000, p110, p100),
        # front (-Y)
        (p000, p100, p101), (p000, p101, p001),
        # back (+Y)
        (p110, p010, p011), (p110, p011, p111),
        # left (-X)
        (p010, p000, p001), (p010, p001, p011),
        # right (+X)
        (p100, p110, p111), (p100, p111, p101),
    ]
    if include_top:
        # top (+Z)
        tris.extend([(p001, p101, p111), (p001, p111, p011)])
    return tris


@pytest.mark.skipif(rust_binary() is None, reason="cad_fast_rs release binary not built")
def test_rust_fast_parser_matches_python_sha256_and_counts(tmp_path: Path) -> None:
    stl = tmp_path / "rust_test.stl"
    t1 = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))
    t_deg = ((0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (10.0, 0.0, 0.0))
    _write_binary_stl(stl, [t1, t1, t_deg])

    expected_sha = hashlib.sha256(stl.read_bytes()).hexdigest()
    py_rep = analyze_file(stl)
    rs_rep = analyze_stl_rust(stl)
    assert rs_rep is not None
    assert rs_rep["engine"] == "rust_native"
    assert rs_rep["source_sha256"] == expected_sha == py_rep.source_sha256
    assert rs_rep["triangles"] == py_rep.geometry_metrics["triangles"] == 3
    assert rs_rep["degenerate_triangles"] == py_rep.geometry_metrics["degenerate_triangles"] == 1
    assert rs_rep["duplicate_triangles"] == py_rep.duplicate_signals["duplicate_triangles"] == 1


@pytest.mark.skipif(cpp_binary() is None, reason="cad_sidecar binary not built")
def test_cpp_sidecar_topology_closed_vs_open_cube(tmp_path: Path) -> None:
    closed_stl = tmp_path / "closed.stl"
    open_stl = tmp_path / "open.stl"
    _write_binary_stl(closed_stl, _unit_cube_tris(include_top=True))
    _write_binary_stl(open_stl, _unit_cube_tris(include_top=False))

    closed = check_stl_topology_cpp(closed_stl)
    assert closed is not None
    assert closed["watertight"] is True
    assert closed["boundary_edges"] == 0
    assert closed["non_manifold_edges"] == 0
    assert abs(closed["signed_volume"] - 1.0) < 1e-3

    opened = check_stl_topology_cpp(open_stl)
    assert opened is not None
    assert opened["watertight"] is False
    assert opened["boundary_edges"] == 4


def test_autocad_runner_refuses_inplace_overwrite_and_handles_missing_exe(tmp_path: Path) -> None:
    dwg = tmp_path / "sample.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 32)
    with pytest.raises(ValueError, match="overwrite original DWG"):
        run_dwg_sanitize(dwg, dwg)

    out = tmp_path / "sample_clean.dwg"
    res = run_dwg_sanitize(dwg, out)
    assert res["source_modified"] is False
    assert res["status"] in ("unavailable", "ok", "error")
