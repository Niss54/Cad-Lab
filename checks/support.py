"""Which device face the device rests on once device_pose has turned it: 'supported' and 'retained' both use it."""

import math

from grammar.compile import resolve_params
from grammar.exprs import eval_val
from grammar.schema import DesignTemplate
from twins.models import DeviceTwin

# the twin's own support_face stays the one it rests on while it points within this of straight down
KEEP_DEG = 30.0
NORMALS = {
    "+X": (1.0, 0.0, 0.0), "-X": (-1.0, 0.0, 0.0),
    "+Y": (0.0, 1.0, 0.0), "-Y": (0.0, -1.0, 0.0),
    "+Z": (0.0, 0.0, 1.0), "-Z": (0.0, 0.0, -1.0),
}


def _turn(v: tuple[float, float, float], axis: str, deg: float) -> tuple[float, float, float]:
    # right-handed turn around a world axis, as cq.Shape.rotate does
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    x, y, z = v
    if axis == "X":
        return x, y * c - z * s, y * s + z * c
    if axis == "Y":
        return x * c + z * s, y, -x * s + z * c
    return x * c - y * s, x * s + y * c, z


def posed_normals(turns: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    """Each twin face's outward normal after the pose: world X first, then Y, then Z, like place_twin."""
    out = {}
    for face, n in NORMALS.items():
        for axis, deg in zip("XYZ", turns):
            if deg:
                n = _turn(n, axis, deg)
        out[face] = n
    return out


def resting_face(declared: str, turns: tuple[float, float, float]) -> tuple[str, str]:
    """(the face it rests on, a note when that isn't the declared one) for these device_pose turns."""
    down = {face: -n[2] for face, n in posed_normals(turns).items()}
    if down[declared] >= math.cos(math.radians(KEEP_DEG)) - 1e-9:
        return declared, ""
    # the face that points most nearly straight down; ties go to the first in NORMALS
    face = max(down, key=down.get)
    turned = math.degrees(math.acos(max(-1.0, min(1.0, down[declared]))))
    return face, f"support face: {face} (device turned {turned:.0f} deg)"


def support_face(template: DesignTemplate, params: dict[str, float], twin: DeviceTwin, clearance: float) -> tuple[str, str]:
    """resting_face for a design: its device_pose turns, evaluated at these params."""
    values = resolve_params(template, params)
    dev = twin.bbox_mm()
    turns = tuple(eval_val(v, values, dev, clearance) for v in template.device_pose.rotate_deg)
    return resting_face(twin.support_face, turns)
