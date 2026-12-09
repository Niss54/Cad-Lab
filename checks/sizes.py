"""Matches your sizes: each size the request gives, measured on the built part's matching feature or its box."""

import itertools
import math
from dataclasses import dataclass, field

import cadquery as cq
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_SurfaceType
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_Orientation, TopAbs_State

from checks.report import SizeMatch, size_tolerance
from twins.models import DeviceTwin, StatedSize

# more faces than this (a part made from a mesh) and only the box is measured
MAX_FACES = 400
# a round face must go at least half way around its axis to count as a hole, a boss or an opening, so a fillet
# (a quarter turn) never does
MIN_ROUND_SPAN = math.pi - 0.05
# faces this close to parallel count as parallel
PARALLEL = 0.999
# how many candidate pairs per size are tried with the inside/outside test, closest first
TRIES = 40
# which features each kind of size is compared with (the box only for "overall")
FAMILIES = {
    "hole": ("round_hole",),
    "opening": ("round_hole", "gap"),
    "wall": ("wall", "round_wall"),
    "depth": ("step", "hole_depth", "gap"),
    "spacing": ("axis_spacing", "gap"),
}
FEATURE_WORDS = {
    "round_hole": "round hole or opening",
    "gap": "gap between two facing walls",
    "wall": "wall thickness",
    "round_wall": "round wall thickness",
    "step": "height between two flat faces",
    "hole_depth": "depth of a round hole",
    "axis_spacing": "distance between two round features",
}


@dataclass
class _Round:
    # one cylinder (all its faces together): radius, a point on its axis, the axis, how far around it goes,
    # where it starts and ends along the axis, and whether it is a hole (concave) or a boss (convex)
    radius: float
    point: np.ndarray
    axis: np.ndarray
    span: float
    t0: float
    t1: float
    concave: bool


@dataclass
class _Faces:
    normals: np.ndarray
    centers: np.ndarray
    # each planar face's bounding box corners, for the "do they face each other" test
    corners: list[np.ndarray]
    rounds: list[_Round] = field(default_factory=list)


def _vec(p) -> np.ndarray:
    return np.array([p.X(), p.Y(), p.Z()], dtype=float)


def _normal(adaptor: BRepAdaptor_Surface, face, u: float, v: float) -> np.ndarray | None:
    props = BRepLProp_SLProps(adaptor, u, v, 1, 1e-6)
    if not props.IsNormalDefined():
        return None
    n = _vec(props.Normal())
    # the face's own orientation says which side is outside the solid
    return -n if face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED else n


def _box_corners(face: cq.Face) -> np.ndarray:
    bb = face.BoundingBox()
    return np.array([[x, y, z] for x in (bb.xmin, bb.xmax) for y in (bb.ymin, bb.ymax) for z in (bb.zmin, bb.zmax)])


def _same_axis(a: _Round, b: _Round) -> bool:
    if abs(a.radius - b.radius) > 1e-3 or abs(abs(float(a.axis @ b.axis)) - 1) > 1e-6:
        return False
    d = b.point - a.point
    return float(np.linalg.norm(d - (d @ a.axis) * a.axis)) < 1e-3


def _read(shape: cq.Shape) -> _Faces | None:
    """The planar faces and the cylinders of the part, or None when it has too many faces to compare."""
    faces = shape.Faces()
    if len(faces) > MAX_FACES:
        return None
    normals, centers, corners, rounds = [], [], [], []
    for f in faces:
        adaptor = BRepAdaptor_Surface(f.wrapped)
        kind = adaptor.GetType()
        umin, umax, vmin, vmax = BRepTools.UVBounds_s(f.wrapped)
        if kind == GeomAbs_SurfaceType.GeomAbs_Plane:
            n = _normal(adaptor, f.wrapped, (umin + umax) / 2, (vmin + vmax) / 2)
            if n is None:
                continue
            c = f.Center()
            normals.append(n / np.linalg.norm(n))
            centers.append(np.array([c.x, c.y, c.z]))
            corners.append(_box_corners(f))
        elif kind == GeomAbs_SurfaceType.GeomAbs_Cylinder:
            cyl = adaptor.Cylinder()
            axis_line = cyl.Axis()
            point, axis = _vec(axis_line.Location()), _vec(axis_line.Direction())
            um, vm = (umin + umax) / 2, (vmin + vmax) / 2
            n = _normal(adaptor, f.wrapped, um, vm)
            if n is None:
                continue
            p = _vec(adaptor.Value(um, vm))
            d = p - point
            radial = d - (d @ axis) * axis
            ends = [float((_vec(adaptor.Value(um, v)) - point) @ axis) for v in (vmin, vmax)]
            r = _Round(cyl.Radius(), point, axis, umax - umin, min(ends), max(ends), float(n @ radial) < 0)
            # the faces of one cylinder (OpenCascade often splits a full one in two) count as one
            same = next((x for x in rounds if x.concave == r.concave and _same_axis(x, r)), None)
            if same is None:
                rounds.append(r)
            else:
                lo, hi = sorted(float((r.point + e * r.axis - same.point) @ same.axis) for e in (r.t0, r.t1))
                same.span, same.t0, same.t1 = min(2 * math.pi, same.span + r.span), min(same.t0, lo), max(same.t1, hi)
    if not normals:
        return _Faces(np.zeros((0, 3)), np.zeros((0, 3)), [], [r for r in rounds if r.span >= MIN_ROUND_SPAN])
    return _Faces(np.array(normals), np.array(centers), corners, [r for r in rounds if r.span >= MIN_ROUND_SPAN])


