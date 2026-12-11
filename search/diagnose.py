"""Exact geometry diagnoses for the recommender and deterministic fixes (all run in the pool)."""

import math
from dataclasses import dataclass
from itertools import pairwise

import cadquery as cq
import numpy as np
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.TopAbs import TopAbs_State
from pydantic import TypeAdapter

from checks.geometry import FACE_NAMES, SUPPORT_GAP_MM, TILT_TOL_DEG, TOUCH_MM3, overlap, place, tilt_deg
from checks.support import posed_normals
from grammar.compile import (
    AXES,
    ORIGIN,
    compile_template,
    output_pieces,
    place_twin,
    resolve_params,
)
from grammar.exprs import _MAX_LEN, eval_val
from grammar.patch import PatchOp, Recommendation, apply_patch
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, DeviceTwin

# first failures a seat (moving the device along Z) can help
SEAT_CHECKS = ("supported", "collision", "retained")
# the first failure a pose fix (turning the device to the asked tilt, then seating it) can help
POSE_CHECKS = ("orientation",)
# where a seated device ends up: this far above the part, inside the 0.5 mm band 'supported' measures, never in it
REST_GAP_MM = 0.05
# smaller moves aren't worth a patch
MIN_MOVE_MM = 0.1
# vertical lines cast through the device's footprint, per side
GRID = 24
_PATCH = TypeAdapter(PatchOp)


def _evaluator(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, clearance: float):
    values = resolve_params(template, params)
    dev = twin.bbox_mm()
    return lambda v: eval_val(v, values, dev, clearance)


def _to_device_frame(shape: cq.Shape, template: DesignTemplate, twin: DeviceTwin, clearance: float) -> cq.Shape:
    # undo device_pose (rotate X, then Y, then Z, then move): move back, then turn Z, Y, X the other way
    ev = _evaluator(template, {}, twin, clearance)
    rx, ry, rz = (ev(v) for v in template.device_pose.rotate_deg)
    shape = shape.translate(cq.Vector(*map(ev, template.device_pose.at)) * -1)
    for axis, deg in (("Z", rz), ("Y", ry), ("X", rx)):
        if deg:
            shape = shape.rotate(ORIGIN, AXES[axis], -deg)
    return shape


def collision_report(template: DesignTemplate, twin: DeviceTwin, clearance: float, top: int = 3) -> str:
    """Which pieces overlap the placed device, by how much, where in the device's own frame, and the nearest
    device face. A piece is an op a union joins; only material left in the part counts."""
    part = compile_template(template, {}, twin, clearance).solid
    if part is None:
        return ""
    # the same overlap the collision check measures
    total, region = overlap(part, place(template, {}, twin, clearance).body)
    if total <= TOUCH_MM3:
        return ""
    ops = {op.id: op for op in template.ops}
    ids = [op.id for op in template.ops]
    pieces: list[str] = []
    for op in template.ops:
        if op.op == "union":
            for ref in (op.a, op.b):
                if ops[ref].op != "union" and ref not in pieces:
                    pieces.append(ref)
    found = []
    for pid in pieces or [template.output]:
        sub = template.model_copy(update={"ops": template.ops[: ids.index(pid) + 1], "output": pid})
        solid = compile_template(sub, {}, twin, clearance).solid
        if solid is None:
            continue
        vol, share = overlap(solid, region)
        if vol > TOUCH_MM3:
            found.append((vol, pid, share))
    found.sort(key=lambda f: -f[0])

    size = twin.bbox_mm()
    mid = (0.0, 0.0, size[2] / 2)
    lines = []
    for vol, pid, share in found[:top]:
        bb = _to_device_frame(share, template, twin, clearance).BoundingBox()
        # how far the overlap's center sits from the device's center, in device half-sizes
        off = [(c - m) / (s / 2) for c, m, s in zip((bb.center.x, bb.center.y, bb.center.z), mid, size)]
        i = max(range(3), key=lambda j: abs(off[j]))
        if abs(off[i]) >= 0.5:
            face = f"{'+' if off[i] > 0 else '-'}{'XYZ'[i]}"
            where = f"nearest its {face} face ({FACE_NAMES[face]})"
        else:
            where = "through the device's middle"
        full = [a for a, span, s in zip("xyz", (bb.xlen, bb.ylen, bb.zlen), size) if span >= 0.95 * s]
        if full:
            where += f", across its full {' and '.join(full)}"
        # round() to an int, so a hair below zero prints as 0, not -0
        lines.append(
            f"op '{pid}' overlaps the device by {vol:,.0f} mm3 at x {round(bb.xmin)}..{round(bb.xmax)}, "
            f"y {round(bb.ymin)}..{round(bb.ymax)}, z {round(bb.zmin)}..{round(bb.zmax)} mm, {where}"
        )
    return f"collision {total:,.0f} mm3 in all; " + "; ".join(lines) if lines else f"collision {total:,.0f} mm3"


