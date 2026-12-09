"""Check 8: how much of the surface overhangs too steeply to print without supports."""

import math

import numpy as np
import trimesh

# a face overhangs when its normal points down more than 45 degrees from vertical;
# exactly 45 degrees still prints, hence the small tolerance
DOWN_Z = -math.sqrt(0.5) - 1e-6
# faces this close to the lowest point sit on the bed and don't count
BED_TOL_MM = 0.1


def overhang_fraction(points: np.ndarray, tris: np.ndarray) -> float:
    mesh = trimesh.Trimesh(vertices=points, faces=tris, process=False)
    areas = mesh.area_faces
    total = float(areas.sum())
    if total <= 0:
        return 0.0
    zmin = points[:, 2].min()
    on_bed = (points[tris][:, :, 2] <= zmin + BED_TOL_MM).all(axis=1)
    overhang = (mesh.face_normals[:, 2] < DOWN_Z) & ~on_bed
    return float(areas[overhang].sum() / total)
