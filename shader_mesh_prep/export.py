"""Writes each prepared piece to its own file, centred on its own origin."""

from __future__ import annotations

from pathlib import Path

import bpy

FBX = "FBX"
GLTF = "GLTF"


def export(context: bpy.types.Context, objects, folder: Path, file_format: str) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    return [_export_one(context, obj, folder, file_format) for obj in objects]


def _export_one(context, obj, folder: Path, file_format: str) -> Path:
    # A copy in a collection of its own: it can sit at the origin and is never hidden.
    batch = bpy.data.collections.new("Shader Mesh Prep Export")
    context.scene.collection.children.link(batch)
    # Two objects can't share a name, so the copy borrows it: it is what the engine will show.
    original_name = obj.name
    obj.name = "Shader Mesh Prep Original"
    copy = bpy.data.objects.new(original_name, obj.data)
    batch.objects.link(copy)
    context.view_layer.update()
    name = bpy.path.clean_name(original_name)
    try:
        if file_format == FBX:
            path = folder / f"{name}.fbx"
            bpy.ops.export_scene.fbx(
                filepath=str(path),
                collection=batch.name,
                object_types={"MESH"},
                mesh_smooth_type="FACE",
                colors_type="LINEAR",  # they are masks, not colours
                add_leaf_bones=False,
                bake_anim=False,
            )
        else:
            path = folder / f"{name}.glb"
            bpy.ops.export_scene.gltf(
                filepath=str(path),
                collection=batch.name,
                export_format="GLB",
                export_animations=False,
                export_vertex_color="ACTIVE",
            )
    finally:
        bpy.data.objects.remove(copy)
        obj.name = original_name
        bpy.data.collections.remove(batch)
    return path
