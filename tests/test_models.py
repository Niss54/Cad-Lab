import json
import multiprocessing
import pickle
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest
from pydantic import ValidationError

from checks.report import CheckReport
from checks.run_checks import run_checks
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, DeviceTwin, constraint_sheet_json_schema, load_twin

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"

# CALIPER_02 §7.3, in order, plus retained and tilt_deg (approved additive changes)
REPORT_FIELDS = [
    "design_id", "sample_id", "params",
    "valid_solid", "bbox_mm", "bed_ok",
    # size_ok and sizes_match: additive changes (a part has the sizes the request names)
    "size_ok", "sizes_match",
    "collision_mm3", "min_clearance_mm",
    "ports_blocked", "supported", "retained", "tilt_deg", "stable",
    "overhang_frac", "volume_mm3", "grams_est",
    "passed", "reasons", "score",
]


def _sheet() -> ConstraintSheet:
    return ConstraintSheet(
        part_type="stand",
        device_id="zenscreen",
        orientation={"tilt_deg": 15, "face_up": "+Y"},
        open_ports=["usb_c"],
        must_be_stable=True,
        objective="min_material",
        notes="",
    )


def _arrays(node):
    if isinstance(node, dict):
        if node.get("type") == "array":
            yield node
        for value in node.values():
            yield from _arrays(value)
    elif isinstance(node, list):
        for item in node:
            yield from _arrays(item)


def test_twins_load():
    gx10 = load_twin("gx10")
    assert gx10.bbox_mm() == (150, 150, 51)
    assert gx10.support_face == "-Z" and gx10.ports == [] and gx10.mass_g is None
    zen = load_twin("zenscreen")
    assert zen.id == "zenscreen" and zen.name.strip() and zen.support_face == "-Z"
    # the stand task keeps usb_c open, so the twin must have that port, on one of the screen's side edges
    usb_c = [p for p in zen.ports if p.id == "usb_c"]
    assert len(usb_c) == 1 and usb_c[0].face in ("-X", "+X")
    task = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))
    assert set(task["sheet"]["open_ports"]) <= {p.id for p in zen.ports}
    # a screen is far wider and taller than it is thick; this also catches --size given in the wrong order
    x, y, z = zen.bbox_mm()
    assert y < x / 5 and y < z / 5


def test_load_twin_rejects_bad_ids():
    for bad in ("../gx10", "GX10", "gx10.json"):
        with pytest.raises(ValueError):
            load_twin(bad)


def test_twin_must_follow_frame():
    floating = {"id": "x", "name": "x", "mass_g": None, "body": [{"shape": "box", "size": [10, 10, 10], "at": [0, 0, 0]}]}
    with pytest.raises(ValidationError, match="sit on z=0"):
        DeviceTwin.model_validate(floating)
    floating["body"][0]["at"] = [0, 0, 5]
    assert DeviceTwin.model_validate(floating).bbox_mm() == (10, 10, 10)


def test_primitive_fields_match_shape():
    bad = {"id": "x", "name": "x", "mass_g": None, "body": [{"shape": "cylinder", "size": [1, 1, 1], "at": [0, 0, 0.5]}]}
    with pytest.raises(ValidationError, match="cylinder needs"):
        DeviceTwin.model_validate(bad)
    ok = {"id": "x", "name": "x", "mass_g": 5, "body": [{"shape": "cylinder", "radius": 4, "height": 2, "at": [0, 0, 1]}]}
    assert DeviceTwin.model_validate(ok).bbox_mm() == (8, 8, 2)


def test_constraint_sheet_defaults_round_trip():
    sheet = _sheet()
    assert sheet.clearance_mm == 0.3 and sheet.min_wall_mm == 1.6
    assert sheet.bed_mm == [220, 220, 250] and sheet.max_overhang_frac == 0.10
    assert ConstraintSheet.model_validate_json(sheet.model_dump_json()) == sheet


def test_constraint_sheet_schema_is_flat():
    schema = constraint_sheet_json_schema()
    text = json.dumps(schema)
    for banned in ("$ref", "$defs", "oneOf", "discriminator"):
        assert banned not in text
    assert json.loads(text) == schema
    for arr in _arrays(schema):
        assert "maxItems" in arr, arr
    bed = schema["properties"]["bed_mm"]
    assert bed["minItems"] == bed["maxItems"] == 3


def test_check_report_fields_match_spec():
    assert list(CheckReport.model_fields) == REPORT_FIELDS


def test_run_checks_pickle_and_worker():
    template = DesignTemplate.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))
    params = {p.name: p.default for p in template.params}
    twin, sheet = load_twin("zenscreen"), _sheet()

    # only our own function, pickled in-process; nothing untrusted is loaded
    assert pickle.dumps(run_checks)  # nosemgrep: python.lang.security.deserialization.pickle.avoid-pickle
    report = run_checks(template, params, twin, sheet)
    assert report.valid_solid is True and report.params == params

    # the real use: run it in a worker process (spawn: CadQuery's threads make fork unsafe)
    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool:
        remote = pool.submit(run_checks, template, params, twin, sheet).result(timeout=60)
    assert remote == report
