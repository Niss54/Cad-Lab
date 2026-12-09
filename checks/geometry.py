"""Geometry helpers for the §8 checks: placement, overlaps, support contact, ports, meshing, STL export."""

import itertools
import math
from dataclasses import dataclass, field
from pathlib import Path

import cadquery as cq
import numpy as np

from checks.support import support_face
from grammar.compile import compile_template, place_twin
from grammar.schema import DesignTemplate
from twins.models import NO_DEVICE, ConstraintSheet, DeviceTwin, Port

# overlaps up to this count as touching, not colliding (collision and ports)
TOUCH_MM3 = 1.0
# the part counts as touching the support face if it comes this close
SUPPORT_GAP_MM = 0.5
SUPPORT_MIN_FRAC = 0.15
# how far the device's tilt may be from the requested angle
TILT_TOL_DEG = 3.0
# retained: a device face pointing down (outward normal z below this) must be held. The face it rests
# on (Placed.support_face) needs the part within SUPPORT_GAP_MM over this share of its area; any other
# face (a leaning screen's back) needs a real rest: this much contact, reaching at least this high up
# the device (FaceContact.top_mm)
DOWN_NZ = -0.2
RETAIN_MIN_FRAC = 0.10
REST_MIN_MM2 = 300.0
REST_MIN_HEIGHT_MM = 20.0
FACES = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")
# twin axes: X width, Y thickness front to back, Z height
FACE_NAMES = {"+X": "right", "-X": "left", "+Y": "back", "-Y": "front", "+Z": "top", "-Z": "bottom"}
# made-up ports that mark layers just outside the device's faces, and tiny markers on the face
# centers that give its axes after the pose; their ids can't clash with real ones
_SUPPORT_ID = "zz_support_face_layer"
_RELIEF_ID = "zz_support_face_relief"
_TOP_ID, _BOTTOM_ID = "zz_marker_top", "zz_marker_bottom"
_RIGHT_ID, _LEFT_ID = "zz_marker_right", "zz_marker_left"
_FACE_IDS = {f: f"zz_face_layer_{'p' if f[0] == '+' else 'm'}{f[1].lower()}" for f in FACES}
_MARKERS = (_SUPPORT_ID, _RELIEF_ID, _TOP_ID, _BOTTOM_ID, _RIGHT_ID, _LEFT_ID, *_FACE_IDS.values())


@dataclass
class Placed:
    body: cq.Shape
    keepouts: dict[str, cq.Solid]
    # 0.5 mm thick slab covering the support face, just outside the device
    support: cq.Solid
    # the same face, but thicker than the clearance: part material in here is where the device rests
    relief: cq.Solid
    relief_depth: float
    # the device's own +Z (height) axis after its pose, as a unit vector
    up: tuple[float, float, float]
    # every face: its 0.5 mm contact slab and its outward normal, both after the pose
    faces: dict[str, tuple[cq.Solid, tuple[float, float, float]]] = field(default_factory=dict)
    # the center of the device's bottom face (the twin frame origin) after the pose
    base: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # the face it rests on after the pose (checks/support.py); support and relief are built on it
    support_face: str = "-Z"
    # "support face: +X (device turned 90 deg)" when that isn't the twin's own support_face, else ""
    support_note: str = ""


@dataclass
class FaceContact:
    face: str
    area_mm2: float
    face_area_mm2: float
    # how high the part's touch reaches: up the device's height axis from its bottom face; for a device the
    # pose turned onto another face (its height axis may lie flat), straight up from its lowest point
    top_mm: float


def tilt_deg(placed: Placed) -> float:
    """Angle between the device's height axis and the desk: 90 = upright, 0 = lying flat."""
    return math.degrees(math.asin(max(-1.0, min(1.0, placed.up[2]))))


def _face_layer(twin: DeviceTwin, pid: str, depth: float, grow: float = 0.0, face: str | None = None) -> Port:
    face = face or twin.support_face
    axis = "XYZ".index(face[1])
    dev = twin.bbox_mm()
    others = [i for i in range(3) if i != axis]
    # twin frame: centered in X and Y, bottom on z=0, so a full face is centered at (0, 0, z/2)
    center = (0.0, 0.0, dev[2] / 2)
    return Port(
        id=pid,
        face=face,
        center_uv=[center[i] for i in others],
        size_wh=[dev[i] + 2 * grow for i in others],
        keepout_depth_mm=depth,
    )


