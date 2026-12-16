import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest

cq = pytest.importorskip("cadquery")

import trimesh  # noqa: E402
from PIL import Image  # noqa: E402

import checks.run_checks as rc  # noqa: E402
from checks.geometry import export_stl  # noqa: E402
from checks.pool import make_pool  # noqa: E402
from checks.print_ready import print_report  # noqa: E402
from checks.render import render_views  # noqa: E402
from checks.report import CheckReport  # noqa: E402
from checks.run_checks import run_checks, run_checks_timed  # noqa: E402
from grammar.compile import compile_template, place_twin  # noqa: E402
from grammar.schema import DesignTemplate  # noqa: E402
from search.fitness import HARD_CHECKS, first_failure, fitness  # noqa: E402
from search.sweep import sweep  # noqa: E402
from twins.models import NO_DEVICE, ConstraintSheet  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("print_bundle", ROOT / "scripts" / "print_bundle.py")
pb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pb)

DEVICE_FIELDS = ("collision_mm3", "min_clearance_mm", "supported", "retained", "tilt_deg", "ports_blocked")


def sheet(**kw) -> ConstraintSheet:
    base = {
        "part_type": "object",
        "device_id": "none",
        "orientation": {"tilt_deg": None, "face_up": "+Z"},
        "open_ports": [],
        "must_be_stable": True,
        "objective": "min_material",
        "notes": "",
    }
    return ConstraintSheet(**{**base, **kw})


SHEET = sheet()


def param(name: str, lo: float, hi: float, default: float) -> dict:
    return {"name": name, "min": lo, "max": hi, "default": default, "unit": "mm"}


def template(ops: list[dict], params: list[dict] | None = None, pose_at=(0, 0, 0)) -> DesignTemplate:
    return DesignTemplate.model_validate(
        {
            "strategy": "test, no device",
            "params": params or [param("w", 20, 60, 40)],
            # every template has a pose; with no device nothing reads it
            "device_pose": {"at": list(pose_at), "rotate_deg": [0, 0, 0]},
            "ops": ops,
            "output": ops[-1]["id"],
        }
    )


def box(id_: str, size, at) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": True}


BLOCK = template([box("block", ["$w", 30, 20], [0, 0, 10])])
BLOCK_VOLUME = 40 * 30 * 20
# a 20 mm post under a 100 mm plate: the plate's underside hangs in the air
SHELF = template([
    box("post", [20, 20, 61], [0, 0, 30.5]),
    box("shelf", [100, 100, 5], [0, 0, 62.5]),
    {"op": "union", "id": "shelf_up", "a": "post", "b": "shelf"},
])
LONG = template([box("long", [240, 20, 10], [0, 0, 5])])
# a 10 x 20 mm foot under a 40 mm tall slab that leans $lean mm toward +X: its center of mass is $lean / 2
# from the middle of the foot, so it stands only while $lean <= 6. At 30 mm it leans 37 degrees, which still prints
LEANING = template(
    [{
        "op": "polygon_extrude", "id": "tower", "plane": "XZ", "height": 20, "at": [-5, -10, 0],
        "points": [[0, 0], [10, 0], ["10 + $lean", 40], ["$lean", 40]],
    }],
    [param("lean", 0, 30, 30)],
)
NEEDS_DEVICE = template([box("tray", ["@dev.x + 4", 30, 20], [0, 0, 10])])
CUP = template(
    [
        {"op": "cylinder", "id": "body", "radius": "$r", "height": "$h", "axis": "Z", "at": [0, 0, "$h / 2"]},
        {"op": "shell", "id": "cup", "target": "body", "selector": ">Z", "thickness": "$wall"},
    ],
    [param("r", 25, 45, 35), param("h", 60, 120, 90), param("wall", 1.6, 4, 2.4)],
)


