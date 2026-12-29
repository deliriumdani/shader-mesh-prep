"""Reads Blender objects, runs the core on them and writes the result back."""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Matrix

from . import materials
from .core import surface
from .core.build import LAYER_NAMES, MeshData, build
from .core.settings import Settings

COLLECTION = "Shader Mesh Prep"
SOURCE_KEY = "shader_mesh_prep_source"  # on each result, points to the object it was made from


def is_result(obj: bpy.types.Object) -> bool:
    return SOURCE_KEY in obj


def sources(objects) -> list[bpy.types.Object]:
    """The meshes to prepare. Selecting a result means its original."""
    found = []
    for obj in objects:
        source = obj[SOURCE_KEY] if is_result(obj) else obj
        if source and source.type == "MESH" and source not in found:
            found.append(source)
    return found


def prepare(context: bpy.types.Context, source: bpy.types.Object, settings: Settings):
    """Make or update the layered copy of an object. The original is only hidden."""
    # Blender doesn't evaluate the modifiers of hidden objects.
    source.hide_set(False)
    context.view_layer.update()
    data = build(_read(context, source, settings.hard_angle), settings)

    result = next((obj for obj in context.scene.objects if obj.get(SOURCE_KEY) == source), None)
    mesh = _to_mesh(f"{source.name}_Layers", data)
    if result is None:
        result = bpy.data.objects.new(mesh.name, mesh)
        result[SOURCE_KEY] = source
        _collection(context.scene).objects.link(result)
    else:
        old, result.data = result.data, mesh
        if old.users == 0:
            bpy.data.meshes.remove(old)

    location, rotation, _ = source.matrix_world.decompose()
    result.matrix_world = Matrix.LocRotScale(location, rotation, None)
    result.select_set(True)
    # In renders too, where it would flicker through the base layer.
    source.hide_set(True)
    source.hide_render = True
    return result


def _read(context, source, hard_angle) -> surface.Surface:
    evaluated = source.evaluated_get(context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        # Offsets are in metres, so the object's scale goes into the mesh.
        location, rotation, _ = source.matrix_world.decompose()
        to_metres = Matrix.LocRotScale(location, rotation, None).inverted() @ source.matrix_world
        mirrored = to_metres.determinant() < 0

        points = np.array([to_metres @ vertex.co for vertex in mesh.vertices]).reshape(-1, 3)
        turn_normal = to_metres.to_3x3().inverted_safe().transposed()
        corner_normals = np.array(
            [(turn_normal @ normal.vector).normalized() for normal in mesh.corner_normals]
        ).reshape(-1, 3)
        uv_layer = mesh.uv_layers.active
        corner_uvs = np.zeros((len(mesh.loops), 2))
        if uv_layer:
            uv_layer.uv.foreach_get("vector", corner_uvs.ravel())
        vertex_of = [loop.vertex_index for loop in mesh.loops]

        loops = _flat_convex_polygons(mesh, points)
        if mirrored:
            loops = [polygon[::-1] for polygon in loops]
        return surface.read(
            points,
            [[vertex_of[i] for i in polygon] for polygon in loops],
            [corner_normals[polygon] for polygon in loops],
            [corner_uvs[polygon] for polygon in loops],
            hard_angle,
        )
    finally:
        evaluated.to_mesh_clear()


def _flat_convex_polygons(mesh, points) -> list[list[int]]:
    """The mesh's polygons as loop numbers, split into triangles only where needed."""
    whole = {
        polygon.index: list(polygon.loop_indices)
        for polygon in mesh.polygons
        if surface.is_flat_and_convex(points[list(polygon.vertices)])
    }
    mesh.calc_loop_triangles()
    split = [list(t.loops) for t in mesh.loop_triangles if t.polygon_index not in whole]
    return list(whole.values()) + split


def _to_mesh(name: str, data: MeshData) -> bpy.types.Mesh:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(data.vertices, [], data.faces)
    mesh.polygons.foreach_set("material_index", data.layer)
    for layer_name in LAYER_NAMES:
        mesh.materials.append(materials.get(layer_name))

    uvs = np.concatenate(data.uvs).astype(np.float32)
    mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", uvs.ravel())
    # Float, because Blender's byte colours are sRGB and would bend the gradients.
    colours = np.concatenate(data.colours).astype(np.float32)
    channels = mesh.color_attributes.new(materials.CHANNELS, "FLOAT_COLOR", "CORNER")
    channels.data.foreach_set("color", colours.ravel())
    mesh.color_attributes.active_color = channels
    # The source's shading, or every small triangle on a curve would look flat.
    mesh.normals_split_custom_set(np.concatenate(data.normals).tolist())
    return mesh


def _collection(scene) -> bpy.types.Collection:
    for child in scene.collection.children_recursive:
        if child.name.split(".")[0] == COLLECTION:
            return child
    collection = bpy.data.collections.new(COLLECTION)
    scene.collection.children.link(collection)
    return collection
