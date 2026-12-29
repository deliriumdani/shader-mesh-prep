"""Prepare a cylinder and export it without opening Blender's window.

    pip install bpy numpy
    python examples/prepare_and_export.py output_folder
"""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import shader_mesh_prep  # noqa: E402
from shader_mesh_prep import export, scene  # noqa: E402
from shader_mesh_prep.core.settings import Settings  # noqa: E402

settings = Settings(triangle_size=0.8, shard_size=0.7, seed=3)

bpy.ops.wm.read_factory_settings(use_empty=True)
shader_mesh_prep.register()
bpy.ops.mesh.primitive_cylinder_add(vertices=32)
result = scene.prepare(bpy.context, bpy.context.object, settings)
for path in export.export(bpy.context, [result], Path(sys.argv[1]), export.GLTF):
    print(path)
