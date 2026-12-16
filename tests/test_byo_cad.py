"""Bring your own CAD: uploads, twins from a CAD file checked against their real shape, reviews of an uploaded part,
STEP export. Every file here is made by CadQuery or trimesh in the test."""

import asyncio
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import cadquery as cq
import pytest
import trimesh

# set before any worker pool starts, so spawned workers see the same folders
_TMP = Path(tempfile.mkdtemp(prefix="caliper_byo_"))
os.environ["IMPORTS_DIR"] = str(_TMP / "imports")
os.environ["TWINS_USER_DIR"] = str(_TMP / "twins_user")

from fastapi.testclient import TestClient  # noqa: E402

from api import imports as imports_api  # noqa: E402
from api import review as review_api  # noqa: E402
from api.main import app, imported_sheet  # noqa: E402
from checks.geometry import export_step  # noqa: E402
from checks.pool import make_pool  # noqa: E402
from checks.run_checks import run_checks  # noqa: E402
from grammar.compile import compile_template  # noqa: E402
from grammar.schema import DesignTemplate  # noqa: E402
from search.review import review_design  # noqa: E402
from twins.models import ConstraintSheet, DeviceTwin, load_twin  # noqa: E402
from twins.shapes import HULL  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(app)


def _offline(*args, **kwargs):
    # no Qwen in these tests: the fixes under test need none
    from llm.client import LLMError

    raise LLMError("offline in tests", {"retries": 0})


