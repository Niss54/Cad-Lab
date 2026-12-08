"""DesignTemplate: the JSON CAD grammar designers write (frozen, see CALIPER_02 §6)."""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "design_template.schema.json"

# a number, or an expression like "@dev.x + 2*$wall"; evaluated later by grammar/exprs.py
Expr = Annotated[str, StringConstraints(max_length=120)]
Val = float | Expr
Vec2 = Annotated[list[Val], Field(min_length=2, max_length=2)]
Vec3 = Annotated[list[Val], Field(min_length=3, max_length=3)]

Id = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,23}$")]
# a reference to an earlier op's id; order is checked by the compiler, not here
Ref = Id

Axis = Literal["X", "Y", "Z"]
Plane = Literal["XY", "XZ", "YZ"]
Selector = Literal[">Z", "<Z", ">X", "<X", ">Y", "<Y", "|X", "|Y", "|Z"]

# revolve, loft and hole_pattern bound every plain number; the compiler holds an expression's value to the same limits
MAX_MM = 1000.0
MAX_HOLES = 36
Len = Annotated[float, Field(gt=0, le=MAX_MM)] | Expr
Coord = Annotated[float, Field(ge=-MAX_MM, le=MAX_MM)] | Expr
Point2 = Annotated[list[Coord], Field(min_length=2, max_length=2)]
Point3 = Annotated[list[Coord], Field(min_length=3, max_length=3)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Param(_Strict):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,16}$")]
    min: float
    max: float
    default: float
    unit: Literal["mm", "deg"]

    @model_validator(mode="after")
    def _default_in_range(self) -> "Param":
        if not self.min <= self.default <= self.max:
            raise ValueError(
                f"param {self.name}: default {self.default} is outside [{self.min}, {self.max}]"
            )
        return self


class DevicePose(_Strict):
    at: Vec3
    rotate_deg: Vec3


class BoxOp(_Strict):
    op: Literal["box"]
    id: Id
    size: Vec3
    at: Vec3
    centered: bool


class CylinderOp(_Strict):
    op: Literal["cylinder"]
    id: Id
    radius: Val
    height: Val
    axis: Axis
    at: Vec3


class PolygonExtrudeOp(_Strict):
    op: Literal["polygon_extrude"]
    id: Id
    plane: Plane
    points: Annotated[list[Vec2], Field(min_length=3, max_length=16)]
    height: Val
    at: Vec3


class HoleOp(_Strict):
    op: Literal["hole"]
    id: Id
    target: Ref
    at: Vec3
    radius: Val
    depth: Val
    axis: Axis


class UnionOp(_Strict):
    op: Literal["union"]
    id: Id
    a: Ref
    b: Ref


class CutOp(_Strict):
    op: Literal["cut"]
    id: Id
    a: Ref
    b: Ref


class IntersectOp(_Strict):
    op: Literal["intersect"]
    id: Id
    a: Ref
    b: Ref


class FilletOp(_Strict):
    op: Literal["fillet"]
    id: Id
    target: Ref
    selector: Selector
    radius: Val


class ChamferOp(_Strict):
    op: Literal["chamfer"]
    id: Id
    target: Ref
    selector: Selector
    radius: Val


def _selector_is_always_written(schema: dict) -> None:
    # in the model's grammar selector keeps its place and must be written (a face or null), so it can't be forgotten
    schema["properties"]["selector"].pop("default", None)
    schema["required"].insert(schema["required"].index("thickness"), "selector")


class ShellOp(_Strict):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_selector_is_always_written)

    op: Literal["shell"]
    id: Id
    target: Ref
    # null or left out: no face is removed, the part is hollowed and stays closed
    selector: Selector | None = None
    thickness: Val


class TranslateOp(_Strict):
    op: Literal["translate"]
    id: Id
    target: Ref
    vector: Vec3


class RotateOp(_Strict):
    op: Literal["rotate"]
    id: Id
    target: Ref
    axis: Axis
    deg: Val


class MirrorOp(_Strict):
    op: Literal["mirror"]
    id: Id
    target: Ref
    plane: Plane


class RevolveOp(_Strict):
    op: Literal["revolve"]
    id: Id
    axis: Axis
    # each point is [r, h]: r is the distance from the axis (never negative), h the position along it
    points: Annotated[list[Point2], Field(min_length=3, max_length=24)]
    at: Point3
    # degrees turned around the axis; 360 is the full ring
    angle: Annotated[float, Field(gt=0, le=360)] | Expr = 360

    @model_validator(mode="after")
    def _no_point_behind_the_axis(self) -> "RevolveOp":
        for i, (r, _) in enumerate(self.points):
            if not isinstance(r, str) and r < 0:
                raise ValueError(f"revolve {self.id}: point {i} is {r:g} from the axis; a distance must be >= 0")
        return self


class CircleProfile(_Strict):
    shape: Literal["circle"]
    radius: Len


class RectProfile(_Strict):
    shape: Literal["rect"]
    size: Annotated[list[Len], Field(min_length=2, max_length=2)]


class PolygonProfile(_Strict):
    shape: Literal["polygon"]
    points: Annotated[list[Point2], Field(min_length=3, max_length=16)]


