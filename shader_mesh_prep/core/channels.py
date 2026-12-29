"""Writes what the shader needs into vertex colours.

    red    a random value, the same all over a piece
    green  0 on the piece's outline, 1 at its middle
    blue   0 on the mesh's corners, 1 from `corner_radius` onwards

Alpha stays at 1. Exporters and engines often treat it as opacity.
"""

from __future__ import annotations

import numpy as np

from .surface import POSITION, Face, middle

ON_OUTLINE = 1e-6


def paint(piece: list[Face], red: float, hard_corners: np.ndarray, corner_radius: float):
    """Return [(corners, colours)] for the piece, adding vertices where green needs them."""
    outline = np.array(
        [
            (face.corners[i, POSITION], face.corners[(i + 1) % len(face.corners), POSITION])
            for face in piece
            for i, soft in enumerate(face.soft)
            if not soft
        ]
    ).reshape(-1, 2, 3)

    polygons = [polygon for face in piece for polygon in _add_vertices(face, outline)]
    green = [_distance_to_outline(polygon[:, POSITION], outline) for polygon in polygons]
    highest = max(values.max() for values in green)

    painted = []
    for polygon, values in zip(polygons, green, strict=True):
        colours = np.ones((len(polygon), 4))
        colours[:, 0] = red
        if len(outline) and highest > 0:
            colours[:, 1] = values / highest
        colours[:, 2] = _corner_gradient(polygon[:, POSITION], hard_corners, corner_radius)
        painted.append((polygon, colours))
    return painted


def _add_vertices(face: Face, outline: np.ndarray) -> list[np.ndarray]:
    """Colours are only stored on vertices. If they are all on the outline, the middle of the
    face would be black too, so it needs a vertex of its own."""
    if not len(outline):
        return [face.corners]
    count = len(face.corners)
    touches = _distance_to_outline(face.corners[:, POSITION], outline) < ON_OUTLINE
    if not touches.any():
        return [face.corners]

    ring = []
    for i in range(count):
        after = (i + 1) % count
        ring.append(face.corners[i])
        # The face across a soft edge adds this same vertex, so the two still match.
        if face.soft[i] and touches[i] and touches[after]:
            ring.append((face.corners[i] + face.corners[after]) / 2)
    if len(ring) == 3 and not touches.all():
        return [face.corners]
    centre = middle(face.corners)
    return [np.array([centre, a, b]) for a, b in zip(ring, ring[1:] + ring[:1], strict=True)]


def _corner_gradient(points, hard_corners, radius) -> np.ndarray:
    if not len(hard_corners):
        return np.ones(len(points))
    gaps = np.linalg.norm(points[:, None] - hard_corners[None], axis=2)
    return np.clip(gaps.min(axis=1) / radius, 0, 1)


def _distance_to_outline(points: np.ndarray, outline: np.ndarray) -> np.ndarray:
    if not len(outline):
        return np.zeros(len(points))
    start, along = outline[:, 0], outline[:, 1] - outline[:, 0]
    offset = points[:, None] - start[None]
    squared = np.maximum((along**2).sum(axis=1), 1e-20)
    t = np.clip((offset * along[None]).sum(axis=2) / squared, 0, 1)
    return np.linalg.norm(offset - t[..., None] * along[None], axis=2).min(axis=1)
