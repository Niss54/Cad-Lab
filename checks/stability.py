"""Check 7: does the combined center of mass sit inside the part's floor contact?"""

from dataclasses import dataclass, field

import cadquery as cq
import numpy as np
from scipy.spatial import ConvexHull, QhullError

PLA_G_PER_CM3 = 1.24
# mesh faces this close to the lowest point count as standing on the floor
FLOOR_TOL_MM = 0.1
MARGIN_MM = 2.0


@dataclass
class Stability:
    stable: bool
    # signed distance from the center of mass to the edge of the floor contact: + inside, - outside
    margin_mm: float | None
    reason: str | None = None
    notes: list[str] = field(default_factory=list)


def _segment_distance(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    t = 0.0 if not ab.any() else float(np.clip((p - a) @ ab / (ab @ ab), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + t * ab)))


def signed_margin(point: np.ndarray, floor_xy: np.ndarray) -> float | None:
    """+ inside / - outside distance from point to the convex hull of floor_xy; None if it has no area."""
    try:
        hull = ConvexHull(floor_xy)
    except (QhullError, ValueError):
        return None
    # each row is (nx, ny, c) with n . p + c <= 0 inside and n a unit vector
    side = hull.equations[:, :2] @ point + hull.equations[:, 2]
    if (side <= 0).all():
        return float(-side.max())
    ring = floor_xy[hull.vertices]
    return -min(_segment_distance(point, ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring)))


def check_stability(
    part: cq.Shape,
    points: np.ndarray,
    tris: np.ndarray,
    device_body: cq.Shape | None,
    device_mass_g: float | None,
) -> Stability:
    # solid PLA: volume (mm3 -> cm3) x density
    part_g = part.Volume() / 1000 * PLA_G_PER_CM3
    c = part.Center()
    mass, mx, my = part_g, part_g * c.x, part_g * c.y
    notes = []
    # device_body is None for a part that fits no device: it stands on its own, with nothing to note
    if device_body is None:
        pass
    elif device_mass_g is None:
        notes.append("device mass unknown, stability uses the part only")
    else:
        d = device_body.Center()
        mass += device_mass_g
        mx += device_mass_g * d.x
        my += device_mass_g * d.y
    com = np.array([mx / mass, my / mass])

    # floor contact: every mesh triangle lying within FLOOR_TOL_MM of the part's lowest point
    zmin = points[:, 2].min()
    on_floor = (points[tris][:, :, 2] <= zmin + FLOOR_TOL_MM).all(axis=1)
    floor_xy = points[np.unique(tris[on_floor])][:, :2]
    margin = signed_margin(com, floor_xy) if len(floor_xy) >= 3 else None
    if margin is None:
        return Stability(False, None, "unstable: the part's floor contact has no area (it rests on a line or point)", notes)
    if margin >= MARGIN_MM:
        return Stability(True, margin, None, notes)
    if margin >= 0:
        where = f"only {margin:.1f} mm inside"
    else:
        where = f"{-margin:.1f} mm outside"
    reason = (
        f"unstable: center of mass at ({com[0]:.1f}, {com[1]:.1f}) is {where} the floor contact "
        f"(need {MARGIN_MM:g} mm inside)"
    )
    return Stability(False, margin, reason, notes)
