"""DeviceTwin and ConstraintSheet (frozen, see CALIPER_02 §7.1 and §7.2)."""

import os
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_serializer, model_validator
from pydantic.json_schema import SkipJsonSchema

# same flattening as the DesignTemplate schema, so llama-server sees one style
from grammar.schema import _flatten

LIBRARY = Path(__file__).resolve().parent / "library"
ROOT = LIBRARY.parents[1]
# files a mesh body may point at (twins/shapes.py reads them)
MESH_SUFFIXES = (".brep", ".step", ".stp", ".stl")

# twin ids double as file names in twins/library/
TwinId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
PortId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,23}$")]
Face = Literal["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
Vec2f = Annotated[list[float], Field(min_length=2, max_length=2)]
Vec3f = Annotated[list[float], Field(min_length=3, max_length=3)]

# how far (mm) the body may sit off the twin frame origin
_FRAME_TOL = 1e-3


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Primitive(_Strict):
    # `at` is the center; cylinders stand along Z. A mesh is the device's real shape from a CAD file (approved
    # additive change): `file` holds it in the twin frame, `size` and `at` are its bounding box
    shape: Literal["box", "cylinder", "mesh"]
    size: Vec3f | None = None
    radius: float | None = None
    height: float | None = None
    at: Vec3f
    file: Annotated[str, StringConstraints(max_length=1024)] | None = None

    @model_validator(mode="after")
    def _fields_match_shape(self) -> "Primitive":
        if self.shape == "mesh":
            name = Path(self.file or "")
            ok = (
                self.size is not None and min(self.size) > 0 and self.radius is None and self.height is None
                and name.suffix.lower() in MESH_SUFFIXES and ".." not in name.parts
            )
            if not ok:
                raise ValueError(f"mesh needs a positive size [x, y, z] and a file ending in {', '.join(MESH_SUFFIXES)}")
            return self
        if self.file is not None:
            raise ValueError("only a mesh body has a file")
        if self.shape == "box":
            ok = self.size is not None and self.radius is None and self.height is None and min(self.size) > 0
        else:
            ok = (
                self.size is None
                and self.radius is not None
                and self.height is not None
                and self.radius > 0
                and self.height > 0
            )
        if not ok:
            raise ValueError("box needs a positive size [x, y, z] only; cylinder needs a positive radius and height only")
        return self

    def half_extents(self) -> tuple[float, float, float]:
        if self.shape in ("box", "mesh"):
            x, y, z = self.size
            return x / 2, y / 2, z / 2
        return self.radius, self.radius, self.height / 2


class Port(_Strict):
    # center_uv is the port center in twin coordinates along the face's two other axes,
    # in XYZ order: ±X face -> (y, z), ±Y face -> (x, z), ±Z face -> (x, y).
    # size_wh is the keep-out width along u and height along v; it sticks out keepout_depth_mm from the face.
    id: PortId
    face: Face
    center_uv: Vec2f
    size_wh: Vec2f
    keepout_depth_mm: float


class DeviceTwin(_Strict):
    id: TwinId
    name: str
    mass_g: float | None
    body: Annotated[list[Primitive], Field(min_length=1)]
    ports: list[Port] = []
    support_face: Face = "-Z"

    @model_validator(mode="after")
    def _check_frame_and_ports(self) -> "DeviceTwin":
        lo, hi = self._bounds()
        off_center = abs(lo[0] + hi[0]) / 2 > _FRAME_TOL or abs(lo[1] + hi[1]) / 2 > _FRAME_TOL
        if abs(lo[2]) > _FRAME_TOL or off_center:
            raise ValueError(
                f"twin {self.id}: body must sit on z=0 and be centered in X and Y (twin frame), "
                f"got bounds {lo} to {hi}"
            )
        ids = [p.id for p in self.ports]
        if len(ids) != len(set(ids)):
            raise ValueError(f"twin {self.id}: duplicate port ids {ids}")
        return self

    def _bounds(self) -> tuple[list[float], list[float]]:
        lo = [min(p.at[i] - p.half_extents()[i] for p in self.body) for i in range(3)]
        hi = [max(p.at[i] + p.half_extents()[i] for p in self.body) for i in range(3)]
        return lo, hi

    def bbox_mm(self) -> tuple[float, float, float]:
        lo, hi = self._bounds()
        return hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]


