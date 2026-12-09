"""Render a design (and its device, if any) into one PNG (front, side, top, iso) for review and for Qwen's critic."""

from collections import Counter, defaultdict
from pathlib import Path

import cadquery as cq
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d import proj3d
from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection

from checks.geometry import compile_part, place, tessellate
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, DeviceTwin

PART_RGB = np.array([0.16, 0.42, 0.78])
EDGE_RGB = (0.08, 0.12, 0.2)
GHOST_RGBA = (0.55, 0.57, 0.62, 0.13)
GHOST_EDGE_RGBA = (0.35, 0.37, 0.42, 0.55)
KEEPOUT_RGB = (0.9, 0.08, 0.08)
# a key light from the front-left and above, and a weaker fill from the right, so no view goes black
KEY = np.array([-0.35, -0.6, 0.72]) / np.linalg.norm([-0.35, -0.6, 0.72])
FILL = np.array([0.7, 0.2, 0.3]) / np.linalg.norm([0.7, 0.2, 0.3])
# (label, camera elevation, camera azimuth, close-up on the part?); azimuth -90 looks from -Y toward +Y
VIEWS = (
    ("front (from -Y)", 0, -90, False),
    ("side (from +X)", 0, 0, False),
    ("top (from +Z)", 90, -90, False),
    ("iso, close-up on the part", 28, -58, True),
)


def _triangles(shape: cq.Shape, tolerance: float) -> np.ndarray:
    points, tris = tessellate(shape, tolerance, 0.3)
    return points[tris]


def _outline(tris: np.ndarray) -> list[int] | None:
    """Vertex loop around a triangulated flat face, or None if it isn't one simple loop (e.g. a hole)."""
    uses = Counter(tuple(sorted(e)) for t in tris for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])))
    neighbours = defaultdict(list)
    for a, b in (e for e, n in uses.items() if n == 1):
        neighbours[a].append(b)
        neighbours[b].append(a)
    if not neighbours or any(len(v) != 2 for v in neighbours.values()):
        return None
    start = next(iter(neighbours))
    loop, prev, cur = [start], None, start
    while True:
        nxt = neighbours[cur][0] if neighbours[cur][0] != prev else neighbours[cur][1]
        if nxt == start:
            break
        loop.append(nxt)
        prev, cur = cur, nxt
    return loop if len(loop) == len(neighbours) else None


def _ghost_polygons(shape: cq.Shape) -> list[np.ndarray]:
    # one polygon per flat face: overlapping translucent triangles leave seams that read as edges
    polygons = []
    for face in shape.Faces():
        points, tris = tessellate(face, 1.0, 0.3)
        loop = _outline(tris) if face.geomType() == "PLANE" and len(tris) > 1 else None
        polygons += [points[loop]] if loop else list(points[tris])
    return polygons


def _shaded(tri: np.ndarray) -> np.ndarray:
    # simple shading: brightness from how much each face turns toward the light
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.where(lengths > 0, lengths, 1)
    light = 0.5 + 0.42 * np.clip(normals @ KEY, 0, 1) + 0.3 * np.clip(normals @ FILL, 0, 1)
    rgb = np.clip(PART_RGB[None, :] * light[:, None] + 0.1 * light[:, None], 0, 1)
    return np.column_stack([rgb, np.ones(len(rgb))])


def _subdivide(tri: np.ndarray, max_edge: float, limit: int = 12000) -> np.ndarray:
    # matplotlib paints whole triangles back to front by their middle, so long thin ones get
    # painted in the wrong order; splitting them into smaller ones fixes most of that
    while len(tri) < limit:
        longest = np.linalg.norm(tri[:, [1, 2, 0]] - tri, axis=2).max(axis=1)
        big = longest > max_edge
        if not big.any():
            break
        a, b, c = tri[big, 0], tri[big, 1], tri[big, 2]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        quarters = [np.stack(q, axis=1) for q in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]
        tri = np.concatenate([tri[~big], *quarters])
    return tri


def _fit_zoom(ax, lo: np.ndarray, hi: np.ndarray, fill: float = 0.94) -> float:
    # project the frame's corners at zoom 1 and scale so they just fill the panel
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    xs, ys, _ = proj3d.proj_transform(corners[:, 0], corners[:, 1], corners[:, 2], ax.get_proj())
    px = ax.transData.transform(np.column_stack([xs, ys]))
    width, height = np.ptp(px[:, 0]), np.ptp(px[:, 1])
    return min(ax.bbox.width * fill / max(width, 1e-9), ax.bbox.height * fill / max(height, 1e-9))


def _bounds(shapes: list[cq.Shape]) -> tuple[np.ndarray, np.ndarray]:
    bb = cq.Compound.makeCompound(shapes).BoundingBox()
    return np.array([bb.xmin, bb.ymin, bb.zmin]), np.array([bb.xmax, bb.ymax, bb.zmax])


