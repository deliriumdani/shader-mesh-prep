"""The three layers. Each one is the same surface, grouped into pieces in a different way.

    base    one piece per triangle
    shell   one piece per side of the mesh
    shards  one piece per Voronoi cell, on each side
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from .surface import MIN_AREA, POSITION, Face, area_vector, following, middle

Pieces = list[list[Face]]

MAX_SHARDS = 300
# A face counts as pointing up or down above this height of its normal (about 45 degrees).
UPRIGHT = 0.7


def base(faces: list[Face], triangle_size: float) -> Pieces:
    outline = (False, False, False)
    return [
        [Face(triangle, outline, face.side)]
        for face in faces
        for whole in _triangles(face.corners)
        for triangle in _subdivide(whole, triangle_size)
    ]


def _triangles(corners: np.ndarray) -> list[np.ndarray]:
    if len(corners) <= 4:
        return [corners[[0, i, i + 1]] for i in range(1, len(corners) - 1)]
    # From one corner, a round cap would become a fan of thin slivers.
    centre = middle(corners)
    return [np.array([centre, a, b]) for a, b in zip(corners, following(corners), strict=True)]


def _subdivide(triangle: np.ndarray, size: float) -> list[np.ndarray]:
    """Halve the longest edge until none is longer than `size`.

    Two triangles that share an edge always cut it in the same places, so no gaps open.
    """
    points = triangle[:, POSITION]
    lengths = np.linalg.norm(following(points) - points, axis=1)
    longest = int(lengths.argmax())
    if size <= 0 or lengths[longest] <= size:
        return [triangle]
    a, b, c = np.roll(triangle, -longest, axis=0)
    middle = (a + b) / 2
    return _subdivide(np.array([a, middle, c]), size) + _subdivide(np.array([middle, b, c]), size)


def shell(faces: list[Face], sides_only: bool) -> Pieces:
    if sides_only:
        faces = [face for face in faces if not _is_upright(face)]
    pieces = defaultdict(list)
    for face in faces:
        pieces[face.side].append(face)
    return list(pieces.values())


def _is_upright(face: Face) -> bool:
    normal = area_vector(face.corners[:, POSITION])
    return abs(normal[2]) > UPRIGHT * np.linalg.norm(normal)


def shards(faces: list[Face], size: float, rng: np.random.Generator) -> Pieces:
    areas = np.array([np.linalg.norm(area_vector(face.corners[:, POSITION])) for face in faces])
    count = int(np.clip(round(areas.sum() / size**2), 1, MAX_SHARDS))
    seeds = _spread_points(faces, areas, count, rng)
    apart = np.linalg.norm(seeds[:, None] - seeds[None], axis=2)

    pieces = defaultdict(list)
    for face in faces:
        for cell, part in _cut_into_cells(face, seeds, apart):
            pieces[cell, face.side].append(part)
    return list(pieces.values())


def _spread_points(faces, areas, count, rng) -> np.ndarray:
    """Random points on the surface, kept apart so the shards have similar sizes.

    Placing them on the surface, not inside the volume, means that no cell is left empty.
    """
    chances = areas / areas.sum()
    chosen = []
    for _ in range(count):
        candidates = np.array(
            [_random_point(faces[i], rng) for i in rng.choice(len(faces), size=12, p=chances)]
        )
        if chosen:
            gaps = np.linalg.norm(candidates[:, None] - np.array(chosen)[None], axis=2)
            chosen.append(candidates[gaps.min(axis=1).argmax()])
        else:
            chosen.append(candidates[0])
    return np.array(chosen)


def _random_point(face: Face, rng) -> np.ndarray:
    points = face.corners[:, POSITION]
    triangles = [points[[0, i, i + 1]] for i in range(1, len(points) - 1)]
    areas = np.array([np.linalg.norm(area_vector(triangle)) for triangle in triangles])
    a, b, c = triangles[rng.choice(len(triangles), p=areas / areas.sum())]
    u, v = rng.random(2)
    if u + v > 1:
        u, v = 1 - u, 1 - v
    return a + u * (b - a) + v * (c - a)


def _cut_into_cells(face: Face, seeds: np.ndarray, apart: np.ndarray):
    """Yield (cell, part of the face) for each cell that the face touches."""
    points = face.corners[:, POSITION]
    squared = ((points[:, None] - seeds[None]) ** 2).sum(axis=2)  # corner x seed

    for cell in range(len(seeds)):
        # How much closer each corner is to every other seed than to this one.
        closer = squared[:, [cell]] - squared
        # The face is convex, so if every corner is closer to one other seed, all of it is.
        if (closer > 0).all(axis=0).any():
            continue
        part = face
        for other in np.flatnonzero((closer >= 0).any(axis=0)):
            if other != cell:
                part = _clip(part, seeds[cell], seeds[other], apart[cell, other])
                if part is None:
                    break
        if part is not None:
            yield cell, part


def _clip(face: Face, seed: np.ndarray, other: np.ndarray, apart: float) -> Face | None:
    """Keep the part of the face that is closer to `seed` than to `other`."""
    points = face.corners[:, POSITION]
    distance = (points - (seed + other) / 2) @ (other - seed) / apart
    distance[np.abs(distance) < 1e-9] = 0

    corners, soft = [], []
    for i in range(len(points)):
        after = (i + 1) % len(points)
        here, there = distance[i], distance[after]
        if here <= 0:
            corners.append(face.corners[i])
            # Leaving from the cut itself means that this edge now runs along it.
            along_cut = here == 0 and there >= 0
            soft.append(face.soft[i] and not along_cut)
        if here * there < 0:
            t = here / (here - there)
            corners.append(face.corners[i] * (1 - t) + face.corners[after] * t)
            soft.append(face.soft[i] and here > 0)
    if len(corners) < 3:
        return None
    result = np.array(corners)
    if np.linalg.norm(area_vector(result[:, POSITION])) < MIN_AREA:
        return None
    return Face(result, tuple(soft), face.side)
