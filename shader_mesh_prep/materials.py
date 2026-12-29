"""Example materials, one per layer. They only read the vertex colours.

They show what each channel is for. A game would rebuild the same ideas in its own shader.
"""

from __future__ import annotations

import bpy

CHANNELS = "LayerData"


def get(layer_name: str) -> bpy.types.Material:
    """The example material for a layer. Reused if it exists, so the user's changes stay."""
    name = f"M_ShaderPrep_{layer_name}"
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
        material.use_backface_culling = True
        _BUILDERS[layer_name](_Nodes(material))
    return material


class _Nodes:
    """Short names for the few nodes that the examples need."""

    def __init__(self, material):
        self.material = material
        self.tree = material.node_tree
        self.tree.nodes.clear()
        channels = self.add("ShaderNodeVertexColor")
        channels.layer_name = CHANNELS
        split = self.add("ShaderNodeSeparateColor", channels.outputs["Color"])
        self.random, self.edge, self.corner = split.outputs

    def add(self, kind, *inputs, **settings):
        node = self.tree.nodes.new(kind)
        node.location.x = 180 * len(self.tree.nodes)
        for name, value in settings.items():
            setattr(node, name, value)
        for socket, value in zip(node.inputs, inputs, strict=False):
            self.set(socket, value)
        return node

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, operation, *inputs):
        return self.add("ShaderNodeMath", *inputs, operation=operation).outputs[0]

    def line(self, width):
        """1 on the outline of each piece, fading to 0 at `width`."""
        node = self.add("ShaderNodeMapRange", self.edge, 0.0, width, 1.0, 0.0)
        return node.outputs[0]

    def pulse(self, speed):
        """0 to 1 and back. The random channel gives every piece its own timing."""
        seconds = self.add("ShaderNodeValue").outputs[0]
        seconds.driver_add("default_value").driver.expression = "frame / 24"
        phase = self.math("MULTIPLY", self.random, 6.2832)
        wave = self.math("SINE", self.math("ADD", self.math("MULTIPLY", seconds, speed), phase))
        return self.math("MULTIPLY_ADD", wave, 0.5, 0.5)

    def surface(self, node, **inputs):
        for name, value in inputs.items():
            self.set(node.inputs[name.replace("_", " ")], value)
        return node.outputs[0]

    def finish(self, shader):
        self.add("ShaderNodeOutputMaterial", shader)


def _base(n: _Nodes):
    """Dark solid. Each triangle's outline glows in its own time, less so near the corners."""
    glow = n.math("MULTIPLY", n.math("MULTIPLY", n.line(0.12), n.pulse(2.0)), n.corner)
    n.finish(
        n.surface(
            n.add("ShaderNodeBsdfPrincipled"),
            Base_Color=(0.02, 0.03, 0.05, 1),
            Roughness=0.4,
            Emission_Color=(0.1, 0.6, 1.0, 1),
            Emission_Strength=n.math("MULTIPLY", glow, 4.0),
        )
    )


def _shell(n: _Nodes):
    """Invisible except for a line around each side of the mesh."""
    emission = n.add("ShaderNodeEmission", (0.8, 0.95, 1.0, 1), 3.0).outputs[0]
    clear = n.add("ShaderNodeBsdfTransparent").outputs[0]
    n.finish(n.add("ShaderNodeMixShader", n.line(0.06), clear, emission).outputs[0])
    n.material.surface_render_method = "BLENDED"


def _shards(n: _Nodes):
    """Broken glass: every shard reflects a little differently, with a bright rim."""
    roughness = n.math("MULTIPLY", n.random, 0.4)
    glass = n.surface(
        n.add("ShaderNodeBsdfPrincipled"),
        Base_Color=(0.5, 0.8, 1.0, 1),
        Metallic=0.6,
        Roughness=roughness,
        Emission_Color=(0.3, 0.8, 1.0, 1),
        Emission_Strength=n.math("MULTIPLY", n.line(0.1), 0.5),
    )
    clear = n.add("ShaderNodeBsdfTransparent").outputs[0]
    # Between 10% and 40% visible, and more on the rim.
    amount = n.math("MULTIPLY_ADD", n.random, 0.3, 0.1)
    amount = n.math("MAXIMUM", amount, n.math("MULTIPLY", n.line(0.1), 0.6))
    n.finish(n.add("ShaderNodeMixShader", amount, clear, glass).outputs[0])
    n.material.surface_render_method = "BLENDED"


_BUILDERS = {"Base": _base, "Shell": _shell, "Shards": _shards}