def _clip(shape: cq.Shape, lo: np.ndarray, hi: np.ndarray) -> cq.Shape | None:
    # cut a shape down to the close-up's frame, so the ghost doesn't spill over the other views
    frame = cq.Solid.makeBox(*(hi - lo), pnt=cq.Vector(*lo))
    inside = shape.intersect(frame)
    return inside if inside.Solids() else None


def _ghost(
    body: cq.Shape, keepouts: list[cq.Solid], lo: np.ndarray, hi: np.ndarray, clip: bool
) -> tuple[list[np.ndarray], list, list]:
    """Device faces, device edges and keep-out edges, cut to the frame when clip is set."""
    if clip:
        body = _clip(body, lo, hi)
        keepouts = [k for k in (_clip(k, lo, hi) for k in keepouts) if k is not None]
    keepout_edges = [seg for box in keepouts for seg in _edge_segments(box)]
    if body is None:
        return [], [], keepout_edges
    return _ghost_polygons(body), _edge_segments(body), keepout_edges


def _edge_segments(shape: cq.Shape) -> list[list[tuple[float, float, float]]]:
    segments = []
    for edge in shape.Edges():
        # straight edges need two points, curves get a dozen
        ts = (0.0, 1.0) if edge.geomType() == "LINE" else np.linspace(0, 1, 13)
        pts = [edge.positionAt(t).toTuple() for t in ts]
        segments += [[pts[i], pts[i + 1]] for i in range(len(pts) - 1)]
    return segments


def render_views(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin | None,
    sheet: ConstraintSheet,
    path: str | Path,
    size: int = 1024,
) -> Path:
    part, error = compile_part(template, params, twin, sheet)
    if part is None:
        raise ValueError(error)
    # a part that fits no device is drawn alone: no ghost, no keep-outs
    placed = place(template, params, twin, sheet.clearance_mm) if twin is not None else None

    keepouts = list(placed.keepouts.values()) if placed is not None else []
    # the full scene, and a close-up frame around the part with some room for the device's edge
    scene = _bounds([part, placed.body, *keepouts] if placed is not None else [part])
    plo, phi = _bounds([part])
    room = max(10.0, 0.3 * float((phi - plo).max()))

    part_tri = _subdivide(_triangles(part, 0.3), max_edge=0.06 * float((phi - plo).max() + 2 * room))
    part_colors = _shaded(part_tri)
    part_edges = _edge_segments(part)
    frames = {False: scene, True: (plo - room, phi + room)}
    ghosts = {
        closeup: _ghost(placed.body, keepouts, *frames[closeup], clip=closeup) if placed is not None else ([], [], [])
        for closeup in frames
    }

    # Figure + Agg canvas directly, never pyplot: no global state, safe in pool workers
    fig = Figure(figsize=(size / 100, size / 100), dpi=100, facecolor="white")
    FigureCanvasAgg(fig)
    fig.subplots_adjust(left=0, right=1, bottom=0.04, top=0.97, wspace=0, hspace=0.04)
    for i, (label, elev, azim, closeup) in enumerate(VIEWS):
        ghost_tri, ghost_edges, keepout_edges = ghosts[closeup]
        lo, hi = frames[closeup]
        ax = fig.add_subplot(2, 2, i + 1, projection="3d")
        ax.set_proj_type("ortho")
        ax.view_init(elev=elev, azim=azim)
        # box aspect = the frame's real extents, so every axis has the same mm-per-pixel scale
        pad = (hi - lo).max() * 0.02
        lo, hi = lo - pad, hi + pad
        ax.set_xlim(lo[0], hi[0])
        ax.set_ylim(lo[1], hi[1])
        ax.set_zlim(lo[2], hi[2])
        ax.set_box_aspect(tuple(hi - lo))
        ax.set_box_aspect(tuple(hi - lo), zoom=_fit_zoom(ax, lo, hi))
        ax.set_axis_off()
        if ghost_tri:
            ax.add_collection3d(Poly3DCollection(ghost_tri, facecolors=GHOST_RGBA, edgecolors="none"))
            ax.add_collection3d(Line3DCollection(ghost_edges, colors=[GHOST_EDGE_RGBA], linewidths=0.7))
        # no antialiasing on the fill, or hairline seams show between the small triangles;
        # the edge lines on top keep the outline smooth
        fill = Poly3DCollection(part_tri, facecolors=part_colors, edgecolors="none", antialiased=False)
        ax.add_collection3d(fill)
        ax.add_collection3d(Line3DCollection(part_edges, colors=[EDGE_RGB], linewidths=0.6))
        if keepout_edges:
            ax.add_collection3d(Line3DCollection(keepout_edges, colors=[KEEPOUT_RGB], linewidths=1.4))
        ax.set_title(label, fontsize=11, pad=0)

    bb = part.BoundingBox()
    scene_key = f"device (grey): {twin.id} | red: port keep-outs" if twin is not None else "no device"
    fig.text(
        0.5,
        0.012,
        f"part (blue) {bb.xlen:.0f} x {bb.ylen:.0f} x {bb.zlen:.0f} mm | {scene_key} | {template.strategy}"[:150],
        ha="center",
        fontsize=10,
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=100, facecolor="white")
    return path
