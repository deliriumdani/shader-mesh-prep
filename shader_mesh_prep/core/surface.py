"""Reads a mesh into faces that can be cut and pushed out without losing their data.

A face is an array with one row per corner. Each row holds everything the corner carries:
position, normal, UV and the direction it moves in when a layer is pushed out. Cutting an
edge is then a single interpolation between two rows.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import product

import numpy as np

POSITION = slice(0, 3)
NORMAL = slice(3, 6)
UV = slice(6, 8)
PUSH = slice(8, 11)

WELD_DISTANCE = 1e-5
MIN_AREA = 1e-10
# Vertices on very sharp spikes would otherwise shoot far away when pushed out.
MAX_PUSH = 3.0


@dataclass(frozen=True)
class Face:
    corners: np.ndarray  # one row per corner, see above
    # soft[i] is the edge from corner i to the next one. The surface carries on smoothly across
    # a soft edge. Every other edge is part of an outline.
    soft: tuple[bool, ...]
    side: int = 0  # faces joined by soft edges are on the same side of the mesh


@dataclass(frozen=True)
class Surface:
    faces: list[Face]
    hard_corners: np.ndarray  # positions where three or more hard edges meet


class PointIndex:
    """Gives the same number to points closer than WELD_DISTANCE."""

    def __init__(self):
        self.points: list[np.ndarray] = []
        self._cells: dict[tuple, int] = {}

    def add(self, point) -> int:
        cell = tuple(int(value) for value in np.floor(np.asarray(point) / WELD_DISTANCE))
        found = self._cells.get(cell)
        if found is not None:
            return found
        for step in product((-1, 0, 1), repeat=3):
            near = self._cells.get(tuple(c + s for c, s in zip(cell, step, strict=True)))
            if near is not None and np.linalg.norm(self.points[near] - point) < WELD_DISTANCE:
                return near
        self._cells[cell] = len(self.points)
        self.points.append(np.array(point, dtype=float))
        return self._cells[cell]


def following(rows: np.ndarray) -> np.ndarray:
    """The row after each one, going back to the first at the end."""
    return np.concatenate((rows[1:], rows[:1]))


def area_vector(points: np.ndarray) -> np.ndarray:
    """Points along the face's normal, and is as long as the face's area."""
    # Written out because it runs for every cut, and np.cross is slow on small arrays.
    (x, y, z), (next_x, next_y, next_z) = points.T, following(points).T
    return np.array([y @ next_z - z @ next_y, z @ next_x - x @ next_z, x @ next_y - y @ next_x]) / 2


def middle(corners: np.ndarray) -> np.ndarray:
    points = corners[:, POSITION]
    if len(points) == 3:
        # The incentre is equally far from the three edges, so lines drawn from green have the
        # same width on all of them.
        weights = np.linalg.norm(following(points) - np.roll(points, 1, axis=0), axis=1)
        return weights @ corners / weights.sum()
    triangles = [corners[[0, i, i + 1]] for i in range(1, len(corners) - 1)]
    areas = np.array([np.linalg.norm(area_vector(t[:, POSITION])) for t in triangles])
    return areas @ np.array([t.mean(axis=0) for t in triangles]) / areas.sum()


def is_flat_and_convex(points: np.ndarray) -> bool:
    """Only faces like this can be cut by a plane into one clean part per side."""
    normal = area_vector(points)
    area = np.linalg.norm(normal)
    if area < MIN_AREA:
        return False
    normal /= area
    size = np.sqrt(area)
    if np.abs((points - points[0]) @ normal).max() > 1e-4 * size:
        return False
    edges = following(points) - points
    turns = np.cross(edges, following(edges)) @ normal
    return bool((turns >= -1e-6 * area).all())


def read(positions, polygons, normals, uvs, hard_angle: float) -> Surface:
    """Build a Surface from flat, convex polygons.

    `polygons` has vertex numbers. `normals` and `uvs` have one array per polygon, with one row
    per corner. Vertices in the same place are joined, because imported meshes are often split
    along their UV seams.
    """
    index = PointIndex()
    welded = [index.add(point) for point in positions]
    points = np.array(index.points).reshape(-1, 3)

    kept, face_normals = [], []
    for number, polygon in enumerate(polygons):
        ids = [welded[vertex] for vertex in polygon]
        # Joining vertices can leave the same one twice in a row.
        use = [i for i in range(len(ids)) if ids[i] != ids[i - 1]]
        ids = [ids[i] for i in use]
        if len(ids) < 3:
            continue
        normal = area_vector(points[ids])
        area = np.linalg.norm(normal)
        if area < MIN_AREA:
            continue
        kept.append((ids, np.asarray(normals[number])[use], np.asarray(uvs[number])[use]))
        face_normals.append(normal / area)

    soft_edges, hard_edges = _sort_edges([ids for ids, _, _ in kept], face_normals, hard_angle)
    sides = _sides([ids for ids, _, _ in kept], soft_edges)
    push = _push_directions(points, [ids for ids, _, _ in kept], face_normals)

    faces = []
    for (ids, corner_normals, corner_uvs), side in zip(kept, sides, strict=True):
        corners = np.hstack([points[ids], corner_normals, corner_uvs, push[ids]])
        faces.append(Face(corners, tuple(edge in soft_edges for edge in _edges(ids)), side))

    hard_count = np.zeros(len(points), dtype=int)
    for edge in hard_edges:
        hard_count[list(edge)] += 1
    return Surface(faces, points[hard_count >= 3])


def _edges(ids) -> list[frozenset]:
    return [frozenset((a, b)) for a, b in zip(ids, ids[1:] + ids[:1], strict=True)]


def _sort_edges(polygons, face_normals, hard_angle):
    """Split the edges into soft and hard. Open edges count as hard."""
    users = defaultdict(list)
    for number, ids in enumerate(polygons):
        for edge in _edges(ids):
            users[edge].append(number)

    limit = np.cos(np.radians(hard_angle))
    soft = {
        edge
        for edge, faces in users.items()
        if len(faces) == 2 and face_normals[faces[0]] @ face_normals[faces[1]] >= limit
    }
    return soft, users.keys() - soft


def _sides(polygons, soft_edges) -> list[int]:
    """Number the groups of faces that can be reached across soft edges."""
    neighbours = defaultdict(list)
    for number, ids in enumerate(polygons):
        for edge in _edges(ids):
            if edge in soft_edges:
                neighbours[edge].append(number)

    sides = [-1] * len(polygons)
    count = 0
    for start in range(len(polygons)):
        if sides[start] >= 0:
            continue
        sides[start] = count
        pending = [start]
        while pending:
            for edge in _edges(polygons[pending.pop()]):
                for other in neighbours.get(edge, ()):
                    if sides[other] < 0:
                        sides[other] = count
                        pending.append(other)
        count += 1
    return sides


def _push_directions(points, polygons, face_normals) -> np.ndarray:
    """How far each vertex moves so that the faces around it move out by one unit.

    Moving along a plain unit normal would make the layer thinner at the corners.
    """
    total = np.zeros_like(points)
    around = defaultdict(list)
    for ids, normal in zip(polygons, face_normals, strict=True):
        for i, vertex in enumerate(ids):
            before = points[ids[i - 1]] - points[vertex]
            after = points[ids[(i + 1) % len(ids)]] - points[vertex]
            cosine = before @ after / (np.linalg.norm(before) * np.linalg.norm(after))
            # Weighting by angle gives the same result however the faces are triangulated.
            weight = np.arccos(np.clip(cosine, -1, 1))
            total[vertex] += weight * normal
            around[vertex].append((weight, normal))

    push = np.zeros_like(points)
    for vertex, faces in around.items():
        length = np.linalg.norm(total[vertex])
        if length < 1e-9:
            continue  # faces back to back: there is no outside
        direction = total[vertex] / length
        weights = np.array([weight for weight, _ in faces])
        slopes = np.array([direction @ normal for _, normal in faces])
        slope = (weights @ slopes) / weights.sum()
        push[vertex] = direction * min(1 / max(slope, 1e-9), MAX_PUSH)
    return push