def imports_dir() -> Path:
    """Where uploaded CAD files are kept (api/imports.py)."""
    return Path(os.getenv("IMPORTS_DIR") or ROOT / "artifacts" / "imports")


def user_twins_dir() -> Path:
    """Twins made from people's CAD files (POST /twins/from-import), one folder each; not in git."""
    return Path(os.getenv("TWINS_USER_DIR") or ROOT / "artifacts" / "twins_user")


def load_twin(twin_id: str) -> DeviceTwin:
    """Read twins/library/<twin_id>.json, or a twin made from a CAD file (user_twins_dir)."""
    # check the id first so it can't point outside the library folder
    TypeAdapter(TwinId).validate_python(twin_id)
    path = LIBRARY / f"{twin_id}.json"
    if not path.is_file() and (user_twins_dir() / twin_id / "twin.json").is_file():
        path = user_twins_dir() / twin_id / "twin.json"
    twin = DeviceTwin.model_validate_json(path.read_text(encoding="utf-8"))
    if twin.id != twin_id:
        raise ValueError(f"twins/library/{twin_id}.json has id {twin.id!r}")
    # a mesh body's file sits next to its JSON; geometry workers get the full path
    for p in twin.body:
        if p.shape == "mesh" and not Path(p.file).is_absolute():
            p.file = str(path.parent / p.file)
    return twin


class Orientation(_Strict):
    tilt_deg: float | None
    face_up: Face


# ConstraintSheet.device_id for a part that fits no device (a cup, a hook): there is no twin, and no device checks
NO_DEVICE = "none"

# which feature of the built part a size from the request names (checks/sizes.py measures each kind):
# overall = the part's outer size, hole = a round hole's diameter, opening = the inner width of a gap, slot or socket
# something fits in, wall = a wall's thickness, depth = how deep a pocket is or how high a lip stands, spacing =
# between two holes' centers, device = a size of the device the part holds (it is the twin's)
SizeKind = Literal["overall", "hole", "opening", "wall", "depth", "spacing", "device"]
SIZE_KINDS: tuple[str, ...] = get_args(SizeKind)


class StatedSize(_Strict):
    # one size the person wrote: what it measures, in mm, its kind, and the words they used ("6 mm", "2.5 in")
    what: Annotated[str, StringConstraints(max_length=80)]
    mm: Annotated[float, Field(gt=0)]
    kind: SizeKind
    said: Annotated[str, StringConstraints(max_length=24)] = ""


class ConstraintSheet(_Strict):
    # "object" is a freestanding part; the others say how the part holds its device
    part_type: Literal["stand", "mount", "bracket", "enclosure", "clip", "object"]
    device_id: TwinId
    orientation: Orientation
    clearance_mm: float = 0.3
    min_wall_mm: float = 1.6
    bed_mm: Vec3f = [220, 220, 250]
    open_ports: Annotated[list[PortId], Field(max_length=8)]
    must_be_stable: bool
    max_overhang_frac: float = 0.10
    objective: Literal["min_material", "max_wall"]
    notes: Annotated[str, StringConstraints(max_length=300)]
    # the outer sizes the person asked the part to have, in mm and in any order (approved additive change). Only
    # for a part that fits no device. Code sets it (agents/spec_agent.resolve); it is not in the schema Qwen fills in
    part_size_mm: SkipJsonSchema[
        Annotated[list[Annotated[float, Field(gt=0)]], Field(min_length=1, max_length=3)] | None
    ] = None
    # what is being made, in a few words, and every size the request gives (additive change, request-fidelity).
    # Code sets both from the general spec (agents/spec_agent.resolve); they are not in the schema Qwen fills in
    part: SkipJsonSchema[Annotated[str, StringConstraints(max_length=120)] | None] = None
    sizes: SkipJsonSchema[Annotated[list[StatedSize], Field(max_length=12)] | None] = None

    @model_serializer(mode="wrap")
    def _no_asked_size_no_key(self, handler):
        # a sheet without these is written exactly as it was before the fields existed
        data = handler(self)
        for key in ("part_size_mm", "part", "sizes"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


def constraint_sheet_json_schema() -> dict:
    """Flat JSON Schema for the spec agent's structured output."""
    raw = ConstraintSheet.model_json_schema()
    return _flatten(raw, raw.get("$defs", {}))
