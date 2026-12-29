"""Puts the layers together into one mesh, described with plain arrays."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import layers
from .channels import paint
from .settings import Settings
from .surface import NORMAL, POSITION, PUSH, UV, PointIndex, Surface

BASE, SHELL, SHARDS = range(3)  # also the material slots
LAYER_NAMES = ("Base", "Shell", "Shards")


@dataclass
class MeshData:
    """One list item per face. Normals, UVs and colours have one row per corner."""

    vertices: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    layer: list = field(default_factory=list)
    normals: list = field(default_factory=list)
    uvs: list = field(default_factory=list)
    colours: list = field(default_factory=list)


def build(surface: Surface, settings: Settings) -> MeshData:
    problems = settings.problems()
    if problems:
        raise ValueError("; ".join(problems))
    if not surface.faces:
        raise ValueError("The mesh has no faces")

    # One generator per layer, so changing one layer leaves the others as they were.
    rng = [np.random.default_rng([settings.seed, layer]) for layer in (BASE, SHELL, SHARDS)]
    mesh = MeshData()
    pieces = layers.base(surface.faces, settings.triangle_size)
    _add(mesh, BASE, pieces, 0, surface, settings, rng[BASE])
    if settings.use_shards:
        pieces = layers.shards(surface.faces, settings.shard_size, rng[SHARDS])
        _add(mesh, SHARDS, pieces, settings.shard_offset, surface, settings, rng[SHARDS])
    if settings.use_shell:
        pieces = layers.shell(surface.faces, settings.shell_sides_only)
        _add(mesh, SHELL, pieces, settings.shell_offset, surface, settings, rng[SHELL])
    return mesh


def _add(mesh, layer, pieces, offset, surface, settings, rng) -> None:
    """Paint the pieces, push them out and add them to the mesh.

    Painting comes first, so distances are measured on the original surface. Layers never
    share vertices with each other.
    """
    index = PointIndex()
    first = len(mesh.vertices)
    for piece in pieces:
        for corners, colours in paint(
            piece, rng.random(), surface.hard_corners, settings.corner_radius
        ):
            ids = [index.add(point) for point in corners[:, POSITION] + corners[:, PUSH] * offset]
            if len(set(ids)) < len(ids):
                continue  # thinner than the weld distance
            normals = corners[:, NORMAL]
            mesh.faces.append([first + i for i in ids])
            mesh.layer.append(layer)
            mesh.normals.append(normals / np.linalg.norm(normals, axis=1, keepdims=True))
            mesh.uvs.append(corners[:, UV])
            mesh.colours.append(colours)
    mesh.vertices.extend(index.points)
