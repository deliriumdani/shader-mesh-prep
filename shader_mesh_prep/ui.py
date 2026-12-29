"""The panel in the 3D view's sidebar and the buttons on it."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty

from . import export, scene
from .core.settings import Settings

DEFAULTS = Settings()


def _length(name: str, field: str, high: float, tip: str, low: float = 0.0):
    return FloatProperty(
        name=name, description=tip, default=getattr(DEFAULTS, field),
        min=low, soft_max=high, subtype="DISTANCE", precision=3,
    )


def _switch(name: str, field: str, tip: str):
    return BoolProperty(name=name, description=tip, default=getattr(DEFAULTS, field))


class ShaderMeshPrepProperties(bpy.types.PropertyGroup):
    """Same names as the fields of core.settings.Settings, so they copy across."""

    hard_angle: FloatProperty(
        name="Hard Angle", default=DEFAULTS.hard_angle, min=1, max=179,
        description="In degrees. Faces that meet at a sharper angle count as separate sides",
    )
    corner_radius: _length("Corner Radius", "corner_radius", 5, "Reach of the corner gradient", 0.001)
    triangle_size: _length(
        "Triangle Size", "triangle_size", 5, "Longest edge in the base layer. 0 keeps the mesh's own"
    )

    use_shell: _switch("Shell", "use_shell", "Add a copy of the surface, pushed out")
    shell_offset: _length("Offset", "shell_offset", 0.5, "Distance from the base", 0.0001)
    shell_sides_only: _switch(
        "Sides Only", "shell_sides_only", "Leave out faces that point up or down in the piece's Z"
    )

    use_shards: _switch("Shards", "use_shards", "Add a broken copy, between the base and the shell")
    shard_offset: _length("Offset", "shard_offset", 0.5, "Distance from the base", 0.0001)
    shard_size: _length("Size", "shard_size", 5, "Rough width of one shard", 0.01)

    seed: IntProperty(name="Seed", default=DEFAULTS.seed, min=0, description="Another random result")

    def to_settings(self) -> Settings:
        return Settings(**{field.name: getattr(self, field.name) for field in fields(Settings)})


class SHADERPREP_OT_prepare(bpy.types.Operator):
    """Make a layered copy of each selected mesh, or update the copy it has"""

    bl_idname = "shader_mesh_prep.prepare"
    bl_label = "Prepare Selected"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(scene.sources(context.selected_objects))

    def execute(self, context):
        settings = context.scene.shader_mesh_prep.to_settings()
        problems = settings.problems()
        if problems:
            self.report({"ERROR"}, "; ".join(problems))
            return {"CANCELLED"}
        done = 0
        for source in scene.sources(context.selected_objects):
            try:
                context.view_layer.objects.active = scene.prepare(context, source, settings)
                done += 1
            except ValueError as error:
                self.report({"WARNING"}, f"{source.name}: {error}")
        if not done:
            return {"CANCELLED"}
        self.report({"INFO"}, f"Prepared {done} pieces")
        return {"FINISHED"}


class SHADERPREP_OT_export(bpy.types.Operator):
    """Write each selected layered piece to its own file. Files with the same name are replaced"""

    bl_idname = "shader_mesh_prep.export"
    bl_label = "Export Selected"

    directory: bpy.props.StringProperty(subtype="DIR_PATH")
    file_format: EnumProperty(
        name="Format",
        items=[(export.FBX, "FBX", "For game engines"), (export.GLTF, "glTF", "For the web, as .glb")],
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and any(map(scene.is_result, context.selected_objects))

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        folder = Path(bpy.path.abspath(self.directory))
        pieces = [obj for obj in context.selected_objects if scene.is_result(obj)]
        files = export.export(context, pieces, folder, self.file_format)
        self.report({"INFO"}, f"Exported {len(files)} files to {folder}")
        return {"FINISHED"}


class SHADERPREP_PT_main(bpy.types.Panel):
    bl_label = "Shader Mesh Prep"
    bl_idname = "SHADERPREP_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Shader Mesh Prep"

    def draw(self, context):
        props = context.scene.shader_mesh_prep
        column = self.layout.column()
        column.use_property_split = True
        for name in ("hard_angle", "corner_radius", "triangle_size", "seed"):
            column.prop(props, name)
        self._layer(column, props, "use_shell", "shell_offset", "shell_sides_only")
        self._layer(column, props, "use_shards", "shard_offset", "shard_size")

        for problem in props.to_settings().problems():
            self.layout.label(text=problem, icon="ERROR")
        self.layout.operator(SHADERPREP_OT_prepare.bl_idname, icon="MOD_SOLIDIFY")
        self.layout.operator(SHADERPREP_OT_export.bl_idname, icon="EXPORT")

    @staticmethod
    def _layer(column, props, switch, *names):
        column.separator()
        column.prop(props, switch)
        group = column.column()
        group.enabled = getattr(props, switch)
        for name in names:
            group.prop(props, name)


CLASSES = (ShaderMeshPrepProperties, SHADERPREP_OT_prepare, SHADERPREP_OT_export, SHADERPREP_PT_main)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.shader_mesh_prep = PointerProperty(type=ShaderMeshPrepProperties)


def unregister() -> None:
    del bpy.types.Scene.shader_mesh_prep
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
