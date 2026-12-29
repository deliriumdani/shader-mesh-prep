"""The mesh work on its own, without Blender."""

from collections import Counter

import numpy as np
import pytest

from shader_mesh_prep.core import layers, surface
from shader_mesh_prep.core.build import BASE, SHARDS, SHELL, build
from shader_mesh_prep.core.settings import Settings
from shader_mesh_prep.core.surface import POSITION, area_vector


def read(points, polygons, angle=30):
    points = np.array(points, dtype=float)
    normals = []
    for polygon in polygons:
        normal = area_vector(points[polygon])
        normals.append(np.tile(normal / np.linalg.norm(normal), (len(polygon), 1)))
    uvs = [points[polygon][:, :2] for polygon in polygons]
    return surface.read(points, polygons, normals, uvs, angle)


def box(x=2.0, y=2.0, z=2.0):
    points = [(a * x, b * y, c * z) for c in (0, 1) for b in (0, 1) for a in (0, 1)]
    polygons = [[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]]
    return points, polygons


def cylinder(sides=24, radius=1.0, height=2.0):
    angles = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    points = [(radius * np.cos(a), radius * np.sin(a), z) for z in (0, height) for a in angles]
    walls = [[i, (i + 1) % sides, (i + 1) % sides + sides, i + sides] for i in range(sides)]
    return points, [*walls, list(range(sides))[::-1], list(range(sides, 2 * sides))]


SHAPES = {"box": box(), "slab": box(4, 1, 0.3), "cylinder": cylinder()}


@pytest.fixture(params=SHAPES)
def shape(request):
    return read(*SHAPES[request.param])


def area(polygons):
    return sum(np.linalg.norm(area_vector(np.asarray(p))) for p in polygons)


def layer_faces(mesh, layer):
    return [i for i, value in enumerate(mesh.layer) if value == layer]


@pytest.mark.parametrize("layer", [BASE, SHELL, SHARDS])
def test_every_layer_is_closed_and_faces_outwards(shape, layer):
    mesh = build(shape, Settings())
    points = np.array(mesh.vertices)
    faces = [mesh.faces[i] for i in layer_faces(mesh, layer)]
    edges = Counter((a, b) for f in faces for a, b in zip(f, f[1:] + f[:1], strict=True))
    assert set(edges.values()) == {1}
    assert all((b, a) in edges for a, b in edges)
    volume = sum(points[f[0]] @ np.cross(points[f[i]], points[f[i + 1]]) / 6
                 for f in faces for i in range(1, len(f) - 1))
    assert volume > 0


def test_cutting_keeps_the_whole_surface(shape):
    whole = area(face.corners[:, POSITION] for face in shape.faces)
    rng = np.random.default_rng(0)
    for pieces in (layers.base(shape.faces, 0.3), layers.shards(shape.faces, 0.4, rng)):
        assert area(f.corners[:, POSITION] for p in pieces for f in p) == pytest.approx(whole)


def test_shards_hold_the_points_closest_to_their_seed(shape):
    areas = np.array([area([f.corners[:, POSITION]]) for f in shape.faces])
    seeds = layers._spread_points(shape.faces, areas, 15, np.random.default_rng(1))
    apart = np.linalg.norm(seeds[:, None] - seeds[None], axis=2)
    cells = set()
    for face in shape.faces:
        for cell, part in layers._cut_into_cells(face, seeds, apart):
            cells.add(cell)
            gaps = np.linalg.norm(part.corners[:, None, POSITION] - seeds[None], axis=2)
            assert (gaps[:, cell] <= gaps.min(axis=1) + 1e-6).all()
    assert cells == set(range(15))  # every seed is on the surface, so none is wasted


def test_base_triangles_respect_the_size(shape):
    for (face,) in layers.base(shape.faces, 0.4):
        points = face.corners[:, POSITION]
        assert np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1).max() <= 0.4 + 1e-9


