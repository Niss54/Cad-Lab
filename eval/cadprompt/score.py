"""E5's scorer: is a shape one closed solid, and how close is it to the expert's part (Chamfer distance)."""
# imports stay inside the functions: pool workers import this module before their thread caps are set

N_POINTS = 2048
POINT_SEED = 0


def one_solid(shape) -> str | None:
    """None when a CadQuery shape is exactly one closed solid with volume, else what is wrong with it."""
    solids = shape.Solids()
    if len(solids) != 1:
        return f"must be exactly one solid, got {len(solids)} solids"
    if not solids[0].isValid() or solids[0].Volume() <= 1e-9:
        return "the solid is not valid or has no volume"
    return None


def mesh_points(mesh, n: int = N_POINTS, seed: int = POINT_SEED):
    """(bbox size, n surface points) of a trimesh mesh: centered on its bbox center and scaled so the bbox diagonal is
    1, so every shape is compared whatever its units; no rotation is aligned."""
    import numpy as np
    import trimesh

    lo, hi = mesh.bounds
    size = hi - lo
    diagonal = float(np.linalg.norm(size))
    points, _ = trimesh.sample.sample_surface(mesh, n, seed=seed)
    return size.tolist(), (np.asarray(points) - (lo + hi) / 2) / diagonal


def shape_points(shape, n: int = N_POINTS, seed: int = POINT_SEED):
    """mesh_points for a CadQuery shape, meshed at a tolerance relative to its size."""
    import numpy as np
    import trimesh

    bb = shape.BoundingBox()
    diagonal = float(np.linalg.norm([bb.xlen, bb.ylen, bb.zlen]))
    verts, faces = shape.tessellate(diagonal * 1e-3, 0.1)
    mesh = trimesh.Trimesh(np.array([(v.x, v.y, v.z) for v in verts]), np.array(faces), process=False)
    size, points = mesh_points(mesh, n, seed)
    return size, points.tolist()


def chamfer(a, b) -> float:
    """Mean distance from each point of a to its nearest in b, and of b to a, averaged over the two directions."""
    from scipy.spatial import cKDTree

    return float((cKDTree(b).query(a)[0].mean() + cKDTree(a).query(b)[0].mean()) / 2)


def chamfer_meshes(a, b, n: int = N_POINTS, seed: int = POINT_SEED) -> float:
    """The Chamfer distance between two trimesh meshes, each normalized by mesh_points."""
    return chamfer(mesh_points(a, n, seed)[1], mesh_points(b, n, seed)[1])