# circle and rect are centered on the plane's origin; polygon points are [u, v] like polygon_extrude's
Profile = Annotated[CircleProfile | RectProfile | PolygonProfile, Field(discriminator="shape")]


class LoftOp(_Strict):
    op: Literal["loft"]
    id: Id
    plane: Plane
    # bottom lies on the plane, top is `height` away along the plane's + direction
    bottom: Profile
    top: Profile
    height: Len
    at: Point3


class LinearPattern(_Strict):
    kind: Literal["linear"]
    # the move from each hole to the next
    step: Point3


class CircularPattern(_Strict):
    kind: Literal["circular"]
    ring_radius: Len
    # where the first hole sits on the ring
    start_deg: Annotated[float, Field(ge=-360, le=360)] | Expr


class HolePatternOp(_Strict):
    op: Literal["hole_pattern"]
    id: Id
    target: Ref
    radius: Len
    depth: Len
    axis: Axis
    count: Annotated[int, Field(ge=1, le=MAX_HOLES)]
    # linear: the first hole's center; circular: the ring's center
    at: Point3
    pattern: Annotated[LinearPattern | CircularPattern, Field(discriminator="kind")]


class ImportedOp(_Strict):
    # a part from someone's CAD file as uploaded (POST /imports), for review; approved additive change. Designers
    # never write it: the schemas sent to llama-server leave it out
    op: Literal["imported"]
    id: Id
    import_id: Annotated[str, StringConstraints(pattern=r"^imp_[0-9a-f]{12}$")]


Op = Annotated[
    BoxOp
    | CylinderOp
    | PolygonExtrudeOp
    | HoleOp
    | UnionOp
    | CutOp
    | IntersectOp
    | FilletOp
    | ChamferOp
    | ShellOp
    | TranslateOp
    | RotateOp
    | MirrorOp
    | RevolveOp
    | LoftOp
    | HolePatternOp,
    Field(discriminator="op"),
]
# what a template's ops may be: every Op, plus an uploaded part for review. Patches only bring in Ops
AnyOp = Annotated[
    BoxOp
    | CylinderOp
    | PolygonExtrudeOp
    | HoleOp
    | UnionOp
    | CutOp
    | IntersectOp
    | FilletOp
    | ChamferOp
    | ShellOp
    | TranslateOp
    | RotateOp
    | MirrorOp
    | RevolveOp
    | LoftOp
    | HolePatternOp
    | ImportedOp,
    Field(discriminator="op"),
]


class DesignTemplate(_Strict):
    strategy: Annotated[str, StringConstraints(max_length=120)]
    # at least one, except for an imported part, which has no dimensions to sweep
    params: Annotated[list[Param], Field(max_length=8)]
    device_pose: DevicePose
    ops: Annotated[list[AnyOp], Field(min_length=1, max_length=25)]
    output: Ref

    @model_validator(mode="after")
    def _ids_unique_and_output_exists(self) -> "DesignTemplate":
        if not self.params and not any(op.op == "imported" for op in self.ops):
            raise ValueError("params: List should have at least 1 item after validation, not 0")
        ids = [op.id for op in self.ops]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate op ids: {dupes}")
        if self.output not in ids:
            raise ValueError(f"output {self.output!r} is not the id of any op")
        return self


def _flatten(node, defs: dict):
    # inline $refs, oneOf -> anyOf, drop discriminator and title keys
    if isinstance(node, list):
        return [_flatten(item, defs) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        siblings = {k: v for k, v in node.items() if k != "$ref"}
        target = defs[node["$ref"].rsplit("/", 1)[-1]]
        return _flatten({**target, **siblings}, defs)
    out = {}
    for key, value in node.items():
        if key in ("discriminator", "title", "$defs"):
            continue
        if key == "properties":
            # keys here are field names, not schema keywords
            out[key] = {name: _flatten(sub, defs) for name, sub in value.items()}
        else:
            out["anyOf" if key == "oneOf" else key] = _flatten(value, defs)
    return out


def designers_only(node):
    """A flattened schema without the imported op, and with at least one param: what designers may write."""
    if isinstance(node, list):
        return [designers_only(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key == "anyOf" and isinstance(value, list):
            value = [v for v in value if (v.get("properties") or {}).get("op", {}).get("const") != "imported"]
        out[key] = designers_only(value)
    params = (out.get("properties") or {}).get("params")
    if isinstance(params, dict) and params.get("type") == "array" and "strategy" in out["properties"]:
        # the same key order pydantic writes for a list with both bounds
        bounded = {}
        for key, value in params.items():
            bounded[key] = value
            if key == "maxItems":
                bounded["minItems"] = 1
        out["properties"]["params"] = bounded
    return out


def design_template_json_schema() -> dict:
    """Flat JSON Schema that llama-server can enforce."""
    raw = DesignTemplate.model_json_schema()
    return designers_only(_flatten(raw, raw.get("$defs", {})))


def write_schema(path: Path = SCHEMA_PATH) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    # one line keeps it small; read schema.py for the readable version
    text = json.dumps(design_template_json_schema()) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return len(text.encode("utf-8"))


if __name__ == "__main__":
    size = write_schema()
    print(f"wrote {SCHEMA_PATH} ({size} bytes)")