class _Column:
    """Where vertical lines are inside one shape: its faces crossed, then each gap between two crossings tested."""

    def __init__(self, shape: cq.Shape) -> None:
        self.shape = shape.wrapped
        self.inter = BRepIntCurveSurface_Inter()
        self.inside = BRepClass3d_SolidClassifier(self.shape)

    def spans(self, x: float, y: float) -> list[tuple[float, float]]:
        """(bottom, top) of each stretch of the line through (x, y) that is inside the shape, lowest first."""
        self.inter.Init(self.shape, gp_Lin(gp_Pnt(x, y, 0), gp_Dir(0, 0, 1)), 1e-7)
        zs = []
        while self.inter.More():
            zs.append(self.inter.W())
            self.inter.Next()
        zs.sort()
        # a line through an edge crosses both of its faces at the same height
        zs = [z for k, z in enumerate(zs) if k == 0 or z - zs[k - 1] > 1e-6]
        spans: list[tuple[float, float]] = []
        for lo, hi in pairwise(zs):
            self.inside.Perform(gp_Pnt(x, y, (lo + hi) / 2), 1e-7)
            if self.inside.State() != TopAbs_State.TopAbs_IN:
                continue
            if spans and spans[-1][1] == lo:
                # a face inside the shape (left by a boolean) splits a span in two; join them
                spans[-1] = (spans[-1][0], hi)
            else:
                spans.append((lo, hi))
        return spans


@dataclass
class Seat:
    # a set_pose that only changes device_pose.at's z, or None
    change: PatchOp | None
    # how far the device moves up (+) or down (-), mm; None when nothing was measured
    dz: float | None
    note: str


def _moved_z(z, dz: float, now: float):
    # an expression stays one, so it still follows the params; a number stays a number
    if isinstance(z, str):
        moved = f"{z} {'+' if dz >= 0 else '-'} {abs(dz):.2f}"
        if len(moved) <= _MAX_LEN:
            return moved
    return round(now + dz, 2)


