"""RecommendationSet / PatchOp and apply_patch: every recommendation is a patch the code can apply (frozen, see CALIPER_08)."""

import json
import re
from typing import Annotated, Literal

from pydantic import Field, PrivateAttr, StringConstraints, TypeAdapter, ValidationError

from grammar.fixup import _fix_refs
from grammar.schema import DesignTemplate, DevicePose, Id, Op, Param, _flatten, _Strict, designers_only

ParamName = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,16}$")]
MAX_OPS = 25
MAX_PARAMS = 8
_REFS = ("target", "a", "b")
_PARAM_REF = re.compile(r"\$([a-z_]+)")


class SetParam(_Strict):
    # sets the param's default, the value the sweep starts from
    action: Literal["set_param"]
    name: ParamName
    value: float


class SetRange(_Strict):
    action: Literal["set_range"]
    name: ParamName
    min: float
    max: float


class AddParam(_Strict):
    action: Literal["add_param"]
    param: Param


class ReplaceOp(_Strict):
    # the op at `id` is swapped for `op`, in the same place in the list
    action: Literal["replace_op"]
    id: Id
    op: Op


class InsertOps(_Strict):
    # inserted right after `after_id`; inserting after the output op makes the last new op the output
    action: Literal["insert_ops"]
    after_id: Id
    ops: Annotated[list[Op], Field(min_length=1, max_length=6)]


class RemoveOp(_Strict):
    action: Literal["remove_op"]
    id: Id


class SetPose(_Strict):
    action: Literal["set_pose"]
    device_pose: DevicePose


PatchOp = Annotated[
    SetParam | SetRange | AddParam | ReplaceOp | InsertOps | RemoveOp | SetPose,
    Field(discriminator="action"),
]
_PATCH = TypeAdapter(PatchOp)

# the checks are run_checks' own names (CALIPER_02 §8 plus orientation and retained); the views are render_views' four
Evidence = Literal[
    "check:valid_solid",
    "check:bed_fit",
    "check:collision",
    "check:clearance",
    "check:supported",
    "check:orientation",
    "check:retained",
    "check:ports_open",
    "check:stable",
    "check:printable",
    "check:material",
    "render:front",
    "render:side",
    "render:top",
    "render:iso",
    "spec",
]


class Recommendation(_Strict):
    kind: Literal["fix", "improve", "add_feature"]
    # should quote numbers ("collision 38 mm3 on +X"); the prompt asks for that, the schema can't check it
    issue: Annotated[str, StringConstraints(max_length=200)]
    evidence: Evidence
    change: PatchOp
    expected: Annotated[str, StringConstraints(max_length=160)]
    # only used to order recommendations
    confidence: Annotated[float, Field(ge=0, le=1)]


class RecommendationSet(_Strict):
    summary: Annotated[str, StringConstraints(max_length=200)]
    # best first
    recommendations: Annotated[list[Recommendation], Field(min_length=1, max_length=6)]


class PatchError(ValueError):
    pass


class PatchedTemplate(DesignTemplate):
    """A DesignTemplate plus what apply_patch changed on its own (e.g. a clamped value)."""

    _notes: list[str] = PrivateAttr(default_factory=list)

    @property
    def notes(self) -> list[str]:
        return list(self._notes)


def _param(data: dict, name: str, action: str) -> dict:
    for p in data["params"]:
        if p["name"] == name:
            return p
    names = ", ".join(p["name"] for p in data["params"])
    raise PatchError(f"{action}: unknown param '{name}' (params: {names})")


def _op_index(data: dict, op_id: str, action: str) -> int:
    for i, op in enumerate(data["ops"]):
        if op["id"] == op_id:
            return i
    raise PatchError(f"{action}: unknown op id '{op_id}' (ops: {', '.join(op['id'] for op in data['ops'])})")


