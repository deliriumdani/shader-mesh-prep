"""Shader Mesh Prep: prepares game meshes for layered shader effects.

Blender is only imported when the add-on is switched on, so `shader_mesh_prep.core` also
works, and can be tested, without it.
"""


def register() -> None:
    from . import ui

    ui.register()


def unregister() -> None:
    from . import ui

    ui.unregister()