def place(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, clearance: float) -> Placed:
    # the face it rests on is the twin's support_face unless the pose has turned that face away from down
    rest, note = support_face(template, params, twin, clearance)
    # the layers ride along with place_twin as extra ports, so they get exactly the device's pose
    relief_depth = max(SUPPORT_GAP_MM, clearance + 0.1)
    # the relief also reaches past the face's edges, or the floor beside the device would still
    # touch its bottom edge and read as zero clearance
    mid_z = twin.bbox_mm()[2] / 2
    layers = [
        _face_layer(twin, _SUPPORT_ID, SUPPORT_GAP_MM, face=rest),
        _face_layer(twin, _RELIEF_ID, relief_depth, grow=clearance + 0.1, face=rest),
        # 1 mm cubes on the face centers; top minus bottom is the device's +Z, right minus left its +X
        Port(id=_TOP_ID, face="+Z", center_uv=[0, 0], size_wh=[1, 1], keepout_depth_mm=1),
        Port(id=_BOTTOM_ID, face="-Z", center_uv=[0, 0], size_wh=[1, 1], keepout_depth_mm=1),
        Port(id=_RIGHT_ID, face="+X", center_uv=[0, mid_z], size_wh=[1, 1], keepout_depth_mm=1),
        Port(id=_LEFT_ID, face="-X", center_uv=[0, mid_z], size_wh=[1, 1], keepout_depth_mm=1),
        *(_face_layer(twin, _FACE_IDS[f], SUPPORT_GAP_MM, face=f) for f in FACES),
    ]
    body, boxes = place_twin(twin.model_copy(update={"ports": [*twin.ports, *layers]}), template, params, clearance)
    made = {pid: boxes.pop(pid) for pid in _MARKERS}
    z = (made[_TOP_ID].Center() - made[_BOTTOM_ID].Center()).normalized()
    x = (made[_RIGHT_ID].Center() - made[_LEFT_ID].Center()).normalized()
    # the twin frame is right-handed, so its +Y is Z cross X
    axes = {"X": x, "Y": z.cross(x), "Z": z}
    faces = {}
    for f in FACES:
        n = axes[f[1]] * (1 if f[0] == "+" else -1)
        faces[f] = (made[_FACE_IDS[f]], (n.x, n.y, n.z))
    up = (z.x, z.y, z.z)
    # the bottom marker is a 1 mm cube just under the bottom face, so the face center is 0.5 mm above it
    b = made[_BOTTOM_ID].Center() + z * 0.5
    return Placed(body, boxes, made[_SUPPORT_ID], made[_RELIEF_ID], relief_depth, up, faces, (b.x, b.y, b.z), rest, note)


def compile_part(
    template: DesignTemplate, params: dict[str, float], twin: DeviceTwin | None, sheet: ConstraintSheet
) -> tuple[cq.Solid | None, str | None]:
    if twin is None and sheet.device_id != NO_DEVICE:
        # only a sheet for no device may come without a twin; for any other sheet a missing twin is a
        # caller's mistake and fails with the AttributeError it always did, never as a part with no device
        raise AttributeError(f"the sheet is for device {sheet.device_id!r} but no twin was given")
    result = compile_template(template, params, twin, sheet.clearance_mm)
    return result.solid, result.error


def bbox_mm(shape: cq.Shape) -> list[float]:
    bb = shape.BoundingBox()
    return [bb.xlen, bb.ylen, bb.zlen]


def bed_fit_reason(bbox: list[float], bed: list[float]) -> str | None:
    over = [(axis, size - limit) for axis, size, limit in zip("XYZ", bbox, bed) if size > limit + 1e-6]
    if not over:
        return None
    worst = ", ".join(f"{axis} over by {mm:.1f} mm" for axis, mm in over)
    size = " x ".join(f"{v:.1f}" for v in bbox)
    return f"bbox {size} mm does not fit the {' x '.join(f'{v:g}' for v in bed)} mm bed ({worst})"


# an asked size is met within 1 mm, or 2% of it for a big one
SIZE_TOL_MM = 1.0
SIZE_TOL_FRAC = 0.02


def size_reason(bbox: list[float], asked: list[float]) -> str | None:
    """None when every asked size is one of the part's three outer sizes (each used once); else what is off."""
    best: tuple[float, tuple[float, ...]] | None = None
    for dims in itertools.permutations(bbox, len(asked)):
        off = sum(max(0.0, abs(d - a) - max(SIZE_TOL_MM, SIZE_TOL_FRAC * a)) for d, a in zip(dims, asked))
        if best is None or off < best[0]:
            best = (off, dims)
    if best is None or best[0] <= 1e-9:
        return None
    size = " x ".join(f"{v:.1f}" for v in bbox)
    want = " x ".join(f"{v:g}" for v in asked)
    return f"size: the part is {size} mm but the request asks for {want} mm (off by {best[0]:.1f} mm)"


def _boxes_meet(a: cq.Shape, b: cq.Shape) -> bool:
    ba, bb = a.BoundingBox(), b.BoundingBox()
    return not (
        ba.xmax < bb.xmin or bb.xmax < ba.xmin
        or ba.ymax < bb.ymin or bb.ymax < ba.ymin
        or ba.zmax < bb.zmin or bb.zmax < ba.zmin
    )