def test_block_passes_every_check_that_applies():
    r, times = run_checks_timed(BLOCK, {}, None, SHEET)
    assert r.passed, r.reasons
    assert r.valid_solid and r.bed_ok and r.stable is True
    assert r.overhang_frac == pytest.approx(0, abs=1e-9)
    for name in DEVICE_FIELDS:
        assert getattr(r, name) is None, name
    assert r.bbox_mm == pytest.approx([40, 30, 20]) and r.volume_mm3 == pytest.approx(BLOCK_VOLUME)
    assert r.grams_est == pytest.approx(BLOCK_VOLUME / 1000 * 1.24) and r.score == -r.grams_est
    # nothing about a device, not even the "device mass unknown" note
    assert r.reasons == [] and r.params == {"w": 40}
    # the device checks never ran
    assert list(times) == ["compile", "bed_fit", "mesh", "stable", "printable", "material"]


def test_a_cup_passes():
    r = run_checks(CUP, {}, None, SHEET)
    assert r.passed, r.reasons
    # the outside cylinder less the hollow, which stops one wall above the bottom
    volume = math.pi * (35**2 * 90 - (35 - 2.4) ** 2 * (90 - 2.4))
    assert r.bbox_mm == pytest.approx([70, 70, 90]) and r.volume_mm3 == pytest.approx(volume, rel=1e-6)
    assert r.stable is True and r.overhang_frac == pytest.approx(0, abs=1e-9) and r.reasons == []
    assert r.grams_est == pytest.approx(volume / 1000 * 1.24) and r.score == -r.grams_est
    assert all(getattr(r, name) is None for name in DEVICE_FIELDS)


def test_max_wall_scores_volume_and_clear_still_has_a_value():
    t = template([box("block", ["$w + 2*@clear", 30, 20], [0, 0, 10])])
    r = run_checks(t, {"w": 50}, None, sheet(objective="max_wall", clearance_mm=0.5))
    assert r.passed and r.bbox_mm == pytest.approx([51, 30, 20]) and r.score == pytest.approx(r.volume_mm3)


def test_device_requests_on_the_sheet_and_the_pose_are_ignored():
    # a tilt, a port list and a pose only mean something with a device
    t = template(BLOCK.model_dump()["ops"], pose_at=("@dev.z / 2", "$nope", 0))
    r = run_checks(t, {}, None, sheet(orientation={"tilt_deg": 70, "face_up": "-Y"}, open_ports=["usb_c"]))
    assert r.passed and r.reasons == []
    assert all(getattr(r, name) is None for name in DEVICE_FIELDS)


def test_flat_overhang_fails_printable():
    r = run_checks(SHELF, {}, None, SHEET)
    under = 100 * 100 - 20 * 20
    total = 100 * 100 + under + 4 * 100 * 5 + 4 * 20 * 60 + 20 * 20
    assert not r.passed and r.bed_ok and r.stable is True
    assert r.overhang_frac == pytest.approx(under / total, rel=1e-3)
    assert r.reasons == [f"overhang {under / total:.1%} of the surface faces down more than 45 degrees (limit 10%)"]
    assert r.grams_est is None and r.score is None
    assert all(getattr(r, name) is None for name in DEVICE_FIELDS)


def test_too_big_for_the_bed_fails_bed_fit():
    r = run_checks(LONG, {}, None, SHEET)
    assert not r.passed and r.valid_solid and r.bed_ok is False
    assert r.reasons == ["bbox 240.0 x 20.0 x 10.0 mm does not fit the 220 x 220 x 250 mm bed (X over by 20.0 mm)"]
    assert r.stable is None and r.overhang_frac is None


def test_leaning_part_fails_stable_only_when_it_must_stand():
    r = run_checks(LEANING, {}, None, SHEET)
    assert not r.passed and r.bed_ok and r.stable is False and r.overhang_frac is None
    # the center of mass sits 15 mm from the middle of a foot that reaches 5 mm
    assert len(r.reasons) == 1 and r.reasons[0].startswith("unstable: center of mass at (15.0, ")
    assert r.reasons[0].endswith("is 10.0 mm outside the floor contact (need 2 mm inside)")
    assert all(getattr(r, name) is None for name in DEVICE_FIELDS)

    free = run_checks(LEANING, {}, None, sheet(must_be_stable=False))
    assert free.passed, free.reasons
    assert free.stable is None and free.overhang_frac == pytest.approx(0, abs=1e-9) and free.reasons == []

    upright = run_checks(LEANING, {"lean": 4}, None, SHEET)
    assert upright.passed and upright.stable is True