def seat_plan(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, sheet: ConstraintSheet) -> Seat:
    """Move the device along Z so it rests on the part under its footprint: up out of the part when it is sunk
    in (by the overlap's height in each column, not the device's), down when it floats. Runs in the pool."""
    clearance = sheet.clearance_mm
    part = compile_template(template, params, twin, clearance).solid
    if part is None:
        return Seat(None, None, "the part doesn't build, so there is nothing to seat the device on")
    body, _ = place_twin(twin, template, params, clearance)
    bb = body.BoundingBox()
    # a grid of vertical lines over the device's footprint, kept off its outline
    inset_x, inset_y = max(0.05, bb.xlen * 0.01), max(0.05, bb.ylen * 0.01)
    xs = np.linspace(bb.xmin + inset_x, bb.xmax - inset_x, GRID)
    ys = np.linspace(bb.ymin + inset_y, bb.ymax - inset_y, GRID)
    device_col, part_col = _Column(body), _Column(part)
    lifts, gaps, from_above, columns = [], [], 0, 0
    for x in xs:
        for y in ys:
            device = device_col.spans(x, y)
            if not device:
                # outside the footprint
                continue
            columns += 1
            bottom, top = device[0][0], device[-1][1]
            for lo, hi in part_col.spans(x, y):
                if hi > bottom + 1e-6 and lo < top - 1e-6:
                    # part material inside the device's column: lift it off if it reaches up from below
                    # the device's middle; material hanging in from above can't be cleared by going up
                    if lo < (bottom + top) / 2:
                        lifts.append(hi - bottom)
                    else:
                        from_above += 1
                elif hi <= bottom + 1e-6:
                    gaps.append(bottom - hi)
    now_z = _evaluator(template, params, twin, clearance)(template.device_pose.at[2])
    if lifts:
        dz = max(lifts) + REST_GAP_MM
        note = f"the device sits {max(lifts):.2f} mm into the part under its footprint; move it up {dz:.2f} mm"
    elif from_above:
        return Seat(None, None, "the part overlaps the device only from above; moving it along Z can't seat it")
    elif gaps:
        dz = -(min(gaps) - REST_GAP_MM)
        note = f"the device floats {min(gaps):.2f} mm above the part under its footprint; move it down {-dz:.2f} mm"
    elif columns:
        return Seat(None, None, "no part surface under the device footprint")
    else:
        return Seat(None, None, "the device has no footprint to measure")
    if abs(dz) < MIN_MOVE_MM:
        return Seat(None, dz, f"already resting on the part (off by {dz:+.2f} mm)")
    pose = template.device_pose.model_dump(mode="json")
    pose["at"][2] = _moved_z(template.device_pose.at[2], dz, now_z)
    return Seat(_PATCH.validate_python({"action": "set_pose", "device_pose": pose}), round(dz, 2), note)


def seat_fix(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, sheet: ConstraintSheet) -> PatchOp | None:
    return seat_plan(template, params, twin, sheet).change


@dataclass
class Pose:
    # a set_pose that turns the device to the asked tilt and seats it, or None
    change: PatchOp | None
    # the tilt as the orientation check measures it, now and after the change; None when not measured
    tilt_before: float | None
    tilt_after: float | None
    note: str


def _turn_to(wanted: float, turns: tuple[float, ...], face_up: str) -> tuple[int, float] | None:
    """(axis, degrees): the one device_pose turn to change so the tilt is `wanted`, or None when neither X nor Y
    can reach it. The tilt is asin(cos rx * cos ry), so the turn about Z never matters. The smallest change wins;
    a tie goes to the turn that points the sheet's face_up more nearly up, then to X, then to leaning back."""
    target = math.sin(math.radians(wanted))
    options = []
    for axis in (0, 1):
        c = math.cos(math.radians(turns[1 - axis]))
        if abs(c) < 1e-9 or abs(target / c) > 1 + 1e-9:
            continue
        a = math.degrees(math.acos(max(-1.0, min(1.0, target / c))))
        for new in (-a, a):
            moved = abs((new - turns[axis] + 180) % 360 - 180)
            after = list(turns)
            after[axis] = new
            up = posed_normals(tuple(after))[face_up][2]
            options.append((round(moved, 6), -round(up, 6), axis, new))
    if not options:
        return None
    _, _, axis, new = min(options)
    return axis, new