def overlap(a: cq.Shape, b: cq.Shape) -> tuple[float, cq.Shape | None]:
    # skip the boolean when the bounding boxes don't even meet
    if not _boxes_meet(a, b):
        return 0.0, None
    inter = a.intersect(b)
    return max(0.0, inter.Volume()), inter


def clearance_mm(part: cq.Shape, placed: Placed) -> float:
    # a device may rest on its support face, so carve the part away just outside that face first;
    # what's left is measured against the device, so only the gaps on the other sides count
    if _boxes_meet(part, placed.relief):
        part = part.cut(placed.relief)
        if not part.Solids():
            # the part was nothing but the resting surface
            return placed.relief_depth
    return float(part.distance(placed.body))


def collision_side(body: cq.Shape, inter: cq.Shape) -> str:
    # direction from the device center to the overlap's center, measured in device half-sizes,
    # so a hit near the top of a flat device reads as +Z rather than whichever axis is longest
    c, o = body.Center(), inter.Center()
    bb = body.BoundingBox()
    half = (bb.xlen / 2, bb.ylen / 2, bb.zlen / 2)
    d = (o.x - c.x, o.y - c.y, o.z - c.z)
    ratios = [abs(d[i]) / half[i] if half[i] > 0 else 0.0 for i in range(3)]
    i = max(range(3), key=ratios.__getitem__)
    if ratios[i] < 0.05:
        return "at the device center"
    return f"on {'+' if d[i] > 0 else '-'}{'XYZ'[i]} side"


def tessellate(shape: cq.Shape, tolerance: float = 0.1, angular: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    verts, tris = shape.tessellate(tolerance, angular)
    points = np.array([v.toTuple() for v in verts], dtype=float).reshape(-1, 3)
    return points, np.array(tris, dtype=int).reshape(-1, 3)


def _contact_patch(part: cq.Shape, slab: cq.Solid) -> tuple[float, float, np.ndarray]:
    """(contact area, face area, points of the contact patch) for a thin slab on a face."""
    big = max(slab.Faces(), key=lambda f: f.Area())
    face_area = big.Area()
    _, inter = overlap(part, slab)
    if inter is None or inter.Volume() <= 0:
        return 0.0, face_area, np.empty((0, 3))
    points, tris = tessellate(inter)
    if len(tris) == 0:
        return 0.0, face_area, np.empty((0, 3))
    # the overlap is a thin layer, so its shadow on the face is half its area seen along the face normal
    normal = np.array(big.normalAt().toTuple())
    p = points[tris]
    area_vectors = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]) / 2
    return float(np.abs(area_vectors @ normal).sum() / 2), face_area, points


def support_contact(part: cq.Shape, slab: cq.Solid) -> tuple[float, float]:
    """(contact area, support face area) in mm2."""
    area, face_area, _ = _contact_patch(part, slab)
    return area, face_area


def face_contacts(part: cq.Shape, placed: Placed) -> list[FaceContact]:
    """How the part touches every device face that points down."""
    up, base = np.array(placed.up), np.array(placed.base)
    low = placed.body.BoundingBox().zmin
    out = []
    for face, (layer, normal) in placed.faces.items():
        if normal[2] < DOWN_NZ:
            area, face_area, points = _contact_patch(part, layer)
            if not len(points):
                top = 0.0
            elif placed.support_note:
                # turned onto another face: world Z, since its own height axis may now lie flat
                top = float(points[:, 2].max() - low)
            else:
                top = float(((points - base) @ up).max())
            out.append(FaceContact(face, area, face_area, max(0.0, top)))
    return out


def blocked_ports(
    part: cq.Shape, keepouts: dict[str, cq.Solid], open_ports: list[str]
) -> tuple[list[tuple[str, float]], list[str]]:
    """(blocked (port, mm3) pairs, requested ports the twin doesn't have)."""
    # an empty list means every port on the twin must stay open
    wanted = open_ports or list(keepouts)
    blocked, missing = [], []
    for pid in wanted:
        if pid not in keepouts:
            missing.append(pid)
            continue
        vol, _ = overlap(part, keepouts[pid])
        if vol > TOUCH_MM3:
            blocked.append((pid, vol))
    return blocked, missing


def export_step(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin,
    sheet: ConstraintSheet,
    path: str | Path,
) -> Path:
    """The part as a STEP solid (exact faces, not triangles), for any CAD program."""
    part, error = compile_part(template, params, twin, sheet)
    if part is None:
        raise ValueError(error)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(part, str(path), "STEP")
    return path


def export_stl(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin | None,
    sheet: ConstraintSheet,
    path: str | Path,
) -> Path:
    part, error = compile_part(template, params, twin, sheet)
    if part is None:
        raise ValueError(error)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(part, str(path), tolerance=0.1, angularTolerance=0.1)
    return path