def test_dev_expression_fails_valid_solid_with_a_clear_reason():
    result = compile_template(NEEDS_DEVICE, {}, None, 0.3)
    assert result.solid is None and result.op_index == 0
    assert result.error == "op 0 box: no device in this request, so @dev.x has no value (in '@dev.x + 4')"

    r = run_checks(NEEDS_DEVICE, {}, None, SHEET)
    assert not r.passed and not r.valid_solid
    assert r.reasons == [result.error]
    assert r.bbox_mm is None and r.bed_ok is None and r.volume_mm3 is None


def test_compile_template_builds_a_part_without_a_twin():
    result = compile_template(BLOCK, {"w": 25}, None, 0.3)
    assert result.error is None and result.solid.Volume() == pytest.approx(25 * 30 * 20)
    with pytest.raises(ValueError, match="place_twin needs a device twin"):
        place_twin(None, BLOCK, {}, 0.3)


def test_a_device_sheet_without_its_twin_is_an_error_not_a_part_with_no_device():
    # a twin that failed to load must never turn into "no device checks needed"
    device_sheet = sheet(part_type="stand", device_id="gx10")
    r = run_checks(BLOCK, {}, None, device_sheet)
    assert not r.passed and not r.valid_solid
    assert r.reasons == ["compile check failed: AttributeError: the sheet is for device 'gx10' but no twin was given"]
    assert first_failure(r).check == "error"
    with pytest.raises(AttributeError):
        export_stl(BLOCK, {}, None, device_sheet, "never_written.stl")
    assert NO_DEVICE == SHEET.device_id