async def offline_chat(messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
    _offline()


def _stl(mesh: trimesh.Trimesh) -> bytes:
    return mesh.export(file_type="stl")


def _step(shape: cq.Shape) -> bytes:
    path = _TMP / f"made_{id(shape)}.step"
    cq.exporters.export(shape, str(path))
    return path.read_bytes()


def upload(name: str, data: bytes, **form) -> "TestClient.response":
    return client.post("/imports", files={"file": (name, data)}, data=form)


@pytest.fixture(scope="module", autouse=True)
def _no_pools_left():
    # the upload and STEP routes start worker pools; stop them, since other tests count this process's children
    yield
    imports_api._drop_workers()
    shared = review_api._pool
    review_api.shutdown_pool()
    if shared is not None:
        shared.shutdown(wait=True)


@pytest.fixture(scope="module")
def pool():
    p = make_pool(2)
    yield p
    p.shutdown(wait=True)


def test_step_from_cadquery_is_a_solid():
    part = cq.Workplane("XY").box(40, 30, 20).faces(">Z").hole(8).val()
    r = upload("bracket.step", _step(part))
    assert r.status_code == 200, r.text
    meta = r.json()
    assert meta["kind"] == "solid" and meta["watertight"] and meta["bodies"] == 1
    assert meta["bbox_mm"] == pytest.approx([40, 30, 20], abs=0.01)
    assert meta["bbox"]["in"][0] == pytest.approx(40 / 25.4, abs=1e-3)
    stl = client.get(f"/imports/{meta['id']}/stl")
    assert stl.status_code == 200 and len(stl.content) > 84
    step = client.get(meta["step_url"])
    assert step.status_code == 200 and step.content.lstrip().startswith(b"ISO-10303-21")


def test_stl_box_is_a_watertight_mesh_in_mm():
    r = upload("box.stl", _stl(trimesh.creation.box((10, 20, 30))))
    assert r.status_code == 200, r.text
    meta = r.json()
    assert meta["kind"] == "mesh" and meta["watertight"] and meta["triangles"] == 12 and meta["bodies"] == 1
    assert meta["units_assumed"] == "mm" and meta["check_note"] == ""
    assert meta["bbox_mm"] == pytest.approx([10, 20, 30])
    assert meta["volume_mm3"] == pytest.approx(6000, rel=1e-6)


def test_3mf_and_obj_uploads_are_read():
    # the two other mesh formats, written by trimesh; both come back as the same watertight 10 x 20 x 30 box
    box = trimesh.creation.box((10, 20, 30))
    for name, kind in (("box.3mf", "3mf"), ("box.obj", "obj")):
        data = box.export(file_type=kind)
        r = upload(name, data if isinstance(data, bytes) else data.encode())
        assert r.status_code == 200, (name, r.text)
        meta = r.json()
        assert meta["kind"] == "mesh" and meta["watertight"] and meta["triangles"] == 12, (name, meta)
        assert meta["bbox_mm"] == pytest.approx([10, 20, 30]), name
        assert meta["volume_mm3"] == pytest.approx(6000, rel=1e-6), name
        assert meta["step_url"] is None and client.get(meta["stl_url"]).status_code == 200


def test_open_stl_is_flagged():
    # a box missing three of its sides can't be filled, so the checks use its convex hull and say so
    box = trimesh.creation.box((10, 20, 30))
    keep = [i for i, n in enumerate(box.face_normals) if not (n[0] > 0.5 or n[1] > 0.5 or n[2] > 0.5)]
    r = upload("open.stl", _stl(trimesh.Trimesh(box.vertices, box.faces[keep])))
    assert r.status_code == 200, r.text
    meta = r.json()
    assert meta["watertight"] is False and meta["check_note"] == HULL


def test_holed_stl_is_repaired():
    # one missing side is a quad hole: filled, and said so
    box = trimesh.creation.box((10, 20, 30))
    keep = [i for i, n in enumerate(box.face_normals) if not n[2] > 0.5]
    meta = upload("holed.stl", _stl(trimesh.Trimesh(box.vertices, box.faces[keep]))).json()
    assert meta["watertight"] is False and "repaired" in meta["check_note"]
    assert meta["volume_mm3"] == pytest.approx(6000, rel=1e-3)


def test_wrong_files_are_refused():
    r = upload("notes.txt", b"hello")
    assert r.status_code == 415 and "STEP" in r.json()["detail"]
    r = upload("fake.stl", b"this is not a mesh at all" * 10)
    assert r.status_code == 415
    r = upload("fake.step", b"solid nope")
    assert r.status_code == 415 and "ISO-10303-21" in r.json()["detail"]


def test_uploads_need_no_passcode():
    # anyone can upload a part, also through the tunnel (its loopback connection with the visitor's address forwarded)
    box = _stl(trimesh.creation.box((10, 20, 30)))
    forwarded = {"X-Forwarded-For": "203.0.113.7", "Cf-Connecting-Ip": "203.0.113.7"}
    for headers in ({}, forwarded):
        r = client.post("/imports", files={"file": ("box.stl", box)}, headers=headers)
        assert r.status_code == 200, r.text
        assert client.get(f"/imports/{r.json()['id']}").status_code == 200
    # the route's own answer for an upload that doesn't exist, not a refusal
    r = client.post("/twins/from-import", json={"import_id": "imp_000000000000", "name": "x"}, headers=forwarded)
    assert r.status_code not in (401, 403), r.text


def test_oversize_is_refused():
    r = upload("huge.stl", b"\0" * (imports_api.MAX_BYTES + 1))
    assert r.status_code == 413


def test_3mf_zip_bomb_is_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("3D/3dmodel.model", b"\0" * (40 * 1024 * 1024))
    r = upload("bomb.3mf", buf.getvalue())
    assert r.status_code == 415 and "zip bomb" in r.json()["detail"]


def test_inches_are_rescaled_on_the_server():
    meta = upload("tiny.stl", _stl(trimesh.creation.box((1, 2, 3))), units="in").json()
    assert meta["units_assumed"] == "in"
    assert meta["bbox_mm"] == pytest.approx([25.4, 50.8, 76.2])
    back = client.post(f"/imports/{meta['id']}/units", json={"units": "mm"}).json()
    assert back["bbox_mm"] == pytest.approx([1, 2, 3])


def _l_device() -> cq.Shape:
    # a 100 x 20 x 10 base with a 20 x 20 x 70 arm standing on its right end
    base = cq.Workplane("XY").box(100, 20, 10, centered=(True, True, False))
    arm = cq.Workplane("XY").box(20, 20, 70, centered=(True, True, False)).translate((40, 0, 10))
    return base.union(arm).val()


def _notch_part() -> DesignTemplate:
    # a 30 x 20 x 30 block in the L's notch: inside the device's bounding box, 5 mm clear of the real shape
    return DesignTemplate.model_validate({
        "strategy": "block in the notch",
        "params": [{"name": "w", "min": 20, "max": 40, "default": 30, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
        "ops": [{"op": "box", "id": "part", "size": ["$w", 20, 30], "at": [-25, 0, 30], "centered": True}],
        "output": "part",
    })


def _twin_from(shape_bytes: bytes, name: str, filename: str, **extra) -> dict:
    meta = upload(filename, shape_bytes).json()
    r = client.post("/twins/from-import", json={"import_id": meta["id"], "name": name, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_twin_from_cad_is_checked_against_its_real_shape():
    entry = _twin_from(_step(_l_device()), "L bracket device", "l.step",
                       ports=[{"id": "usb_c", "face": "-X", "center_uv": [0, 5], "size_wh": [8, 4], "keepout_depth_mm": 10}])
    assert entry["accuracy"] == "from_cad" and entry["bbox_mm"] == pytest.approx([100, 20, 80], abs=0.01)
    assert entry["body"][0]["shape"] == "mesh" and entry["body"][0]["file"] == "body.brep"
    listed = {t["id"]: t for t in client.get("/twins").json()}
    assert listed[entry["id"]]["accuracy"] == "from_cad"
    twin = load_twin(entry["id"])
    sheet = imported_sheet(twin)
    real = run_checks(_notch_part(), {"w": 30}, twin, sheet)
    # the same device as one box (its bounding box), as a hand-made twin would have it
    boxy = DeviceTwin.model_validate({**twin.model_dump(), "id": "l_box",
                                      "body": [{"shape": "box", "size": [100, 20, 80], "at": [0, 0, 40]}]})
    rough = run_checks(_notch_part(), {"w": 30}, boxy, sheet)
    assert real.collision_mm3 is not None and real.collision_mm3 <= 1.0
    assert rough.collision_mm3 == pytest.approx(30 * 20 * 30, rel=0.01)
    stl = client.get(entry["stl_url"])
    assert stl.status_code == 200 and len(stl.content) > 84


def test_twin_turned_onto_another_face():
    # resting on its -Y face: width stays X, the old height becomes the thickness, the old thickness the height
    entry = _twin_from(_stl(trimesh.creation.box((40, 10, 90))), "flat phone", "phone.stl", down_face="-Y")
    assert entry["bbox_mm"] == pytest.approx([40, 90, 10], abs=0.01)


def test_twin_from_an_open_mesh_says_it_is_approximate():
    box = trimesh.creation.box((30, 10, 60))
    keep = [i for i, n in enumerate(box.face_normals) if not (n[0] > 0.5 or n[1] > 0.5 or n[2] > 0.5)]
    entry = _twin_from(_stl(trimesh.Trimesh(box.vertices, box.faces[keep])), "open scan", "scan.stl")
    assert entry["shape_note"] == HULL
    listed = {t["id"]: t for t in client.get("/twins").json()}
    assert listed[entry["id"]]["shape_note"] == "approximate (convex hull)"


def _imported(meta: dict, at: list[float]) -> DesignTemplate:
    return DesignTemplate.model_validate({
        "strategy": "uploaded part", "params": [],
        "device_pose": {"at": at, "rotate_deg": [0, 0, 0]},
        "ops": [{"op": "imported", "id": "part", "import_id": meta["id"]}],
        "output": "part",
    })


def _zenscreen_base(post: bool) -> bytes:
    # a 216 x 60 x 10 base; with a 20 x 30 x 70 post on its -X end
    base = cq.Workplane("XY").box(216, 60, 10, centered=(True, True, False))
    if post:
        base = base.union(cq.Workplane("XY").box(20, 30, 70, centered=(True, True, False)).translate((-98, 0, 10)))
    return _step(base.val())


def test_imported_part_compiles():
    meta = upload("base.step", _zenscreen_base(False)).json()
    twin = load_twin("zenscreen")
    built = compile_template(_imported(meta, [0, 0, 10]), {}, twin, 0.3)
    assert built.error is None and built.solid.Volume() == pytest.approx(216 * 60 * 10, rel=1e-6)


def test_review_cuts_the_blocked_port_out_of_an_import(pool, tmp_path):
    # the post stands in the USB-C keep-out: device -X face at x = 94 - 180 = -86, keep-out from -111 to -86
    meta = upload("post.step", _zenscreen_base(True)).json()
    twin = load_twin("zenscreen")
    sheet = imported_sheet(twin)
    template = _imported(meta, [94, 0, 10.3])
    first = run_checks(template, {}, twin, sheet)
    assert first.ports_blocked == ["usb_c"], first.reasons
    result = asyncio.run(review_design(template, twin, sheet, k=4, pool=pool, chat=offline_chat, use_render=False,
                                       artifact_dir=tmp_path, rounds=2))
    cut = [f for f in result.rounds[0].fixes if f.source == "cut"]
    assert cut and cut[0].verdict == "proven_fix", [(f.source, f.verdict, f.before_after) for f in result.rounds[0].fixes]
    assert result.stopped == "passes"
    fixed = DesignTemplate.model_validate(result.best_template)
    assert fixed.ops[0].op == "imported" and fixed.output.endswith("_cut")
    assert run_checks(fixed, {}, twin, sheet).passed


def test_review_seats_a_floating_import(pool, tmp_path):
    meta = upload("plate.step", _zenscreen_base(False)).json()
    twin = load_twin("zenscreen")
    sheet = imported_sheet(twin)
    template = _imported(meta, [0, 0, 25])
    result = asyncio.run(review_design(template, twin, sheet, k=4, pool=pool, chat=offline_chat, use_render=False,
                                       artifact_dir=tmp_path, rounds=2))
    seat = [f for f in result.rounds[0].fixes if f.source == "seat"]
    assert seat and seat[0].verdict == "proven_fix", [(f.source, f.verdict, f.before_after) for f in result.rounds[0].fixes]
    assert result.stopped == "passes"
    assert DesignTemplate.model_validate(result.best_template).device_pose.at[2] < 15


def test_import_review_only_lets_qwen_insert_or_move(pool, tmp_path):
    from search.imported import IMPORT_ACTIONS

    meta = upload("plate2.step", _zenscreen_base(False)).json()
    twin = load_twin("zenscreen")
    seen = []

    async def chat(messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
        change = schema["properties"]["recommendations"]["items"]["properties"]["change"]
        seen.append({b["properties"]["action"]["const"] for b in change["anyOf"]})
        assert "imported" not in json.dumps(schema)
        _offline()

    asyncio.run(review_design(_imported(meta, [0, 0, 25]), twin, imported_sheet(twin), k=4, pool=pool, chat=chat,
                              use_render=False, artifact_dir=tmp_path, rounds=1, seat_fix=False))
    assert seen and all(s <= set(IMPORT_ACTIONS) for s in seen)


def test_step_export_reimports_as_one_solid_of_the_same_volume(tmp_path):
    example = json.loads((ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json").read_text(encoding="utf-8"))
    template = DesignTemplate.model_validate(example)
    twin = load_twin("zenscreen")
    sheet = ConstraintSheet.model_validate(
        json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))["sheet"])
    params = {p.name: p.default for p in template.params}
    built = compile_template(template, params, twin, sheet.clearance_mm)
    path = export_step(template, params, twin, sheet, tmp_path / "part.step")
    again = cq.importers.importStep(str(path)).vals()
    solids = [s for v in again for s in v.Solids()]
    assert len(solids) == 1
    assert solids[0].Volume() == pytest.approx(built.solid.Volume(), rel=0.005)


def test_review_step_download(tmp_path, monkeypatch):
    example = json.loads((ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json").read_text(encoding="utf-8"))
    sheet = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))["sheet"]
    monkeypatch.setattr(review_api, "review_dir", lambda: tmp_path)
    (tmp_path / "review_0badc0de.json").write_text(json.dumps({
        "review_id": "review_0badc0de", "best_template": example, "twin_id": "zenscreen", "sheet": sheet,
    }), encoding="utf-8")
    r = client.get("/reviews/review_0badc0de/step")
    assert r.status_code == 200 and r.content.lstrip().startswith(b"ISO-10303-21")
    (tmp_path / "review_0badf00d.json").write_text(json.dumps({"review_id": "review_0badf00d", "best_template": None,
                                                                "twin_id": "zenscreen", "sheet": sheet}), encoding="utf-8")
    r = client.get("/reviews/review_0badf00d/step")
    assert r.status_code == 404 and "no fix improved" in r.json()["detail"]
