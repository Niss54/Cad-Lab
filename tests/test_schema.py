import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from grammar.schema import DesignTemplate, design_template_json_schema, write_schema

EXAMPLE = Path(__file__).resolve().parents[1] / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"


@pytest.fixture
def example() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def _box(i: int) -> dict:
    return {"op": "box", "id": f"b{i}", "size": [10, 10, 10], "at": [0, 0, 0], "centered": True}


def _arrays(node):
    # every array schema anywhere in the exported schema
    if isinstance(node, dict):
        if node.get("type") == "array":
            yield node
        for value in node.values():
            yield from _arrays(value)
    elif isinstance(node, list):
        for item in node:
            yield from _arrays(item)


def test_zenscreen_cradle_validates(example):
    t = DesignTemplate.model_validate(example)
    kinds = {op.op for op in t.ops}
    assert {"box", "cut", "fillet"} <= kinds
    text = EXAMPLE.read_text(encoding="utf-8")
    assert "$" in text and "@dev.x" in text and "@clear" in text
    assert t.output == "stand"


def test_rejects_unknown_op(example):
    bad = copy.deepcopy(example)
    bad["ops"][0]["op"] = "sphere"
    with pytest.raises(ValidationError):
        DesignTemplate.model_validate(bad)


def test_rejects_26_ops(example):
    ok = copy.deepcopy(example)
    ok["ops"] = [_box(i) for i in range(25)]
    ok["output"] = "b24"
    DesignTemplate.model_validate(ok)

    bad = copy.deepcopy(ok)
    bad["ops"] = [_box(i) for i in range(26)]
    with pytest.raises(ValidationError, match="at most 25"):
        DesignTemplate.model_validate(bad)


@pytest.mark.parametrize("default", [-1, 10_000])
def test_rejects_default_outside_range(example, default):
    bad = copy.deepcopy(example)
    bad["params"][0]["default"] = default
    with pytest.raises(ValidationError, match="outside"):
        DesignTemplate.model_validate(bad)


def test_rejects_output_missing_id(example):
    bad = copy.deepcopy(example)
    bad["output"] = "nope"
    with pytest.raises(ValidationError, match="not the id of any op"):
        DesignTemplate.model_validate(bad)


def test_rejects_duplicate_op_ids(example):
    bad = copy.deepcopy(example)
    bad["ops"][1]["id"] = bad["ops"][0]["id"]
    with pytest.raises(ValidationError, match="duplicate op ids"):
        DesignTemplate.model_validate(bad)


def test_exported_schema_is_flat_json():
    schema = design_template_json_schema()
    text = json.dumps(schema)
    for banned in ("$ref", "$defs", "oneOf", "discriminator"):
        assert banned not in text
    assert json.loads(text) == schema


def test_exported_schema_arrays_are_bounded():
    schema = design_template_json_schema()
    for arr in _arrays(schema):
        assert "minItems" in arr and "maxItems" in arr, arr
    pose = schema["properties"]["device_pose"]["properties"]
    for vec in (pose["at"], pose["rotate_deg"]):
        assert vec["minItems"] == vec["maxItems"] == 3
    assert len(schema["properties"]["ops"]["items"]["anyOf"]) == 16


def test_write_schema(tmp_path):
    path = tmp_path / "design_template.schema.json"
    size = write_schema(path)
    assert size == path.stat().st_size
    assert size < 20_000
    json.loads(path.read_text(encoding="utf-8"))