def _strings(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return []


def _check(data: dict, action: str) -> None:
    # catch what compile_template would only find later, with a reason the critic can act on
    ids = [op["id"] for op in data["ops"]]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise PatchError(f"{action}: duplicate op ids {dupes}")
    if len(data["ops"]) > MAX_OPS:
        raise PatchError(f"{action}: the template would have {len(data['ops'])} ops, the most allowed is {MAX_OPS}")
    if len(data["params"]) > MAX_PARAMS:
        raise PatchError(f"{action}: the template would have {len(data['params'])} params, the most allowed is {MAX_PARAMS}")
    seen: set[str] = set()
    for i, op in enumerate(data["ops"]):
        for key in _REFS:
            ref = op.get(key)
            if ref is None:
                continue
            if ref not in ids:
                raise PatchError(f"{action}: op {i} '{op['id']}' {key} refers to '{ref}', which no op has")
            if ref not in seen:
                raise PatchError(f"{action}: op {i} '{op['id']}' {key} refers to '{ref}', which only comes later")
        seen.add(op["id"])
    if data["output"] not in ids:
        raise PatchError(f"{action}: output '{data['output']}' is not an op any more")
    names = {p["name"] for p in data["params"]}
    unknown = sorted({m for s in _strings([data["ops"], data["device_pose"]]) for m in _PARAM_REF.findall(s)} - names)
    if unknown:
        raise PatchError(f"{action}: expressions use unknown params {['$' + n for n in unknown]}")


def apply_patch(template: DesignTemplate, patch: PatchOp | dict) -> PatchedTemplate:
    """Return a new template with the patch applied; the input is never changed. Raises PatchError."""
    if isinstance(patch, dict):
        try:
            patch = _PATCH.validate_python(patch)
        except ValidationError as e:
            raise PatchError(f"not a valid patch: {e.errors()[0]['msg']}") from None
    action = patch.action
    # a plain-data deep copy, so nothing below can reach the caller's template
    data = template.model_dump(mode="json")
    notes: list[str] = []
    # ids of the ops this patch brings in
    fresh: set[str] = set()

    if isinstance(patch, SetParam):
        p = _param(data, patch.name, action)
        value = min(max(patch.value, p["min"]), p["max"])
        if value != patch.value:
            notes.append(
                f"set_param: {patch.name}={patch.value:g} is outside [{p['min']:g}, {p['max']:g}], clamped to {value:g}"
            )
        p["default"] = value
    elif isinstance(patch, SetRange):
        if patch.min > patch.max:
            raise PatchError(f"set_range: min {patch.min:g} is above max {patch.max:g} for '{patch.name}'")
        p = _param(data, patch.name, action)
        p["min"], p["max"] = patch.min, patch.max
        default = min(max(p["default"], patch.min), patch.max)
        if default != p["default"]:
            notes.append(f"set_range: {patch.name} default {p['default']:g} moved into the new range, now {default:g}")
            p["default"] = default
    elif isinstance(patch, AddParam):
        if any(p["name"] == patch.param.name for p in data["params"]):
            raise PatchError(f"add_param: param '{patch.param.name}' already exists")
        data["params"].append(patch.param.model_dump(mode="json"))
    elif isinstance(patch, ReplaceOp):
        i = _op_index(data, patch.id, action)
        new = patch.op.model_dump(mode="json")
        if new["id"] != patch.id and data["output"] == patch.id:
            raise PatchError(f"replace_op: '{patch.id}' is the output, so the new op must keep that id")
        data["ops"][i] = new
        fresh = {new["id"]}
    elif isinstance(patch, InsertOps):
        i = _op_index(data, patch.after_id, action)
        new = [op.model_dump(mode="json") for op in patch.ops]
        clash = sorted({op["id"] for op in new} & {op["id"] for op in data["ops"]})
        new_ids = [op["id"] for op in new]
        clash += sorted({x for x in new_ids if new_ids.count(x) > 1})
        if clash:
            raise PatchError(f"insert_ops: duplicate op ids {sorted(set(clash))}")
        data["ops"][i + 1 : i + 1] = new
        fresh = set(new_ids)
        # adding ops after the output only matters if they become the output
        if patch.after_id == data["output"]:
            data["output"] = new[-1]["id"]
            notes.append(f"insert_ops: output moved from '{patch.after_id}' to '{new[-1]['id']}'")
    elif isinstance(patch, RemoveOp):
        i = _op_index(data, patch.id, action)
        if data["output"] == patch.id:
            raise PatchError(f"remove_op: '{patch.id}' is the output")
        users = [op["id"] for op in data["ops"] if patch.id in (op.get(k) for k in _REFS)]
        if users:
            raise PatchError(f"remove_op: '{patch.id}' is still used by {users}")
        del data["ops"][i]
    elif isinstance(patch, SetPose):
        data["device_pose"] = patch.device_pose.model_dump(mode="json")

    if fresh or isinstance(patch, SetPose):
        # the same $/@ typo fixes the designer's templates get, on what this patch brings in: its ops or its pose
        fixed: list[str] = []
        _fix_refs(data, fixed, only_ops=fresh, pose_too=isinstance(patch, SetPose))
        notes += [f"{action}: {note}" for note in fixed]
    _check(data, action)
    try:
        result = PatchedTemplate.model_validate(data)
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(x) for x in first["loc"])
        raise PatchError(f"{action}: the patched template is invalid: {where}: {first['msg']}") from None
    result._notes = notes
    return result


def recommendation_set_json_schema() -> dict:
    """Flat JSON Schema for the recommender's structured output (same style as the DesignTemplate one)."""
    raw = RecommendationSet.model_json_schema()
    # a patch never brings in an imported part
    return designers_only(_flatten(raw, raw.get("$defs", {})))


if __name__ == "__main__":
    text = json.dumps(recommendation_set_json_schema())
    print(f"RecommendationSet schema: {len(text.encode('utf-8'))} bytes")