def test_a_crashing_check_is_reported_not_raised(monkeypatch):
    def boom(*args, **kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(rc, "tessellate", boom)
    r = run_checks(BLOCK, {}, None, SHEET)
    assert not r.passed and r.bed_ok and r.reasons == ["mesh check failed: RuntimeError: boom"]
    # the device checks don't apply, so they count as passed: it got as far as stable
    ff = first_failure(r)
    assert (ff.check, ff.index, ff.violation) == ("error", HARD_CHECKS.index("stable"), math.inf)


def test_first_failure_and_fitness_never_blame_a_device_check():
    passed = run_checks(BLOCK, {}, None, SHEET)
    heavier = run_checks(BLOCK, {"w": 60}, None, SHEET)
    overhang = run_checks(SHELF, {}, None, SHEET)
    tips = run_checks(LEANING, {}, None, SHEET)
    tips_less = run_checks(LEANING, {"lean": 12}, None, SHEET)
    too_big = run_checks(LONG, {}, None, SHEET)
    broken = run_checks(NEEDS_DEVICE, {}, None, SHEET)

    ff = first_failure(passed)
    assert (ff.check, ff.index, ff.violation) == ("passed", len(HARD_CHECKS), 0.0)
    assert fitness(passed) == (len(HARD_CHECKS), 0.0, pytest.approx(-BLOCK_VOLUME / 1000 * 1.24))

    ff = first_failure(overhang)
    assert (ff.check, ff.index) == ("printable", HARD_CHECKS.index("printable"))
    assert ff.violation == pytest.approx(9600 / 26800 - 0.10, rel=1e-3)

    ff = first_failure(tips)
    # 2 mm margin + the 10 mm the center of mass is past the foot's edge
    assert (ff.check, ff.index) == ("stable", HARD_CHECKS.index("stable")) and ff.violation == pytest.approx(12, abs=0.06)
    assert first_failure(tips_less).violation == pytest.approx(3, abs=0.06)

    ff = first_failure(too_big)
    assert (ff.check, ff.index, ff.violation) == ("bed_fit", 1, pytest.approx(20))

    ff = first_failure(broken)
    assert (ff.check, ff.index, ff.violation) == ("valid_solid", 0, math.inf)
    assert ff.reason.startswith("op 0 box: no device in this request")

    # further through the checks ranks higher; a device check is never where a report stops
    shuffled = [too_big, tips, broken, heavier, tips_less, passed, overhang]
    assert sorted(shuffled, key=fitness, reverse=True) == [passed, heavier, overhang, tips_less, tips, too_big, broken]
    device_checks = set(HARD_CHECKS[3:9])
    assert device_checks == {"collision", "clearance", "supported", "orientation", "retained", "ports_open"}
    assert not {first_failure(r).check for r in shuffled} & device_checks

    # a crash right after bed_fit in a report that has a device is still counted where it always was
    crashed = CheckReport(params={}, valid_solid=True, bed_ok=True, passed=False,
                          reasons=["place_twin check failed: ExprError: unknown param $nope in '$nope'"])
    assert (first_failure(crashed).check, first_failure(crashed).index) == ("error", HARD_CHECKS.index("collision"))


def test_render_views_draws_the_part_alone(tmp_path):
    path = render_views(SHELF, {}, None, SHEET, tmp_path / "views" / "shelf.png", size=512)
    img = np.asarray(Image.open(path).convert("RGB")).astype(int)
    assert img.shape == (512, 512, 3)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    # the blue part shows up, and nothing is drawn in keep-out red
    assert ((b > 120) & (b - r > 60)).sum() > 500
    assert ((r > 180) & (g < 90) & (b < 90)).sum() == 0
    # the four views each draw something
    for quarter in (img[:256, :256], img[:256, 256:], img[256:, :256], img[256:, 256:]):
        assert (quarter.sum(axis=2) < 700).sum() > 100

    with pytest.raises(ValueError, match="no device in this request, so @dev.x has no value"):
        render_views(NEEDS_DEVICE, {}, None, SHEET, tmp_path / "bad.png")
    assert not (tmp_path / "bad.png").exists()


def test_export_stl_and_its_print_report(tmp_path):
    path = export_stl(BLOCK, {}, None, SHEET, tmp_path / "out" / "block.stl")
    mesh = trimesh.load(path)
    assert mesh.is_watertight and mesh.volume == pytest.approx(BLOCK_VOLUME, rel=1e-3)

    checked = run_checks(BLOCK, {}, None, SHEET)
    rep = print_report(path, SHEET, report=checked, twin=None, design_id="d1", sheet_from="run x")
    assert rep.print_ready and rep.reasons == [] and rep.part_type == "object" and rep.limits_from == "sheet"
    assert rep.grams == pytest.approx(BLOCK_VOLUME / 1000 * 1.24, abs=0.05) and rep.grams_agree
    assert rep.bed_contact_mm2 == pytest.approx(40 * 30) and rep.overhang_frac == 0
    assert rep.overhang_frac_check == pytest.approx(0, abs=1e-9)
    # no device: there is no twin to name or to doubt
    assert rep.no_device is True
    assert rep.twin_id is None and rep.twin_name is None
    assert rep.placeholder_twin is None and rep.twin_accuracy is None and rep.twin_newer_than_design is None

    md = pb.print_md(rep.model_dump(mode="json"))
    assert md.startswith("# Print: d1") and "A part designed by Caliper." in md
    assert "CHECK BEFORE PRINTING" not in md and "DO NOT PRINT" not in md and "unknown" not in md
    assert md.rstrip().splitlines()[-1] == "Twin used: none. This part isn't made to fit a device."

    # a sheet that names a device, with no twin known, is not a no-device part
    unknown = print_report(path, sheet(part_type="stand", device_id="gx10"))
    assert unknown.no_device is False and unknown.twin_name is None
    assert print_report(path).no_device is False


def test_print_bundle_for_no_device(tmp_path, monkeypatch):
    # the store reads its own empty database, never the real one
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    stl = export_stl(BLOCK, {}, None, SHEET, tmp_path / "cup.stl")
    folder = pb.build(str(stl), "none", None, tmp_path / "out", slice_it=False)
    report = json.loads((folder / "print_report.json").read_text(encoding="utf-8"))
    assert report["print_ready"] and report["no_device"] is True
    assert report["twin_id"] is None and report["twin_name"] is None and report["twin_accuracy"] is None
    assert report["placeholder_twin"] is None and report["twin_newer_than_design"] is None
    md = (folder / "PRINT.md").read_text(encoding="utf-8")
    assert md.startswith("# Print: cup") and "CHECK BEFORE PRINTING" not in md and "DO NOT PRINT" not in md
    assert md.rstrip().splitlines()[-1] == "Twin used: none. This part isn't made to fit a device."
    assert trimesh.load(str(folder / "part.stl")).volume == pytest.approx(BLOCK_VOLUME, rel=1e-3)


def test_sweep_finds_the_leans_that_stand():
    pool = make_pool(2)
    seen = []
    try:
        r = sweep(LEANING, None, SHEET, pool, k=31, timeout_s=30, on_progress=lambda n, p: seen.append((n, p)))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    assert r.n_evaluated == 32 and seen == [(32, r.n_passed)]
    # the default leans too far; a fifth of the range stands, and the hypercube puts 6 samples well inside it
    assert r.samples[0].params == {"lean": 30.0} and r.samples[0].report.stable is False
    assert r.n_passed >= 6 and r.failure_summary is None
    assert r.best_report.passed and r.best_fitness[0] == len(HARD_CHECKS) and r.best_params["lean"] < 6.1
    assert r.first_fail_counts == {"stable": 32 - r.n_passed}
    for s in r.samples:
        assert all(getattr(s.report, name) is None for name in DEVICE_FIELDS)
        if s.params["lean"] < 5.9:
            assert s.report.passed, (s.params, s.report.reasons)
        elif s.params["lean"] > 6.1:
            assert not s.report.passed and first_failure(s.report).check == "stable"


def _block(x: float, y: float, z: float) -> DesignTemplate:
    return template([{"op": "box", "id": "b", "size": [x, y, z], "at": [0, 0, z / 2], "centered": True}])


def test_asked_sizes_are_checked_on_the_part():
    from checks.geometry import size_reason

    # each asked size has to be one of the three outer sizes, in any order, within 1 mm or 2%
    assert size_reason([80.0, 60.0, 40.0], [40, 80, 60]) is None
    assert size_reason([80.4, 60.0, 40.0], [80]) is None
    assert size_reason([148.2, 90.0, 90.0], [150]) is None
    # 900 asked, 59.8 at best: 840.2 mm short, less the 2% (18 mm) a size that big may be off
    assert "off by 822.2 mm" in size_reason([45.2, 45.2, 59.8], [900])
    # 43.8 for an asked 40 is 2.8 mm past the 1 mm it may be off
    assert "off by 2.8 mm" in size_reason([80.0, 60.0, 43.8], [80, 60, 40])
    # one outer size can't stand for two asked ones
    assert size_reason([80.0, 30.0, 30.0], [80, 80]) is not None

    asked = sheet(part_size_mm=[80, 60, 40])
    good = run_checks(_block(80, 60, 40), {}, None, asked)
    assert good.passed and good.size_ok is True and good.model_dump()["size_ok"] is True
    small = run_checks(_block(45, 45, 60), {}, None, asked)
    assert not small.passed and small.size_ok is False and small.bed_ok is True
    assert small.reasons[0].startswith("size: the part is 45.0 x 45.0 x 60.0 mm but the request asks for 80 x 60 x 40 mm")
    ff = first_failure(small)
    # it built and fits the bed, so it ranks above a part that doesn't, and its miss is the mm it is off
    assert (ff.check, ff.index) == ("size", HARD_CHECKS.index("sizes")) and ff.violation > 0
    assert fitness(small) > fitness(run_checks(_block(300, 60, 40), {}, None, asked))
    assert fitness(good) > fitness(small)


def test_no_asked_size_means_no_size_check_and_the_same_report_as_before():
    r = run_checks(_block(45, 45, 60), {}, None, SHEET)
    assert r.passed and r.size_ok is None
    assert "size_ok" not in r.model_dump() and "size_ok" not in r.model_dump_json()
    # a part that fits a device is never held to an asked size, whatever the sheet says
    assert CheckReport.model_validate(r.model_dump()).size_ok is None