def test_box_layers_are_exactly_the_offset_apart():
    mesh = build(read(*box()), Settings(shell_offset=0.05, shard_offset=0.02))
    points = np.array(mesh.vertices)
    for layer, offset in ((BASE, 0), (SHARDS, 0.02), (SHELL, 0.05)):
        used = points[sorted({v for i in layer_faces(mesh, layer) for v in mesh.faces[i]})]
        assert used.min(axis=0) == pytest.approx([-offset] * 3)
        assert used.max(axis=0) == pytest.approx([2 + offset] * 3)


def test_channels(shape):
    mesh = build(shape, Settings())
    for layer in (BASE, SHELL, SHARDS):
        colours = [mesh.colours[i] for i in layer_faces(mesh, layer)]
        together = np.vstack(colours)
        assert together.min() >= 0 and together.max() <= 1
        assert (together[:, 3] == 1).all()
        assert all((c[:, 0] == c[0, 0]).all() for c in colours)  # one random value per face
        for red in {c[0, 0] for c in colours}:
            green = together[together[:, 0] == red][:, 1]
            assert green.min() == 0 and green.max() == 1
    assert len({mesh.colours[i][0, 0] for i in layer_faces(mesh, SHELL)}) == len(
        {face.side for face in shape.faces}
    )


def test_green_is_the_distance_to_the_edge_on_a_triangle():
    points = [(0, 0, 0), (4, 0, 0), (0, 3, 0)]  # its inner circle has radius 1
    mesh = build(read(points, [[0, 1, 2]]), Settings(triangle_size=0, use_shell=False, use_shards=False))
    assert len(mesh.faces) == 3
    centre = mesh.vertices[mesh.faces[0][0]]
    assert centre == pytest.approx([1, 1, 0])
    assert mesh.colours[0][:, 1] == pytest.approx([1, 0, 0])


def test_blue_starts_at_the_corners_of_a_box():
    solid = read(*box())
    assert len(solid.hard_corners) == 8
    mesh = build(solid, Settings(corner_radius=0.5))
    for i in layer_faces(mesh, BASE):
        for vertex, colour in zip(mesh.faces[i], mesh.colours[i], strict=True):
            gap = np.linalg.norm(solid.hard_corners - mesh.vertices[vertex], axis=1).min()
            assert colour[2] == pytest.approx(min(gap / 0.5, 1), abs=1e-6)


def test_a_cylinder_has_three_sides_and_no_corners():
    solid = read(*cylinder())
    assert len({face.side for face in solid.faces}) == 3
    assert len(solid.hard_corners) == 0


def test_sides_only_leaves_top_and_bottom_out():
    assert len(layers.shell(read(*box()).faces, sides_only=True)) == 4


def test_split_vertices_are_joined():
    points, polygons = box()
    loose = [points[v] for polygon in polygons for v in polygon]
    split = [list(range(i, i + 4)) for i in range(0, 24, 4)]
    assert len(read(loose, split).hard_corners) == 8


def test_flat_and_convex():
    square = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], dtype=float)
    assert surface.is_flat_and_convex(square)
    bent = square.copy()
    bent[2, 2] = 0.3
    assert not surface.is_flat_and_convex(bent)
    arrow = square.copy()
    arrow[2] = (0.2, 0.2, 0)
    assert not surface.is_flat_and_convex(arrow)


def test_same_seed_same_result_and_layers_are_independent():
    solid = read(*box())
    first, again = build(solid, Settings()), build(solid, Settings())
    assert np.array_equal(first.vertices, again.vertices)
    without = build(solid, Settings(use_shards=False))
    shell = [first.colours[i][0, 0] for i in layer_faces(first, SHELL)]
    assert shell == [without.colours[i][0, 0] for i in layer_faces(without, SHELL)]
    assert not np.array_equal(first.vertices, build(solid, Settings(seed=1)).vertices)


def test_bad_settings_are_explained():
    with pytest.raises(ValueError, match="under the shell"):
        build(read(*box()), Settings(shard_offset=0.1))
    with pytest.raises(ValueError, match="no faces"):
        build(read([], []), Settings())
