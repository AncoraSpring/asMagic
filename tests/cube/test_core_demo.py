"""Integration checks on manufacturing geometry, MuJoCo and editor state."""

from types import SimpleNamespace

import glfw
import mujoco
import numpy as np
import pytest
import trimesh

from asmagic.Cube import AsCube, CubeSpec
from asmagic.Cube.demo import Viewer


def _assert_same_surface(vertices, faces, expected_vertices, expected_faces, atol):
    """Match vertices spatially, then compare the actual triangle connectivity.

    Vertex and face ordering can change during STL/MuJoCo import. Spatial
    matching also avoids unstable lexicographic ordering of almost equal floats.
    """
    expected_vertices = np.asarray(expected_vertices)
    indices = []
    for chunk in np.array_split(np.asarray(vertices), max(1, len(vertices) // 128)):
        distances = np.sum((chunk[:, None, :] - expected_vertices[None, :, :]) ** 2, axis=2)
        nearest = np.argmin(distances, axis=1)
        assert np.all(distances[np.arange(len(chunk)), nearest] <= atol ** 2)
        indices.extend(nearest)
    assert len(set(indices)) == len(expected_vertices)

    def canonical_faces(values):
        values = np.sort(values, axis=1)
        return values[np.lexsort(values.T[::-1])]

    actual_faces = np.asarray(indices)[faces]
    np.testing.assert_array_equal(canonical_faces(actual_faces), canonical_faces(expected_faces))


@pytest.mark.parametrize("pairs", ((), (1,), (0, 1, 2, 3)))
def test_mujoco_preserves_original_concave_triangles_and_millimeter_scale(pairs):
    cube = AsCube(spec=CubeSpec(size=35, through_pairs=pairs, segments=32))
    model = cube.mujoco_model()
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    geom = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "calibration_cube")
    mesh = int(model.geom_dataid[geom])
    vertex_start, vertex_count = model.mesh_vertadr[mesh], model.mesh_vertnum[mesh]
    face_start, face_count = model.mesh_faceadr[mesh], model.mesh_facenum[mesh]
    vertices = model.mesh_vert[vertex_start:vertex_start + vertex_count]
    # MuJoCo recenters and rotates assets into principal axes. Restore their
    # actual world-space surface before comparing against the manufacturing mesh.
    vertices = vertices @ data.geom_xmat[geom].reshape(3, 3).T + data.geom_xpos[geom]
    faces = model.mesh_face[face_start:face_start + face_count]
    assert face_count == len(cube.mesh.faces)
    np.testing.assert_allclose(vertices.max(axis=0) - vertices.min(axis=0), (.035,) * 3, atol=4e-9)
    _assert_same_surface(vertices, faces, cube.mesh.vertices * .001, cube.mesh.faces, atol=4e-9)
    assert model.geom_contype[geom] == model.geom_conaffinity[geom] == 0


def test_print_export_is_same_surface_with_only_build_plate_translation(tmp_path):
    cube = AsCube(spec=CubeSpec(size=37, through_pairs=(0, 3), segments=32))
    path = cube.export_stl(tmp_path / "cube.stl")
    actual = trimesh.load_mesh(path)
    expected = cube.mesh.vertices + (0, 0, 18.5)
    assert actual.is_watertight
    assert len(actual.faces) == len(cube.mesh.faces)
    _assert_same_surface(actual.vertices, actual.faces, expected, cube.mesh.faces, atol=4e-6)


def test_public_mesh_edits_cannot_diverge_preview_and_print_spec():
    cube = AsCube(size=40, segments=32)
    editable = cube.mesh
    editable.apply_scale(2)
    np.testing.assert_allclose(cube.mesh.extents, (40, 40, 40))
    with pytest.raises(AttributeError):
        cube.spec = CubeSpec(size=80)


@pytest.mark.parametrize("kwargs", (
    {"size": 32, "spec": CubeSpec(segments=32)},
    {"spec": CubeSpec(segments=32), "flat_diameter": 8},
    {"spec": "40 mm"},
))
def test_ambiguous_or_invalid_constructor_configuration_is_rejected(kwargs):
    with pytest.raises((TypeError, ValueError)):
        AsCube(**kwargs)


@pytest.fixture
def editor(tmp_path):
    viewer = Viewer(CubeSpec(segments=32), output=tmp_path / "part.stl")
    yield viewer
    viewer.widget.close()


def test_invalid_edit_retains_current_geometry_and_valid_edit_preserves_framing(editor):
    model, widget, spec = editor.model, editor.widget, editor.spec
    assert not editor.change(size=0)
    assert editor.model is model and editor.widget is widget and editor.spec is spec
    assert "positive" in editor.status
    editor.camera.lookat[:] = (.1, -.2, .3)
    editor.camera.distance, editor.camera.azimuth, editor.camera.elevation = .8, 17, -48
    assert editor.change(size=50)
    np.testing.assert_allclose(editor.cube.mesh.extents, (50, 50, 50), atol=1e-6)
    np.testing.assert_allclose(editor.camera.lookat, (.1, -.2, .3))
    assert (editor.camera.distance, editor.camera.azimuth, editor.camera.elevation) == (.8, 17, -48)


def test_diagonal_actions_are_independent_and_export_current_spec(editor):
    editor.action("pair:1")
    editor.action("pair:3")
    assert editor.spec.through_pairs == (1, 3)
    editor.action("pair:1")
    assert editor.spec.through_pairs == (3,)
    assert editor.change(flat_diameter=12)
    assert editor.spec.flat_diameter == 12
    editor.action("export")
    saved = trimesh.load_mesh(editor.output)
    assert saved.volume == pytest.approx(editor.cube.mesh.volume, rel=1e-6)
    assert saved.is_watertight
    editor.action("all")
    assert editor.spec.through_pairs == (0, 1, 2, 3)
    editor.action("blind")
    assert editor.spec.through_pairs == ()


def test_numeric_input_replaces_selection_and_invalid_input_remains_editable(editor):
    editor.action("field:size")
    editor._char(None, ord("5"))
    editor._char(None, ord("0"))
    assert editor.edit_text == "50"
    editor._key(None, glfw.KEY_ENTER, 0, glfw.PRESS, 0)
    assert editor.spec.size == 50 and editor.editing is None
    editor.action("field:size")
    editor._char(None, ord("0"))
    editor._key(None, glfw.KEY_ENTER, 0, glfw.PRESS, 0)
    assert editor.spec.size == 50 and editor.editing == "size"
    editor._key(None, glfw.KEY_ESCAPE, 0, glfw.PRESS, 0)
    assert editor.editing is None


def test_advanced_fields_update_geometry_and_keep_values_when_corner_cuts_are_disabled(editor):
    assert not editor.advanced_open
    assert editor.spec.corner_cuts
    assert (editor.spec.flat_diameter, editor.spec.insert_diameter, editor.spec.insert_depth) == (10, 8, 6)
    editor.action("advanced")
    assert editor.advanced_open
    # Change the hardware first so a 6 mm circular flat can retain its wall.
    for field, value in (("insert_diameter", "4.2"), ("flat_diameter", "6"), ("insert_depth", "3.5")):
        editor.action(f"field:{field}")
        for char in value:
            editor._char(None, ord(char))
        editor._key(None, glfw.KEY_ENTER, 0, glfw.PRESS, 0)
        assert getattr(editor.spec, field) == float(value)
        assert editor.editing is None
    cut_volume = editor.cube.mesh.volume
    editor.action("corner_cuts")
    assert not editor.spec.corner_cuts
    assert editor.spec.through_pairs == ()
    assert editor.cube.mesh.volume > cut_volume
    assert (editor.spec.flat_diameter, editor.spec.insert_diameter, editor.spec.insert_depth) == (6, 4.2, 3.5)
    for field, _ in editor.advanced_fields:
        editor.action(f"field:{field}")
        assert editor.editing is None
    editor.action("corner_cuts")
    assert editor.spec.corner_cuts
    assert (editor.spec.flat_diameter, editor.spec.insert_diameter, editor.spec.insert_depth) == (6, 4.2, 3.5)
    editor.action("field:insert_depth")
    editor.action("advanced")
    assert not editor.advanced_open and editor.editing is None


def test_panel_only_exposes_advanced_inputs_when_expanded_and_enabled(editor, monkeypatch):
    editor.context = SimpleNamespace(charHeight=20)
    labels = []
    monkeypatch.setattr(mujoco, "mjr_rectangle", lambda *args: None)
    monkeypatch.setattr(mujoco, "mjr_label", lambda rect, font, text, *args: labels.append(text))
    editor._panel(1200, 800, 1)
    assert [button.action for button in editor.buttons] == ["field:size", "advanced", "export"]
    assert "Corner flat / mm" not in labels
    editor.action("advanced")
    editor._panel(720, 600, 1)
    assert [button.action for button in editor.buttons] == [
        "field:size", "advanced", "profile", "corner_cuts", "field:flat_diameter", "field:insert_diameter",
        "field:insert_depth", "export"
    ]
    assert editor.panel.rect.bottom >= 0
    assert all(button.rect.bottom >= 0 for button in editor.buttons)
    editor.action("corner_cuts")
    labels.clear()
    editor._panel(1200, 800, 1)
    assert [button.action for button in editor.buttons] == ["field:size", "advanced", "profile", "corner_cuts", "export"]
    assert {"Corner cuts: Off", "Corner flat / mm", "Insert OD / mm", "Insert depth / mm"} <= set(labels)


def test_retina_pointer_coordinates_use_framebuffer_and_bottom_left_origin(monkeypatch):
    monkeypatch.setattr(glfw, "get_window_size", lambda window: (1200, 800))
    monkeypatch.setattr(glfw, "get_framebuffer_size", lambda window: (2400, 1600))
    assert Viewer.framebuffer_point(None, 1100, 50) == (2200, 1500)


def test_editing_navigation_cube_preserves_loaded_simulation_state(tmp_path):
    host = tmp_path / "host.xml"
    host.write_text('''<mujoco><worldbody><body pos="0 0 1">
      <joint name="hinge" axis="0 1 0"/>
      <geom type="capsule" size=".025 .2" mass="1"/>
    </body></worldbody></mujoco>''')
    viewer = Viewer(CubeSpec(segments=32), model_path=host)
    try:
        viewer.data.qpos[:] = .37
        viewer.data.qvel[:] = -.4
        viewer.data.time = 2.5
        model, data, scene = viewer.model, viewer.data, viewer.scene
        assert viewer.change(flat_diameter=12)
        assert viewer.model is model and viewer.data is data and viewer.scene is scene
        np.testing.assert_allclose(viewer.data.qpos, (.37,))
        np.testing.assert_allclose(viewer.data.qvel, (-.4,))
        assert viewer.data.time == 2.5
    finally:
        viewer.widget.close()
