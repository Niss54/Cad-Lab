"""Tests for Cad-Lab Loss-Aware Multi-CAD Interoperability (`interop/`)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from interop import (
    IRFeature,
    build_ir_from_file,
    check_round_trip,
    detect_format,
    preflight_compatibility,
    recommend_route,
    validate_fidelity,
)

ROOT = Path(__file__).resolve().parents[1]


def test_format_detection_step_dwg_dxf_parasolid_and_native(tmp_path: Path) -> None:
    step_242 = tmp_path / "gear.step"
    step_242.write_text(
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF'));\nENDSEC;\nEND-ISO-10303-21;\n",
        encoding="utf-8",
    )
    info = detect_format(step_242)
    assert info.format_id == "step"
    assert info.schema_version == "AP242"
    assert info.requires_commercial_sdk is False

    dwg = tmp_path / "floor.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 32)
    dinfo = detect_format(dwg)
    assert dinfo.format_id == "dwg"
    assert "R2018" in dinfo.schema_version
    assert dinfo.requires_commercial_sdk is True

    dxf = tmp_path / "plate.dxf"
    dxf.write_text("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1015\n0\nENDSEC\n0\nEOF\n", encoding="utf-8")
    assert detect_format(dxf).schema_version == "R2000"

    xt = tmp_path / "block.x_t"
    xt.write_text("parasolid", encoding="utf-8")
    assert detect_format(xt).format_id == "parasolid_xt"

    r3dm = tmp_path / "shell.3dm"
    r3dm.write_bytes(b"3D Geometry File Format")
    rinfo = detect_format(r3dm)
    assert rinfo.detected_app_hint == "rhino"
    assert "toolkit" in rinfo.notes[0].lower()


def test_adaptive_router_respects_kernel_intent_and_target_version() -> None:
    # Same Parasolid kernel -> XT primary, AP242 fallback
    r_same = recommend_route("solidworks", "nx", intent="editing")
    assert r_same.same_kernel_family is True
    assert "Parasolid XT" in r_same.recommended_format

    # Cross-kernel manufacturing -> STEP AP242
    r_mfg = recommend_route("catia", "freecad", intent="manufacturing")
    assert r_mfg.same_kernel_family is False
    assert "AP242" in r_mfg.recommended_format

    # Viewing -> lightweight mesh
    r_view = recommend_route("solidworks", "freecad", intent="viewing")
    assert "glTF" in r_view.recommended_format or "3MF" in r_view.recommended_format

    # Target AutoCAD version policy respected
    r_dwg = recommend_route("autocad", "autocad", intent="editing", target_dwg_version="R2013/AC1027")
    assert "R2013/AC1027" in r_dwg.target_version_note


def test_preflight_loss_prediction() -> None:
    pf_stl = preflight_compatibility("step", "stl", has_pmi=True, has_feature_history=True, has_assembly=True)
    assert pf_stl["capabilities"]["feature_history"]["status"] == "lost"
    assert pf_stl["capabilities"]["pmi_gdt"]["status"] == "lost"
    assert pf_stl["capabilities"]["solid_geometry"]["status"] == "partial"

    pf_242 = preflight_compatibility("solidworks", "ap242", has_pmi=True, has_feature_history=True, has_assembly=True)
    assert pf_242["capabilities"]["feature_history"]["status"] == "lost"
    assert pf_242["capabilities"]["pmi_gdt"]["status"] == "unverified"
    assert pf_242["capabilities"]["solid_geometry"]["status"] == "preserved"


def test_real_repo_step_vs_stl_loss_ledger_and_unit_drift() -> None:
    step_ir = build_ir_from_file(ROOT / "docs" / "print" / "mb169ck_stand" / "part.step")
    stl_ir = build_ir_from_file(ROOT / "docs" / "print" / "mb169ck_stand" / "part.stl")
    tpl_ir = build_ir_from_file(ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json")

    assert step_ir.units == "mm"
    assert len(tpl_ir.features) > 0
    assert tpl_ir.features[0].origin == "original_parametric"

    rep = validate_fidelity(step_ir, stl_ir)
    assert any(e.information == "brep_topology_faces" and e.status == "lost" for e in rep.ledger)
    assert "do NOT alone prove" in rep.caveat

    # Simulate 25.4x mm/inch drift warning
    scaled_ir = replace(
        stl_ir,
        geometry={
            **stl_ir.geometry,
            "bbox": {"size": [s * 25.4 for s in stl_ir.geometry["bbox"]["size"]]},
        },
    )
    drift_rep = validate_fidelity(stl_ir, scaled_ir)
    assert any("25.4" in w for w in drift_rep.warnings)

    # Reconstructed feature must be explicitly labeled `reconstructed`, never `preserved`
    recon_ir = replace(
        tpl_ir,
        features=[IRFeature(canonical_id="ftr_r1", op="hole", source_id="h1", origin="reconstructed_ai", confidence=0.82)],
    )
    recon_rep = validate_fidelity(tpl_ir, recon_ir)
    assert any(e.information == "feature_history" and e.status == "reconstructed" for e in recon_rep.ledger)

    rt = check_round_trip(step_ir, stl_ir, step_ir)
    assert rt.direct_source_verified is True
    assert "Forward A->B" in rt.cycle_summary
