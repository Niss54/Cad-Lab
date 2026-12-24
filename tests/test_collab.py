"""Tests for Cad-Lab CAD Collaboration & Revision Control (`collab/`)."""

from __future__ import annotations

import copy
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from collab import (
    CollabConflictError,
    CollabStore,
    LockError,
    export_bundle,
    import_bundle,
    semantic_diff,
    three_way_merge,
)

ROOT = Path(__file__).resolve().parents[1]


def _sample_template() -> dict:
    return {
        "params": [
            {"name": "wall", "min": 2.0, "max": 8.0, "default": 4.0, "unit": "mm"},
            {"name": "width", "min": 40.0, "max": 120.0, "default": 80.0, "unit": "mm"},
        ],
        "ops": [
            {"op": "box", "id": "base", "size": ["$width", 40.0, "$wall"], "at": [0, 0, 0], "centered": True},
            {"op": "cylinder", "id": "pin", "radius": 3.0, "height": 10.0, "axis": "Z", "at": [0, 0, 5]},
        ],
        "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
        "output": "base",
    }


def test_content_addressed_deduplication_and_immutable_versions(tmp_path: Path) -> None:
    st = CollabStore(tmp_path / "store")
    proj = st.create_project("Bracket", author="niss")

    stl_bytes = b"solid bracket\nendsolid bracket\n"
    b1 = st.put_blob(stl_bytes)
    b2 = st.put_blob(stl_bytes)
    assert b1["sha256"] == b2["sha256"]
    assert b1["deduplicated"] is False
    assert b2["deduplicated"] is True
    assert st.blob_count() == 1

    r1 = st.commit_revision(
        proj["id"],
        "main",
        "niss",
        "Initial bracket",
        template=_sample_template(),
        artifacts={"part.stl": b1},
    )
    # Optimistic concurrency guard: stale expected_parent_id must reject
    with pytest.raises(CollabConflictError, match="Optimistic concurrency conflict"):
        st.commit_revision(proj["id"], "main", "teammate", "Stale write", expected_parent_id="rev_old")

    # Lightweight branch pointer copies zero blobs
    st.create_branch(proj["id"], "feat/ribs", "alice", from_branch="main")
    ver = st.create_version(proj["id"], "v1.0-review", r1["id"], "niss", note="Ready for design review")
    assert ver["revision_id"] == r1["id"]
    # Duplicate frozen version name must fail
    with pytest.raises(CollabConflictError, match="already exists"):
        st.create_version(proj["id"], "v1.0-review", r1["id"], "niss")


def test_semantic_diff_classification_and_numeric_deltas(tmp_path: Path) -> None:
    st = CollabStore(tmp_path / "store")
    proj = st.create_project("Stand", author="niss")

    base = _sample_template()
    dim_edit = copy.deepcopy(base)
    dim_edit["params"][0]["default"] = 6.0  # +2.0 mm wall

    topo_edit = copy.deepcopy(base)
    topo_edit["ops"].append({"op": "union", "id": "joined", "a": "base", "b": "pin"})
    topo_edit["output"] = "joined"

    r1 = st.commit_revision(proj["id"], "main", "niss", "Base", template=base)
    r2 = st.commit_revision(proj["id"], "main", "niss", "Thicker wall", template=dim_edit)
    r3 = st.commit_revision(proj["id"], "main", "niss", "Union pin", template=topo_edit)

    d12 = semantic_diff(r1, r2)
    assert d12.classification == "dimensional_change"
    assert d12.params["modified"][0]["name"] == "wall"
    assert d12.params["modified"][0]["changes"]["default"]["delta"] == 2.0

    d13 = semantic_diff(r1, r3)
    assert d13.classification == "topological_change"
    assert d13.ops["added"] == ["joined"]
    assert d13.output_changed is True


