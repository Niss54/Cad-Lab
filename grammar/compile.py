"""Grammar compiler: DesignTemplate + params + device twin -> one CadQuery solid (see CALIPER_02 §6)."""

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import cadquery as cq
from cadquery import Vector
from pydantic import ValidationError

from grammar.exprs import ExprError, eval_val
from perf.dag import IncrementalDAG, IncrementalReport, TopoId, _extract_param_refs
from grammar.schema import (
    MAX_HOLES,
    MAX_MM,
    BoxOp,
    ChamferOp,
    CircleProfile,
    CutOp,
    CylinderOp,
    DesignTemplate,
    FilletOp,
    HoleOp,
    HolePatternOp,
    ImportedOp,
    IntersectOp,
    LinearPattern,
    LoftOp,
    MirrorOp,
    PolygonExtrudeOp,
    Profile,
    RectProfile,
    RevolveOp,
    RotateOp,
    ShellOp,
    TranslateOp,
    UnionOp,
)
from twins.models import DeviceTwin, Port, Primitive

AXES = {"X": Vector(1, 0, 0), "Y": Vector(0, 1, 0), "Z": Vector(0, 0, 1)}
ORIGIN = Vector(0, 0, 0)
# polygon_extrude: points are (u, v) on the plane's two axes in XYZ order; the extrusion goes along
# the remaining axis in its + direction (XY -> +Z, XZ -> +Y, YZ -> +X)
PLANES = {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}
# two points closer than this count as the same point
EPS = 1e-6

Ev = Callable[[float | str], float]


@dataclass
class CompileResult:
    solid: cq.Solid | None
    error: str | None = None
    # 0-based index into template.ops; the error text uses the same number ("op 3 fillet: ...")
    op_index: int | None = None
    # fillets and chamfers that were left out because they couldn't be built ("op 7 fillet skipped: ...")
    notes: list[str] = field(default_factory=list)
    # populated when compiled with an IncrementalCompileSession
    incremental_report: IncrementalReport | None = None


class IncrementalCompileSession:
    """Caches real CadQuery op solids across repeated compilations using perf.dag.IncrementalDAG.

    Uses Red-Green verification and output-hash backdating so parameter edits only rebuild
    downstream OpenCascade solids whose inputs or resolved numeric expressions actually changed.
    """

    def __init__(self, template: DesignTemplate | dict) -> None:
        self.template = template if isinstance(template, DesignTemplate) else DesignTemplate.model_validate(template)
        self.dag = IncrementalDAG()
        self.last_report: IncrementalReport | None = None
        self._signature: str = self.template.model_dump_json()
        self._ctx: tuple[dict[str, float], DeviceTwin | None, float] = ({}, None, 0.0)

    def matches(self, template: DesignTemplate) -> bool:
        return template.model_dump_json() == self._signature