def pose_plan(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, sheet: ConstraintSheet) -> Pose:
    """Turn the device to the tilt the sheet asks by changing one device_pose turn (the others kept), then seat it
    on the part as seat_plan does. Runs in the pool."""
    wanted = sheet.orientation.tilt_deg
    if wanted is None:
        return Pose(None, None, None, "the sheet asks no tilt")
    clearance = sheet.clearance_mm
    now = tilt_deg(place(template, params, twin, clearance))
    if abs(now - wanted) <= TILT_TOL_DEG:
        return Pose(None, now, now, f"the tilt is {now:.1f} deg, within {TILT_TOL_DEG:g} of the {wanted:g} asked")
    ev = _evaluator(template, params, twin, clearance)
    turns = tuple(ev(v) for v in template.device_pose.rotate_deg)
    turn = _turn_to(wanted, turns, sheet.orientation.face_up)
    if turn is None:
        return Pose(None, now, None, f"tilt {now:.1f} deg, asked {wanted:g}: one turn about X or Y can't reach it "
                                     "with the other turns kept")
    axis, new = turn
    pose = template.device_pose.model_dump(mode="json")
    pose["rotate_deg"][axis] = round(new, 2)
    turn_only = _PATCH.validate_python({"action": "set_pose", "device_pose": pose})
    said = f"tilt {now:.1f} deg, asked {wanted:g}: turn about {'XY'[axis]} from {turns[axis]:g} to {round(new, 2):g} deg"
    part = compile_template(template, params, twin, clearance).solid
    if part is None:
        return Pose(None, now, None, f"{said}, but the part doesn't build, so there is nothing to seat the device on")
    seat = seat_plan(apply_patch(template, turn_only), params, twin, sheet)
    change = seat.change or turn_only
    posed = apply_patch(template, change)
    body, _ = place_twin(twin, posed, params, clearance)
    hit, _ = overlap(part, body)
    if hit > TOUCH_MM3:
        return Pose(None, now, None, f"{said}, but the device is then {hit:,.0f} mm3 into the part and moving it "
                                     f"along Z can't clear that ({seat.note})")
    after = tilt_deg(place(posed, params, twin, clearance))
    return Pose(change, round(now, 2), round(after, 2), f"{said}; then {seat.note}")


def pose_fix(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, sheet: ConstraintSheet) -> PatchOp | None:
    return pose_plan(template, params, twin, sheet).change


@dataclass
class Bridge:
    # an insert_ops that unions a box across the gap into the output, or None
    change: PatchOp | None
    note: str


# a bridge reaches this far into each piece, and is at least this wide so it prints
BRIDGE_INTO_MM = 1.0
BRIDGE_MIN_MM = 3.0


def _free_id(taken: set[str], base: str) -> str:
    n, name = 1, base
    while name in taken:
        n += 1
        name = f"{base}_{n}"
    return name