def test_three_way_merge_auto_and_conflict_resolution() -> None:
    base = _sample_template()

    # Disjoint edits -> clean auto-merge!
    ours = copy.deepcopy(base)
    ours["params"][0]["default"] = 5.0  # wall = 5
    theirs = copy.deepcopy(base)
    theirs["params"][1]["default"] = 100.0  # width = 100
    theirs["ops"].append({"op": "union", "id": "merged_op", "a": "base", "b": "pin"})

    clean_res = three_way_merge(base, ours, theirs)
    assert clean_res.clean is True
    assert clean_res.merged_template is not None
    by_name = {p["name"]: p["default"] for p in clean_res.merged_template["params"]}
    assert by_name["wall"] == 5.0
    assert by_name["width"] == 100.0
    assert any(op["id"] == "merged_op" for op in clean_res.merged_template["ops"])

    # Overlapping edit on param:wall -> explicit conflict!
    theirs_conflict = copy.deepcopy(base)
    theirs_conflict["params"][0]["default"] = 7.0
    conf_res = three_way_merge(base, ours, theirs_conflict)
    assert conf_res.clean is False
    assert len(conf_res.conflicts) == 1
    assert conf_res.conflicts[0].key == "param:wall"

    # Explicit resolution picks teammate's value cleanly
    resolved = three_way_merge(base, ours, theirs_conflict, resolutions={"param:wall": "theirs"})
    assert resolved.clean is True
    by_name_res = {p["name"]: p["default"] for p in resolved.merged_template["params"]}
    assert by_name_res["wall"] == 7.0


def test_layered_comments_approvals_and_ttl_locks(tmp_path: Path) -> None:
    st = CollabStore(tmp_path / "store")
    proj = st.create_project("Enclosure", author="niss")
    r1 = st.commit_revision(proj["id"], "main", "niss", "Rev 1", template=_sample_template())

    c1 = st.add_comment(
        proj["id"],
        "reviewer",
        "Check USB-C clearance",
        revision_id=r1["id"],
        layer="manufacturing_review",
        target_ref="base",
        anchor_xyz=[12.5, 0.0, 4.0],
    )
    assert c1["status"] == "open"
    resolved = st.resolve_comment(c1["id"], resolved_by="niss")
    assert resolved["status"] == "resolved"
    assert len(st.list_comments(proj["id"], layer="manufacturing_review")) == 1

    ap = st.set_review_status(proj["id"], r1["id"], "approved", "niss", note="Passes clearance check")
    assert ap["status"] == "approved"
    assert len(st.list_approvals(proj["id"], r1["id"])) == 1

    # Advisory checkout lock with TTL expiry
    t0 = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    st.acquire_lock(proj["id"], "housing.step", "alice", ttl_seconds=600, now_dt=t0)
    with pytest.raises(LockError, match="checked out by 'alice'"):
        st.acquire_lock(proj["id"], "housing.step", "bob", ttl_seconds=600, now_dt=t0 + timedelta(seconds=60))

    # After TTL expiry, bob can acquire cleanly (no permanent deadlock)
    st.acquire_lock(proj["id"], "housing.step", "bob", ttl_seconds=600, now_dt=t0 + timedelta(seconds=700))
    assert st.release_lock(proj["id"], "housing.step", "bob") is True


def test_portable_bundle_roundtrip_and_tamper_detection(tmp_path: Path) -> None:
    src_store = CollabStore(tmp_path / "src")
    dst_store = CollabStore(tmp_path / "dst")
    proj = src_store.create_project("MB169CK Stand", author="niss")

    stl = ROOT / "docs" / "print" / "mb169ck_stand" / "part.stl"
    tpl_path = ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"
    tpl = json.loads(tpl_path.read_text(encoding="utf-8"))
    art = src_store.put_file(stl)

    rev = src_store.commit_revision(proj["id"], "main", "niss", "Real stand rev", template=tpl, artifacts={"part.stl": art})
    src_store.add_comment(proj["id"], "alice", "Verify port cutout", revision_id=rev["id"], layer="qa")

    bundle = tmp_path / "stand.cadbundle.zip"
    exp = export_bundle(src_store, proj["id"], rev["id"], bundle)
    assert exp["blobs_packed"] == 2
    assert exp["comments_packed"] == 1

    imp = import_bundle(dst_store, bundle, imported_by="bob")
    assert imp["blobs_verified"] == 2
    assert imp["comments_imported"] == 1
    assert dst_store.get_blob(art["sha256"]) == stl.read_bytes()

    # Tamper with one blob inside the zip -> import must reject!
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(bundle, "r") as zin, zipfile.ZipFile(tampered, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == f"blobs/{art['sha256']}":
                data = b"CORRUPTED" + data
            zout.writestr(item, data)
    with pytest.raises(ValueError, match="integrity error"):
        import_bundle(dst_store, tampered)