def _shape_hash(entry: dict) -> str:
    """Deterministic fingerprint for a cached CadQuery op entry (supports backdating)."""
    import hashlib
    import json

    if entry.get("error") is not None:
        raw = json.dumps({"error": entry["error"], "op_index": entry.get("op_index")}, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    shape = entry.get("shape")
    resolved = entry.get("resolved")
    geom_sig: dict | None = None
    if shape is not None:
        try:
            bb = shape.BoundingBox()
            geom_sig = {
                "vol": round(float(shape.Volume()), 6),
                "area": round(float(shape.Area()), 6),
                "bbox": [round(float(v), 5) for v in (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax)],
                "solids": len(shape.Solids()),
            }
        except Exception:
            geom_sig = None
    raw = json.dumps({"resolved": resolved, "geom": geom_sig, "notes": entry.get("notes", [])}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _resolve_op_value(val, ev: Ev):
    if isinstance(val, list):
        return [_resolve_op_value(x, ev) for x in val]
    if isinstance(val, dict):
        return {k: _resolve_op_value(v, ev) for k, v in val.items()}
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return round(float(ev(val)), 8)
        except Exception:
            return val
    return val


def _build_ops_incremental(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin | None,
    clearance: float,
    ev: Ev,
    session: IncrementalCompileSession,
) -> tuple[dict[str, cq.Shape], list[str], CompileResult | None, IncrementalReport]:
    values = resolve_params(template, params)
    dev = twin.bbox_mm() if twin is not None else None
    dag = session.dag
    session._ctx = (values, twin, float(clearance))

    dag.set_input("twin_bbox", dev)
    dag.set_input("clearance", float(clearance))
    for pname, pval in values.items():
        dag.set_input(f"param:{pname}", pval)

    known_params = set(values.keys())
    known_ops = {op.id for op in template.ops}
    op_index_map = {op.id: i for i, op in enumerate(template.ops)}

    # Ensure DAG nodes exist once per session
    if not dag._nodes:
        for i, op in enumerate(template.ops):
            op_dict = op.model_dump()
            op_refs = [r for r in _refs(op) if r in known_ops]
            param_refs = sorted(p for p in _extract_param_refs(op_dict) if p in known_params)
            deps = list(op_refs) + [f"param:{p}" for p in param_refs]
            if dev is not None or "@dev" in str(op_dict):
                deps.append("twin_bbox")
            if "@clear" in str(op_dict):
                deps.append("clearance")

            def _make_compute(cur_idx: int, cur_op, cur_op_refs: list[str]):
                def _compute(dep_vals: dict) -> dict:
                    dep_shapes: dict[str, cq.Shape] = {}
                    for r in cur_op_refs:
                        up = dep_vals[r]
                        if up.get("error") is not None:
                            return {"shape": None, "error": up["error"], "op_index": up["op_index"], "notes": up.get("notes", []), "resolved": None}
                        dep_shapes[r] = up["shape"]

                    cur_values, cur_twin, cur_clearance = session._ctx
                    cur_params = {k.removeprefix("param:"): v for k, v in dep_vals.items() if k.startswith("param:")}
                    merged_params = {**cur_values, **cur_params}
                    cur_ev = _evaluator(template, merged_params, cur_twin, cur_clearance)
                    resolved = _resolve_op_value(cur_op.model_dump(), cur_ev)
                    where = f"op {cur_idx} {cur_op.op}"
                    for ref in _refs(cur_op):
                        if ref not in dep_shapes:
                            return {"shape": None, "error": f"{where}: unknown ref '{ref}'", "op_index": cur_idx, "notes": [], "resolved": resolved}
                    op_notes: list[str] = []
                    try:
                        shape = _tidy(BUILDERS[cur_op.op](cur_op, cur_ev, dep_shapes))
                    except _Skipped as e:
                        shape = dep_shapes[cur_op.target]
                        op_notes.append(f"{where} skipped: {e}")
                    except Exception as e:
                        return {"shape": None, "error": f"{where}: {_message(e)}", "op_index": cur_idx, "notes": op_notes, "resolved": resolved}
                    return {"shape": shape, "error": None, "op_index": cur_idx, "notes": op_notes, "resolved": resolved}

                return _compute

            tid = TopoId(op_id=op.id, role=op.op, parents=tuple(deps))
            dag.add_node(op.id, op.op, deps, _make_compute(i, op, op_refs), topo_id=tid, hash_fn=_shape_hash)

    report = dag.evaluate_all()
    session.last_report = report

    built: dict[str, cq.Shape] = {}
    notes: list[str] = []
    for op in template.ops:
        entry = dag._nodes[op.id].value
        notes.extend(entry.get("notes", []))
        if entry.get("error") is not None:
            return built, notes, CompileResult(None, entry["error"], entry["op_index"], notes, report), report
        built[op.id] = entry["shape"]

    return built, notes, None, report


def resolve_params(template: DesignTemplate, params: dict[str, float]) -> dict[str, float]:
    names = [p.name for p in template.params]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ValueError(f"duplicate param names: {dupes}")
    unknown = sorted(set(params) - set(names))
    if unknown:
        raise ValueError(f"params not in the template: {unknown}")
    # any param not given falls back to the template's default
    return {p.name: float(params.get(p.name, p.default)) for p in template.params}


def _evaluator(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin | None, clearance: float) -> Ev:
    values = resolve_params(template, params)
    # no twin: a part that fits no device, so eval_val refuses @dev.x/y/z
    dev = twin.bbox_mm() if twin is not None else None

    def ev(val: float | str) -> float:
        return eval_val(val, values, dev, clearance)

    return ev


def _positive(what: str, x: float) -> float:
    if x <= 0:
        raise ValueError(f"{what} must be > 0, got {x:g}")
    return x


def _length(what: str, x: float) -> float:
    # a size in revolve, loft and hole_pattern: positive, and no bigger than the schema lets a plain number be
    if _positive(what, x) > MAX_MM:
        raise ValueError(f"{what} must be <= {MAX_MM:g}, got {x:g}")
    return x


def _between(what: str, x: float, lo: float, hi: float) -> float:
    if not lo <= x <= hi:
        raise ValueError(f"{what} must be between {lo:g} and {hi:g}, got {x:g}")
    return x


def _coord(what: str, x: float) -> float:
    return _between(what, x, -MAX_MM, MAX_MM)


def _turn(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    # > 0 when o -> a -> b turns left, 0 when the three are in line
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_edge(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float]) -> bool:
    # p is known to be in line with a-b; is it between them?
    return all(min(a[k], b[k]) - EPS <= p[k] <= max(a[k], b[k]) + EPS for k in (0, 1))


def _edges_meet(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float]) -> bool:
    t1, t2, t3, t4 = _turn(c, d, a), _turn(c, d, b), _turn(a, b, c), _turn(a, b, d)
    if ((t1 > EPS and t2 < -EPS) or (t1 < -EPS and t2 > EPS)) and ((t3 > EPS and t4 < -EPS) or (t3 < -EPS and t4 > EPS)):
        return True
    # an end of one edge lying on the other edge also counts
    ends = ((t1, c, d, a), (t2, c, d, b), (t3, a, b, c), (t4, a, b, d))
    return any(abs(t) <= EPS and _on_edge(p, q, x) for t, p, q, x in ends)


def _polygon_problem(pts: list[tuple[float, float]]) -> str | None:
    """Why these points are not a simple closed polygon; None when they are."""
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        if math.dist(pts[i], pts[j]) < EPS:
            return f"points {i} and {j} are the same point"
    if all(abs(_turn(pts[0], pts[1], p)) <= EPS for p in pts[2:]):
        return "the points are all on one line"
    for i in range(n):
        before, here, after = pts[i - 1], pts[i], pts[(i + 1) % n]
        back = (here[0] - before[0]) * (after[0] - here[0]) + (here[1] - before[1]) * (after[1] - here[1]) < 0
        if abs(_turn(before, here, after)) <= EPS and back:
            return f"the outline doubles back on itself at point {i}"
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                # the last edge closes onto the first; they share point 0
                continue
            if _edges_meet(pts[i], pts[i + 1], pts[j], pts[(j + 1) % n]):
                return f"edge {i}-{i + 1} crosses edge {j}-{(j + 1) % n}"
    return None


def _made(solid: cq.Shape, what: str) -> cq.Shape:
    # OpenCascade can hand back a broken or empty shape without raising
    if not solid.isValid() or len(solid.Solids()) != 1 or solid.Volume() <= EPS:
        raise ValueError(f"{what} did not make a valid solid")
    return solid


def _centered_box(size: list[float], center: Vector) -> cq.Solid:
    return cq.Solid.makeBox(*size, pnt=center - Vector(*size) * 0.5)


def _centered_cylinder(radius: float, length: float, axis: str, center: Vector) -> cq.Solid:
    d = AXES[axis]
    return cq.Solid.makeCylinder(radius, length, pnt=center - d * (length / 2), dir=d)


def _tidy(shape: cq.Shape) -> cq.Shape:
    # booleans hand back a Compound even when it holds one solid; unwrap it so later ops see a Solid
    solids = shape.Solids()
    if isinstance(shape, cq.Compound) and len(solids) == 1:
        return solids[0]
    return shape


def _occ_failed(e: Exception, context: str = "") -> ValueError:
    text = str(e).strip()
    detail = f"{type(e).__name__}: {text}" if text else type(e).__name__
    return ValueError(f"OpenCascade failed, {context} ({detail})" if context else f"OpenCascade failed ({detail})")


class _Skipped(Exception):
    """A fillet or chamfer that couldn't be built; the part goes on without it."""


def _box(op: BoxOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    size = [_positive("box size", ev(s)) for s in op.size]
    at = Vector(*map(ev, op.at))
    # centered: at is the box center; otherwise at is its min corner
    return _centered_box(size, at) if op.centered else cq.Solid.makeBox(*size, pnt=at)


def _cylinder(op: CylinderOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    radius = _positive("radius", ev(op.radius))
    height = _positive("height", ev(op.height))
    return _centered_cylinder(radius, height, op.axis, Vector(*map(ev, op.at)))


def _polygon_extrude(op: PolygonExtrudeOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    u, v, n = PLANES[op.plane]
    points = []
    for pu, pv in op.points:
        xyz = [0.0, 0.0, 0.0]
        xyz[u], xyz[v] = ev(pu), ev(pv)
        points.append(Vector(*xyz))
    face = cq.Face.makeFromWires(cq.Wire.makePolygon(points, close=True))
    if not face.isValid():
        raise ValueError(f"points do not make a simple polygon on {op.plane}: {[(p.x, p.y, p.z) for p in points]}")
    step = [0.0, 0.0, 0.0]
    step[n] = _positive("height", ev(op.height))
    return cq.Solid.extrudeLinear(face, Vector(*step)).translate(Vector(*map(ev, op.at)))


def _hole(op: HoleOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    radius = _positive("radius", ev(op.radius))
    depth = _positive("depth", ev(op.depth))
    tool = _centered_cylinder(radius, depth, op.axis, Vector(*map(ev, op.at)))
    return built[op.target].cut(tool).clean()


def _union(op: UnionOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    return built[op.a].fuse(built[op.b]).clean()


def _cut(op: CutOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    return built[op.a].cut(built[op.b]).clean()


def _intersect(op: IntersectOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    return built[op.a].intersect(built[op.b]).clean()


def _edge_op(op: FilletOp | ChamferOp, ev: Ev, built: dict[str, cq.Shape], kind: str) -> cq.Shape:
    radius = _positive("radius", ev(op.radius))
    picked = cq.Workplane().add(built[op.target]).edges(op.selector)
    edges = picked.vals()
    if not edges:
        raise ValueError(f"selector '{op.selector}' matched no edges on '{op.target}'")
    # rounding an edge is cosmetic: if OpenCascade can't do it, or it breaks the part up, the op is skipped
    try:
        result = (picked.fillet(radius) if kind == "fillet" else picked.chamfer(radius)).val()
    except Exception as e:
        shortest = min(edge.Length() for edge in edges)
        raise _Skipped(
            _occ_failed(e, f"{kind} radius {radius:g} on {len(edges)} '{op.selector}' edges (shortest edge {shortest:.3g})")
        ) from None
    n = len(result.Solids())
    if n > len(built[op.target].Solids()):
        raise _Skipped(f"split the part into {n} solids")
    return result


def _fillet(op: FilletOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    return _edge_op(op, ev, built, "fillet")


def _chamfer(op: ChamferOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    return _edge_op(op, ev, built, "chamfer")


def _hollow(target: cq.Shape, name: str, thickness: float) -> cq.Shape:
    # no face is removed: the outside stays as it is and an empty space appears inside
    try:
        result = _tidy(cq.Workplane().add(target).shell(-thickness).val())
    except Exception as e:
        raise _occ_failed(e, f"shell thickness {thickness:g} with no face removed") from None
    if not result.isValid() or not EPS < result.Volume() < target.Volume() - EPS:
        raise ValueError(f"shell thickness {thickness:g} leaves no hollow inside '{name}'; make it thinner")
    return result


def _shell(op: ShellOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    thickness = _positive("thickness", ev(op.thickness))
    if op.selector is None:
        return _hollow(built[op.target], op.target, thickness)
    picked = cq.Workplane().add(built[op.target]).faces(op.selector)
    if not picked.vals():
        raise ValueError(f"selector '{op.selector}' matched no faces on '{op.target}'")
    try:
        # negative thickness hollows inward, so the outside stays where it was
        return picked.shell(-thickness).val()
    except Exception as e:
        raise _occ_failed(e, f"shell thickness {thickness:g} removing '{op.selector}' faces") from None


def _translate(op: TranslateOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    return built[op.target].translate(Vector(*map(ev, op.vector)))


def _rotate(op: RotateOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    # right-hand rule around a world axis through the origin
    return built[op.target].rotate(ORIGIN, AXES[op.axis], ev(op.deg))


def _mirror(op: MirrorOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    # a mirrored copy only; union it with the original yourself if you want both
    return built[op.target].mirror(op.plane, ORIGIN)


def _revolve(op: RevolveOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    profile: list[tuple[float, float]] = []
    for i, (pr, ph) in enumerate(op.points):
        r, h = ev(pr), _coord(f"point {i} position along the axis", ev(ph))
        if r < 0:
            raise ValueError(
                f"point {i} [{r:g}, {h:g}] is on the wrong side of the {op.axis} axis: its distance from the axis must be >= 0"
            )
        profile.append((_between(f"point {i} distance from the axis", r, 0, MAX_MM), h))
    problem = _polygon_problem(profile)
    if problem:
        raise ValueError(f"points do not make a simple closed polygon: {problem}")
    angle = ev(op.angle)
    if not 0 < angle <= 360:
        raise ValueError(f"angle must be > 0 and <= 360, got {angle:g}")
    at = Vector(*(_coord("at", ev(c)) for c in op.at))
    # r runs along the next axis round (Z: +X, X: +Y, Y: +Z), so a part turn starts there and follows the right-hand rule
    k = "XYZ".index(op.axis)
    points = []
    for r, h in profile:
        xyz = [0.0, 0.0, 0.0]
        xyz[(k + 1) % 3], xyz[k] = r, h
        points.append(Vector(*xyz))
    try:
        solid = cq.Solid.revolve(cq.Wire.makePolygon(points, close=True), [], angle, ORIGIN, AXES[op.axis])
    except Exception as e:
        raise _occ_failed(e, f"revolving {len(points)} points by {angle:g} degrees around {op.axis}") from None
    return _made(solid, "the revolve").translate(at)


def _profile_wire(profile: Profile, which: str, plane: str, offset: float, ev: Ev) -> cq.Wire:
    u, v, n = PLANES[plane]

    def place(pu: float, pv: float) -> Vector:
        xyz = [0.0, 0.0, 0.0]
        xyz[u], xyz[v], xyz[n] = pu, pv, offset
        return Vector(*xyz)

    if isinstance(profile, CircleProfile):
        radius = _length(f"{which} radius", ev(profile.radius))
        return cq.Wire.makeCircle(radius, place(0, 0), AXES["XYZ"[n]])
    if isinstance(profile, RectProfile):
        half_u, half_v = (_length(f"{which} size", ev(s)) / 2 for s in profile.size)
        corners = [(-half_u, -half_v), (half_u, -half_v), (half_u, half_v), (-half_u, half_v)]
    else:
        corners = [(_coord(f"{which} point", ev(pu)), _coord(f"{which} point", ev(pv))) for pu, pv in profile.points]
        problem = _polygon_problem(corners)
        if problem:
            raise ValueError(f"{which} points do not make a simple polygon on {plane}: {problem}")
    return cq.Wire.makePolygon([place(pu, pv) for pu, pv in corners], close=True)


def _loft(op: LoftOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    height = _length("height", ev(op.height))
    at = Vector(*(_coord("at", ev(c)) for c in op.at))
    # same planes as polygon_extrude: the top is `height` along the remaining axis, + direction
    wires = [_profile_wire(op.bottom, "bottom", op.plane, 0.0, ev), _profile_wire(op.top, "top", op.plane, height, ev)]
    try:
        # straight walls between the two outlines
        solid = cq.Solid.makeLoft(wires, True)
    except Exception as e:
        raise _occ_failed(e, f"lofting a {op.bottom.shape} to a {op.top.shape} over {height:g}") from None
    return _made(solid, f"the loft from a {op.bottom.shape} to a {op.top.shape}").translate(at)


def _hole_pattern(op: HolePatternOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    radius = _length("radius", ev(op.radius))
    depth = _length("depth", ev(op.depth))
    count = int(_between("count", op.count, 1, MAX_HOLES))
    at = Vector(*(_coord("at", ev(c)) for c in op.at))
    if isinstance(op.pattern, LinearPattern):
        step = Vector(*(_coord("step", ev(c)) for c in op.pattern.step))
        if count > 1 and step.Length < EPS:
            raise ValueError("step must not be [0, 0, 0]: every hole would sit on the first one")
        centers = [at + step * i for i in range(count)]
    else:
        ring = _length("ring_radius", ev(op.pattern.ring_radius))
        start = _between("start_deg", ev(op.pattern.start_deg), -360, 360)
        # angles are measured like revolve's: from the next axis round (Z: +X, X: +Y, Y: +Z), right-hand rule
        k = "XYZ".index(op.axis)
        centers = []
        for i in range(count):
            turn = math.radians(start + 360 * i / count)
            xyz = [0.0, 0.0, 0.0]
            xyz[(k + 1) % 3], xyz[(k + 2) % 3] = ring * math.cos(turn), ring * math.sin(turn)
            centers.append(at + Vector(*xyz))
    tools = [_centered_cylinder(radius, depth, op.axis, c) for c in centers]
    try:
        return built[op.target].cut(*tools).clean()
    except Exception as e:
        raise _occ_failed(e, f"cutting {count} holes of radius {radius:g} from '{op.target}'") from None


def _imported(op: ImportedOp, ev: Ev, built: dict[str, cq.Shape]) -> cq.Shape:
    # the part from someone's CAD file as uploaded; twins/shapes.py made it a solid
    from twins.shapes import import_check_file, load_shape

    return load_shape(import_check_file(op.import_id))


BUILDERS = {
    "box": _box,
    "cylinder": _cylinder,
    "polygon_extrude": _polygon_extrude,
    "hole": _hole,
    "union": _union,
    "cut": _cut,
    "intersect": _intersect,
    "fillet": _fillet,
    "chamfer": _chamfer,
    "shell": _shell,
    "translate": _translate,
    "rotate": _rotate,
    "mirror": _mirror,
    "revolve": _revolve,
    "loft": _loft,
    "hole_pattern": _hole_pattern,
    "imported": _imported,
}


def _refs(op: BoxOp | CutOp | FilletOp) -> list[str]:
    return [getattr(op, f) for f in ("target", "a", "b") if hasattr(op, f)]


def _message(e: Exception) -> str:
    if isinstance(e, (ExprError, ValueError)):
        return str(e)
    # anything else came out of OpenCascade or CadQuery
    return str(_occ_failed(e))


def _build_ops(template: DesignTemplate, ev: Ev, built: dict[str, cq.Shape], notes: list[str]) -> CompileResult | None:
    """Build every op into `built`, in order; the failed CompileResult of the first op that can't be built."""
    for i, op in enumerate(template.ops):
        where = f"op {i} {op.op}"
        # refs must name ops that are already built, i.e. earlier in the list
        for ref in _refs(op):
            if ref not in built:
                return CompileResult(None, f"{where}: unknown ref '{ref}'", i, notes)
        try:
            built[op.id] = _tidy(BUILDERS[op.op](op, ev, built))
        except _Skipped as e:
            # only _edge_op raises this; the op's result is its target, unchanged
            built[op.id] = built[op.target]
            notes.append(f"{where} skipped: {e}")
        except Exception as e:
            return CompileResult(None, f"{where}: {_message(e)}", i, notes)
    return None


def compile_template(
    template: DesignTemplate | dict,
    params: dict[str, float],
    twin: DeviceTwin | None,
    clearance: float,
    cache: IncrementalCompileSession | None = None,
) -> CompileResult:
    try:
        if not isinstance(template, DesignTemplate):
            template = DesignTemplate.model_validate(template)
        ev = _evaluator(template, params, twin, clearance)
    except (ValidationError, ValueError) as e:
        return CompileResult(None, str(e))

    inc_report: IncrementalReport | None = None
    if cache is not None and cache.matches(template):
        built, notes, failed, inc_report = _build_ops_incremental(template, params, twin, clearance, ev, cache)
    else:
        built = {}
        notes = []
        failed = _build_ops(template, ev, built, notes)
    if failed is not None:
        return failed

    i = next(k for k, op in enumerate(template.ops) if op.id == template.output)
    solids = built[template.output].Solids()
    where = f"op {i} {template.ops[i].op}"
    if len(solids) != 1:
        return CompileResult(
            None, f"{where}: output '{template.output}' must be exactly one solid, got {len(solids)} solids", i, notes, inc_report
        )
    if not solids[0].isValid():
        return CompileResult(None, f"{where}: output '{template.output}' is 1 solid but not a valid one", i, notes, inc_report)
    return CompileResult(solids[0], notes=notes, incremental_report=inc_report)


def output_pieces(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin | None, clearance: float) -> list[cq.Solid]:
    """The separate solids the output op makes, where compile_template refuses more than one; [] if an op fails."""
    try:
        ev = _evaluator(template, params, twin, clearance)
    except (ValidationError, ValueError):
        return []
    built: dict[str, cq.Shape] = {}
    if _build_ops(template, ev, built, []) is not None:
        return []
    return built[template.output].Solids()


def _primitive(p: Primitive) -> cq.Solid:
    if p.shape == "mesh":
        # the device's real shape, already in the twin frame (POST /twins/from-import wrote it there)
        from twins.shapes import load_shape

        return load_shape(p.file)
    center = Vector(*p.at)
    if p.shape == "box":
        return _centered_box(p.size, center)
    # twin cylinders stand along Z
    return _centered_cylinder(p.radius, p.height, "Z", center)


def _keepout(port: Port, dev: tuple[float, float, float]) -> cq.Solid:
    axis = "XYZ".index(port.face[1])
    sign = 1.0 if port.face[0] == "+" else -1.0
    # twin frame: centered in X and Y, bottom face on z=0
    lo = (-dev[0] / 2, -dev[1] / 2, 0.0)
    hi = (dev[0] / 2, dev[1] / 2, dev[2])
    face = hi[axis] if sign > 0 else lo[axis]
    depth = _positive(f"port {port.id} keepout_depth_mm", port.keepout_depth_mm)
    size, center = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    size[axis], center[axis] = depth, face + sign * depth / 2
    # center_uv and size_wh run along the face's other two axes, in XYZ order
    for k, other in enumerate(i for i in range(3) if i != axis):
        size[other] = _positive(f"port {port.id} size_wh", port.size_wh[k])
        center[other] = port.center_uv[k]
    return _centered_box(size, Vector(*center))


def place_twin(
    twin: DeviceTwin,
    template: DesignTemplate,
    params: dict[str, float],
    clearance: float,
) -> tuple[cq.Shape, dict[str, cq.Solid]]:
    if twin is None:
        raise ValueError("place_twin needs a device twin: a part that fits no device has none to place")
    ev = _evaluator(template, params, twin, clearance)
    body: cq.Shape = _primitive(twin.body[0])
    for p in twin.body[1:]:
        body = body.fuse(_primitive(p))
    body = _tidy(body.clean())
    keepouts = {port.id: _keepout(port, twin.bbox_mm()) for port in twin.ports}

    pose = template.device_pose
    turns = [(axis, ev(deg)) for axis, deg in zip("XYZ", pose.rotate_deg)]
    at = Vector(*map(ev, pose.at))

    def move(shape: cq.Shape) -> cq.Shape:
        # world X first, then Y, then Z, all through the origin; then move to device_pose.at
        for axis, deg in turns:
            if deg:
                shape = shape.rotate(ORIGIN, AXES[axis], deg)
        return shape.translate(at)

    return move(body), {pid: move(box) for pid, box in keepouts.items()}