def _basis(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(n, a)
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


def _overlap_center(fs: _Faces, i: int, j: int) -> np.ndarray | None:
    """Where two parallel faces face each other, as a point on face i's plane; None when they don't overlap."""
    n = fs.normals[i]
    u, v = _basis(n)
    a, b = fs.corners[i], fs.corners[j]
    au, av, bu, bv = a @ u, a @ v, b @ u, b @ v
    lo_u, hi_u = max(au.min(), bu.min()), min(au.max(), bu.max())
    lo_v, hi_v = max(av.min(), bv.min()), min(av.max(), bv.max())
    # they must face each other over at least half a millimetre each way
    if hi_u - lo_u < 0.5 or hi_v - lo_v < 0.5:
        return None
    uc, vc = (lo_u + hi_u) / 2, (lo_v + hi_v) / 2
    return (fs.centers[i] @ n) * n + uc * u + vc * v


class _Inside:
    def __init__(self, shape: cq.Shape) -> None:
        self.classifier = BRepClass3d_SolidClassifier(shape.wrapped)

    def __call__(self, p: np.ndarray) -> bool:
        self.classifier.Perform(gp_Pnt(*map(float, p)), 1e-6)
        return self.classifier.State() == TopAbs_State.TopAbs_IN


def _pairs(fs: _Faces, family: str) -> list[tuple[float, int, int]]:
    """(distance, i, j) for planar face pairs of one family: gap, wall or step."""
    if len(fs.normals) < 2:
        return []
    dots = fs.normals @ fs.normals.T
    # signed distance from face i's plane to face j's center, along face i's normal
    dist = np.einsum("ijk,ik->ij", fs.centers[None, :, :] - fs.centers[:, None, :], fs.normals)
    i, j = np.triu_indices(len(fs.normals), k=1)
    d, dd = dist[i, j], dots[i, j]
    if family == "gap":
        keep = (dd < -PARALLEL) & (d > 0.05)
    elif family == "wall":
        keep = (dd < -PARALLEL) & (d < -0.05)
    else:
        keep = (dd > PARALLEL) & (np.abs(d) > 0.05)
    return [(abs(float(x)), int(a), int(b)) for x, a, b in zip(d[keep], i[keep], j[keep])]


def _candidates(fs: _Faces, family: str) -> list[float]:
    """Sizes of one feature family that need no inside/outside test."""
    rounds = fs.rounds
    if family == "round_hole":
        return [2 * r.radius for r in rounds if r.concave]
    if family == "hole_depth":
        return [r.t1 - r.t0 for r in rounds if r.concave]
    if family == "round_wall":
        return [o.radius - h.radius for o in rounds if not o.concave for h in rounds if h.concave
                and o.radius > h.radius and abs(abs(float(o.axis @ h.axis)) - 1) < 1e-6
                and np.linalg.norm((h.point - o.point) - ((h.point - o.point) @ o.axis) * o.axis) < 1e-3]
    if family == "axis_spacing":
        out = []
        for a, b in itertools.combinations(rounds, 2):
            if abs(abs(float(a.axis @ b.axis)) - 1) > 1e-6:
                continue
            d = b.point - a.point
            gap = float(np.linalg.norm(d - (d @ a.axis) * a.axis))
            if gap > 1e-3:
                out.append(gap)
        return out
    return []


def _closest(fs: _Faces, families: tuple[str, ...], mm: float, inside: _Inside) -> tuple[float, str] | None:
    """The feature size closest to mm among these families, with the family it came from."""
    best: tuple[float, str] | None = None

    def offer(value: float, fam: str) -> None:
        nonlocal best
        if best is None or abs(value - mm) < abs(best[0] - mm):
            best = (value, fam)

    for fam in families:
        if fam in ("gap", "wall", "step"):
            pairs = sorted(_pairs(fs, fam), key=lambda p: abs(p[0] - mm))
            for value, i, j in pairs[:TRIES]:
                if best is not None and abs(value - mm) >= abs(best[0] - mm):
                    break
                if fam == "step":
                    offer(value, fam)
                    break
                at = _overlap_center(fs, i, j)
                if at is None:
                    continue
                # half way across: empty for a gap, inside the part for a wall
                mid = at + fs.normals[i] * (value / 2 if fam == "gap" else -value / 2)
                if inside(mid) == (fam == "wall"):
                    offer(value, fam)
                    break
        else:
            for value in _candidates(fs, fam):
                offer(value, fam)
    return best


def _match_set(sizes: list[StatedSize], dims: list[float]) -> list[float]:
    """Each size's dimension when the sizes are matched to the dims as a set (each dim used once)."""
    if len(sizes) > len(dims):
        return [min(dims, key=lambda d: abs(d - s.mm)) for s in sizes]
    best: tuple[float, tuple[float, ...]] | None = None
    for pick in itertools.permutations(dims, len(sizes)):
        off = sum(max(0.0, abs(d - s.mm) - size_tolerance(s.mm)) for d, s in zip(pick, sizes))
        if best is None or off < best[0] - 1e-9:
            best = (off, pick)
    return list(best[1]) if best else []


def match_sizes(part: cq.Shape, sizes: list[StatedSize], twin: DeviceTwin | None) -> list[SizeMatch]:
    """Every stated size, measured: overall on the part's box, device on the twin, the rest on matching features."""
    out: dict[int, SizeMatch] = {}
    bb = part.BoundingBox()
    box = [bb.xlen, bb.ylen, bb.zlen]

    overall = [(k, s) for k, s in enumerate(sizes) if s.kind == "overall"]
    for (k, s), got in zip(overall, _match_set([s for _, s in overall], box)):
        axis = "XYZ"[box.index(got)]
        out[k] = SizeMatch(what=s.what, kind=s.kind, asked_mm=s.mm, got_mm=round(got, 2), feature=f"outer size {axis}",
                           ok=abs(got - s.mm) <= size_tolerance(s.mm))

    device = [(k, s) for k, s in enumerate(sizes) if s.kind == "device"]
    if device:
        dims = list(twin.bbox_mm()) if twin is not None else []
        picks = _match_set([s for _, s in device], dims) if dims else [None] * len(device)
        for (k, s), got in zip(device, picks):
            out[k] = SizeMatch(what=s.what, kind=s.kind, asked_mm=s.mm, got_mm=None if got is None else round(got, 2),
                               feature="the device twin" if got is not None else "no device twin",
                               ok=got is not None and abs(got - s.mm) <= size_tolerance(s.mm))

    rest = [(k, s) for k, s in enumerate(sizes) if k not in out]
    if rest:
        fs = _read(part)
        inside = _Inside(part)
        for k, s in rest:
            if fs is None:
                out[k] = SizeMatch(what=s.what, kind=s.kind, asked_mm=s.mm, got_mm=None,
                                   feature=f"not measured: the part has over {MAX_FACES} faces", ok=False)
                continue
            found = _closest(fs, FAMILIES[s.kind], s.mm, inside)
            if found is None:
                words = " or ".join(FEATURE_WORDS[f] for f in FAMILIES[s.kind])
                out[k] = SizeMatch(what=s.what, kind=s.kind, asked_mm=s.mm, got_mm=None, feature=f"no {words}", ok=False)
            else:
                got, fam = found
                out[k] = SizeMatch(what=s.what, kind=s.kind, asked_mm=s.mm, got_mm=round(got, 2),
                                   feature=FEATURE_WORDS[fam], ok=abs(got - s.mm) <= size_tolerance(s.mm))
    return [out[k] for k in range(len(sizes))]


def sizes_reason(matches: list[SizeMatch]) -> str:
    """What is off, for the report's reasons: one clause per size that doesn't match."""
    parts = []
    for m in matches:
        if m.ok:
            continue
        if m.got_mm is None:
            parts.append(f"{m.what} {m.asked_mm:g} mm asked, {m.feature}")
        else:
            off = abs(m.got_mm - m.asked_mm)
            parts.append(f"{m.what} {m.asked_mm:g} mm asked, closest {m.feature} {m.got_mm:g} mm (off by {off:.1f} mm, "
                         f"allowed {size_tolerance(m.asked_mm):.1f})")
    return "sizes: " + "; ".join(parts)