def bridge_plan(
    template: DesignTemplate, params: dict[str, float], twin: DeviceTwin | None, sheet: ConstraintSheet
) -> Bridge:
    """For an output in separate pieces: one box across the gap between the closest two, 1 mm into each, as wide
    as the two pieces share on the other two axes (at least 3 mm), unioned into the output. Runs in the pool."""
    clearance = sheet.clearance_mm
    pieces = output_pieces(template, params, twin, clearance)
    if len(pieces) < 2:
        return Bridge(None, "the output isn't in separate pieces")
    boxes = [p.BoundingBox() for p in pieces]
    pairs = sorted((pieces[a].distance(pieces[b]), a, b) for a in range(len(pieces)) for b in range(a + 1, len(pieces)))
    gap, a, b = pairs[0]
    # the gap vector: from the nearest point on one piece to the nearest point on the other
    ext = BRepExtrema_DistShapeShape(pieces[a].wrapped, pieces[b].wrapped)
    ext.Perform()
    near = [ext.PointOnShape1(1), ext.PointOnShape2(1)]
    near = [(p.X(), p.Y(), p.Z()) for p in near]
    lo = [(boxes[a].xmin, boxes[a].ymin, boxes[a].zmin), (boxes[b].xmin, boxes[b].ymin, boxes[b].zmin)]
    hi = [(boxes[a].xmax, boxes[a].ymax, boxes[a].zmax), (boxes[b].xmax, boxes[b].ymax, boxes[b].zmax)]
    # the bridge runs along the gap vector's biggest part
    axis = max(range(3), key=lambda k: abs(near[1][k] - near[0][k]))
    across = abs(near[1][axis] - near[0][axis])
    size, center = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    for k in range(3):
        if k == axis:
            if hi[0][k] <= lo[1][k] or hi[1][k] <= lo[0][k]:
                # the pieces' boxes are apart along it: from one facing face to the other
                first, second = (0, 1) if hi[0][k] <= lo[1][k] else (1, 0)
                start, end = hi[first][k] - BRIDGE_INTO_MM, lo[second][k] + BRIDGE_INTO_MM
            else:
                # their boxes overlap (a turned or nested piece): from nearest point to nearest point
                start, end = min(near[0][k], near[1][k]) - BRIDGE_INTO_MM, max(near[0][k], near[1][k]) + BRIDGE_INTO_MM
        else:
            start, end = max(lo[0][k], lo[1][k]), min(hi[0][k], hi[1][k])
            if end - start <= 0:
                return Bridge(None, f"the closest pieces share no extent along {'XYZ'[k]}, so a straight bridge "
                                    f"along {'XYZ'[axis]} can't join them")
            if end - start < BRIDGE_MIN_MM:
                mid = (start + end) / 2
                start, end = mid - BRIDGE_MIN_MM / 2, mid + BRIDGE_MIN_MM / 2
        size[k], center[k] = round(end - start, 2), round((start + end) / 2, 2)
    box = cq.Solid.makeBox(*size, pnt=cq.Vector(*(c - s / 2 for c, s in zip(center, size))))
    if twin is not None:
        # with a device in the picture the bridge may not go through it or block a port
        placed = place(template, params, twin, clearance)
        hit, _ = overlap(box, placed.body)
        if hit > TOUCH_MM3:
            return Bridge(None, f"a bridge across the {gap:.1f} mm gap would go {hit:,.0f} mm3 into the device")
        wanted = sheet.open_ports or list(placed.keepouts)
        for pid in wanted:
            if pid in placed.keepouts and overlap(box, placed.keepouts[pid])[0] > TOUCH_MM3:
                return Bridge(None, f"a bridge across the {gap:.1f} mm gap would block port {pid}")
    taken = {op.id for op in template.ops}
    bridge_id = _free_id(taken, "bridge")
    joined_id = _free_id(taken | {bridge_id}, "bridged")
    change = _PATCH.validate_python({
        "action": "insert_ops", "after_id": template.output,
        "ops": [{"op": "box", "id": bridge_id, "size": size, "at": center, "centered": True},
                {"op": "union", "id": joined_id, "a": template.output, "b": bridge_id}],
    })
    note = (f"{len(pieces)} pieces; the closest two are {gap:.1f} mm apart ({across:.1f} along {'XYZ'[axis]}): a "
            f"{size[0]:g} x {size[1]:g} x {size[2]:g} mm box at ({center[0]:g}, {center[1]:g}, {center[2]:g}) joins them")
    return Bridge(change, note)


def bridge_fix(
    template: DesignTemplate, params: dict[str, float], twin: DeviceTwin | None, sheet: ConstraintSheet
) -> PatchOp | None:
    return bridge_plan(template, params, twin, sheet).change


def bridge_recommendation(bridge: Bridge) -> Recommendation | None:
    """A bridge as an ordinary Recommendation, so it is applied and proven exactly like Qwen's."""
    if bridge.change is None:
        return None
    return Recommendation.model_validate({
        "kind": "fix",
        "issue": f"Measured: {bridge.note}."[:200],
        "evidence": "check:valid_solid",
        "change": bridge.change,
        "expected": "one solid: the bridge joins the two closest pieces",
        "confidence": 0.8,
    })


def pose_recommendation(pose: Pose) -> Recommendation | None:
    """A pose fix as an ordinary Recommendation, so it is applied and proven exactly like Qwen's."""
    if pose.change is None:
        return None
    return Recommendation.model_validate({
        "kind": "fix",
        "issue": f"Measured: {pose.note}."[:200],
        "evidence": "check:orientation",
        "change": pose.change,
        "expected": f"tilt {pose.tilt_after:.1f} deg, and the device rests on the part",
        "confidence": 0.9,
    })


def seat_recommendation(seat: Seat, check: str) -> Recommendation | None:
    """A seat as an ordinary Recommendation, so it is applied and proven exactly like Qwen's."""
    if seat.change is None:
        return None
    return Recommendation.model_validate({
        "kind": "fix",
        "issue": f"Measured along Z: {seat.note}."[:200],
        "evidence": f"check:{check}",
        "change": seat.change,
        "expected": f"the device rests on the part, within {SUPPORT_GAP_MM:g} mm and not in it",
        "confidence": 0.9,
    })
