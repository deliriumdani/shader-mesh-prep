"""The add-on running inside Blender (the `bpy` module)."""

import math

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")

import shader_mesh_prep  # noqa: E402
from shader_mesh_prep.core.settings import Settings  # noqa: E402


@pytest.fixture(autouse=True)
def addon():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shader_mesh_prep.register()
    yield bpy.context.scene.shader_mesh_prep
    shader_mesh_prep.unregister()


def cube(**kwargs):
    bpy.ops.mesh.primitive_cube_add(**kwargs)
    return bpy.context.object


def prepare():
    assert bpy.ops.shader_mesh_prep.prepare() == {"FINISHED"}
    return bpy.context.object


def colours(mesh):
    values = np.empty(len(mesh.loops) * 4, dtype=np.float32)
    mesh.color_attributes.active_color.data.foreach_get("color", values)
    return values.reshape(-1, 4)


def world_size(obj):
    bpy.context.view_layer.update()
    points = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
    return points.max(axis=0) - points.min(axis=0)


def test_panel_defaults_match_the_core(addon):
    for name in Settings.__dataclass_fields__:  # approx because Blender stores 32-bit floats
        assert getattr(addon, name) == pytest.approx(getattr(Settings(), name))


def test_result_is_a_valid_mesh_with_three_materials():
    source = cube()
    result = prepare()
    assert result.name == "Cube_Layers"
    assert source.hide_get() and source.hide_render and not result.hide_render
    assert not result.data.validate(verbose=True)  # True would mean Blender had to fix it
    assert {p.material_index for p in result.data.polygons} == {0, 1, 2}
    assert [m.name for m in result.data.materials] == [
        "M_ShaderPrep_Base", "M_ShaderPrep_Shell", "M_ShaderPrep_Shards"
    ]
    assert max(uv.vector.length for uv in result.data.uv_layers.active.uv) > 0.5


def test_preparing_the_result_again_updates_it(addon):
    cube()
    first = prepare()
    before = (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials))
    faces = len(first.data.polygons)
    addon.triangle_size = 0.2
    again = prepare()  # the result is selected, the original is hidden
    assert again == first and len(again.data.polygons) > faces
    assert (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials)) == before


def test_modifiers_count_even_when_the_original_is_hidden():
    source = cube()
    source.modifiers.new("Array", "ARRAY").count = 3
    assert world_size(prepare())[0] == pytest.approx(6.04, abs=1e-4)
    assert world_size(prepare())[0] == pytest.approx(6.04, abs=1e-4)


@pytest.mark.parametrize("scale", [(1, 2, 0.5), (-1, 1, 1)])
def test_offset_ignores_scale_and_mirrored_pieces_face_outwards(scale):
    source = cube(location=(3, 1, 2))
    source.scale = scale
    result = prepare()
    assert world_size(result) == pytest.approx([2 * abs(s) + 0.04 for s in scale], abs=1e-4)
    for polygon in result.data.polygons:
        assert polygon.normal.dot(polygon.center) > 0
        for loop in polygon.loop_indices:
            assert result.data.corner_normals[loop].vector.dot(polygon.normal) > 0.99


def test_smooth_shading_is_kept():
    bpy.ops.mesh.primitive_cylinder_add(vertices=32)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(30))
    mesh = prepare().data
    checked = 0
    for polygon in mesh.polygons:
        if abs(polygon.normal.z) > 0.5:
            continue
        for loop in polygon.loop_indices:
            point = mesh.vertices[mesh.loops[loop].vertex_index].co
            outwards = point.xy.normalized()
            assert mesh.corner_normals[loop].vector.xy.dot(outwards) > 0.999
            checked += 1
    assert checked


def test_awkward_meshes():
    bpy.ops.mesh.primitive_monkey_add()
    assert not prepare().data.validate(verbose=True)
    # An L-shaped face can't be cut as it is.
    points = [(0, 0, 0), (2, 0, 0), (2, 1, 0), (1, 1, 0), (1, 2, 0), (0, 2, 0)]
    mesh = bpy.data.meshes.new("L")
    mesh.from_pydata(points, [], [range(6)])
    obj = bpy.data.objects.new("L", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    result = prepare().data
    for layer in range(3):
        area = sum(p.area for p in result.polygons if p.material_index == layer)
        assert area == pytest.approx(3, abs=1e-4)


def test_mesh_without_faces_is_reported():
    obj = bpy.data.objects.new("Empty", bpy.data.meshes.new("Empty"))
    bpy.context.collection.objects.link(obj)
    obj.select_set(True)
    assert bpy.ops.shader_mesh_prep.prepare() == {"CANCELLED"}
    assert not obj.hide_get()


def test_bad_settings_are_reported(addon):
    cube()
    addon.shard_offset = 0.1
    with pytest.raises(RuntimeError, match="under the shell"):
        bpy.ops.shader_mesh_prep.prepare()


@pytest.mark.parametrize("file_format", ["FBX", "GLTF"])
def test_export_and_import_again(tmp_path, file_format):
    cube(location=(5, 0, 0))
    result = prepare()
    want = colours(result.data)
    size = world_size(result)
    names = {o.name for o in bpy.data.objects}
    done = bpy.ops.shader_mesh_prep.export(directory=str(tmp_path), file_format=file_format)
    assert done == {"FINISHED"}
    assert {o.name for o in bpy.data.objects} == names
    (path,) = tmp_path.iterdir()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    if file_format == "FBX":
        bpy.ops.import_scene.fbx(filepath=str(path), colors_type="LINEAR")
    else:
        bpy.ops.import_scene.gltf(filepath=str(path))
    (obj,) = [o for o in bpy.data.objects if o.type == "MESH"]
    assert obj.name == "Cube_Layers"
    assert world_size(obj) == pytest.approx(size, abs=1e-4)
    assert obj.matrix_world.translation.length == pytest.approx(0, abs=1e-5)
    assert len(obj.data.materials) == 3
    got = colours(obj.data)
    # The order of the corners can change, so compare each channel's sorted values.
    # glTF stores them in 8 bits.
    for channel in range(3):
        assert np.sort(got[:, channel]) == pytest.approx(np.sort(want[:, channel]), abs=0.006)
