"""Check physical frame geometry against real MuJoCo scenes without OpenGL."""

import mujoco
import numpy as np
import pytest

from asmagic.Triad import asTriad


def make_scene(*, distance=3.0, orthographic=False, maxgeom=1000, with_model=False):
    geometry = (
        '<body><freejoint/><geom type="box" size=".1 .1 .1"/></body>'
        if with_model
        else ""
    )
    model = mujoco.MjModel.from_xml_string(
        f"<mujoco><worldbody>{geometry}</worldbody></mujoco>"
    )
    model.vis.global_.orthographic = orthographic
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    camera = mujoco.MjvCamera()
    camera.lookat[:] = (0, 0, 0)
    camera.distance = distance
    camera.azimuth = 90
    camera.elevation = 0
    camera.orthographic = orthographic
    scene = mujoco.MjvScene(model, maxgeom=maxgeom)
    mujoco.mjv_updateScene(
        model, data, mujoco.MjvOption(), None, camera, mujoco.mjtCatBit.mjCAT_ALL, scene
    )
    assert bool(scene.camera[0].orthographic) == orthographic
    return model, data, camera, scene


def projected_diameter(scene, origin, radius, height):
    camera = scene.camera[0]
    frustum_height = camera.frustum_top - camera.frustum_bottom
    if camera.orthographic:
        world_height = frustum_height
    else:
        depth = np.dot(np.asarray(origin) - camera.pos, camera.forward)
        world_height = frustum_height * depth / camera.frustum_near
    return 2 * radius * height / world_height


def triangles_world(geoms):
    """Reconstruct the documented native right-triangle vertices from SDK geoms."""
    triangles = []
    for geom in geoms:
        if geom.type == mujoco.mjtGeom.mjGEOM_TRIANGLE:
            local = np.array([[0, 0, 0], [geom.size[0], 0, 0], [0, geom.size[1], 0]])
            triangles.append(local @ geom.mat.T + geom.pos)
    return np.asarray(triangles)


def axis_geoms(geoms, axis):
    return [
        g
        for g in geoms
        if np.argmax(g.rgba[:3]) == axis and g.type != mujoco.mjtGeom.mjGEOM_SPHERE
    ]


def test_logical_components_and_rgb_do_not_modify_model():
    model, data, _, scene = make_scene(with_model=True)
    original = (
        model.ngeom,
        model.geom_size.copy(),
        model.geom_pos.copy(),
        data.qpos.copy(),
    )
    start = scene.ngeom
    triad = asTriad()
    assert triad.append_to_scene(scene) == triad.geom_count
    assert scene.ngeom == start + triad.geom_count
    geoms = list(scene.geoms[start : scene.ngeom])
    assert sum(g.type == mujoco.mjtGeom.mjGEOM_SPHERE for g in geoms) == 1
    assert sum(g.type == mujoco.mjtGeom.mjGEOM_CYLINDER for g in geoms) == 3
    # Each closed cone has 24 facets, split into right triangles on side and base.
    assert sum(g.type == mujoco.mjtGeom.mjGEOM_TRIANGLE for g in geoms) == 3 * 24 * 4
    for channel in range(3):
        components = axis_geoms(geoms, channel)
        assert sum(g.type == mujoco.mjtGeom.mjGEOM_CYLINDER for g in components) == 1
        for geom in components:
            assert geom.rgba[channel] > 0.7
            assert geom.rgba[3] == 1
    assert model.ngeom == original[0]
    np.testing.assert_array_equal(model.geom_size, original[1])
    np.testing.assert_array_equal(model.geom_pos, original[2])
    np.testing.assert_array_equal(data.qpos, original[3])


@pytest.mark.parametrize("axes", ["xyz", "x", "yz", ""])
def test_selected_axes_keep_origin_and_only_their_labels(axes):
    _, _, _, scene = make_scene()
    triad = asTriad(axes=axes, name="tool")
    assert triad.append_to_scene(scene) == triad.geom_count
    assert scene.geoms[0].type == mujoco.mjtGeom.mjGEOM_SPHERE
    assert sum(
        g.type == mujoco.mjtGeom.mjGEOM_CYLINDER for g in scene.geoms[: scene.ngeom]
    ) == len(axes)
    labels = triad.label_positions(scene)
    assert [label.text for label in labels[1:]] == [
        axis.upper() for axis in "xyz" if axis in axes
    ]
    assert "tool" in labels[0].text
    assert all(not geom.label for geom in scene.geoms[: scene.ngeom])


def test_axis_commands_and_labels_are_independent():
    _, _, _, scene = make_scene()
    triad = asTriad(axes="x")
    triad.set_axis_visible("z", True)
    triad.set_axis_visible("x", False)
    assert triad.append_to_scene(scene) == triad.geom_count
    shaft = next(
        g
        for g in scene.geoms[: scene.ngeom]
        if g.type == mujoco.mjtGeom.mjGEOM_CYLINDER
    )
    np.testing.assert_allclose(shaft.mat[:, 2], [0, 0, 1], atol=1e-6)
    scene.ngeom = 0
    triad.set_axes("xyz")
    triad.set_labels(False)
    assert triad.append_to_scene(scene) == triad.geom_count
    assert not triad.label_positions(scene)


def test_draw_label_uses_both_lines_and_camera_relative_top_anchor(monkeypatch):
    _, _, _, scene = make_scene(distance=0.5)
    frame = asTriad(size=20, labels=False)
    frame.set_label("Screen 01", subtitle="World origin")
    viewport = mujoco.MjrRect(20, 40, 640, 480)
    calls = []
    monkeypatch.setattr(mujoco, "mjr_drawPixels", lambda *args: calls.append(args))
    assert frame.draw_labels(scene, viewport, None) == 1
    rgb, depth, rect, context = calls[0]
    assert depth is None and context is None
    assert rgb.shape == (rect.height * rect.width * 3,) and rgb.flags.c_contiguous
    assert rect.bottom + rect.height < viewport.bottom + viewport.height / 2
    two_lines = rect.height
    frame.set_label("Screen 01")
    assert frame.draw_labels(scene, viewport, None) == 1
    assert calls[1][2].height < two_lines


@pytest.mark.parametrize("orthographic", [False, True])
@pytest.mark.parametrize("distance", [0.5, 3.0, 15.0])
@pytest.mark.parametrize("height", [400, 1200])
@pytest.mark.parametrize("origin", [(0, 0, 0), (0.7, 1.0, 0.2)])
def test_physical_diameter_and_balanced_shafts_are_camera_independent(
    orthographic, distance, height, origin
):
    _, _, _, scene = make_scene(distance=distance, orthographic=orthographic)
    triad = asTriad(size=20, position=origin)
    triad.append_to_scene(scene, viewport_height=height)
    assert triad.world_diameter() == pytest.approx(0.020)
    assert scene.geoms[0].size[0] == pytest.approx(0.010)
    shafts = [
        g
        for g in scene.geoms[: scene.ngeom]
        if g.type == mujoco.mjtGeom.mjGEOM_CYLINDER
    ]
    assert len(shafts) == 3
    for shaft in shafts:
        assert shaft.size[0] * 2 == pytest.approx(0.0072)  # 0.36D, in meters.
        assert shaft.size[2] * 2 == pytest.approx(0.064, rel=1e-4)  # 3.2D.


def test_cones_have_equal_height_and_base_diameter_in_actual_sdk_geometry():
    _, _, _, scene = make_scene()
    diameter = 0.020
    triad = asTriad(size=20)
    triad.append_to_scene(scene)
    for axis in range(3):
        components = axis_geoms(scene.geoms[1 : scene.ngeom], axis)
        points = triangles_world(components).reshape(-1, 3)
        axial = points[:, axis]
        radial = np.linalg.norm(np.delete(points, axis, axis=1), axis=1)
        assert axial.min() == pytest.approx(diameter * 3.2, abs=1e-7)
        assert axial.max() == pytest.approx(diameter * 4, abs=1e-7)
        assert np.ptp(axial) == pytest.approx(2 * radial.max(), rel=2e-5)
        assert radial.max() == pytest.approx(diameter * 0.4, abs=1e-7)
    for geom in scene.geoms[1 : scene.ngeom]:
        np.testing.assert_allclose(geom.mat.T @ geom.mat, np.eye(3), atol=1e-6)
        assert np.linalg.det(geom.mat) == pytest.approx(1, abs=1e-6)


def test_native_triangle_winding_faces_outward_on_cone_sides_and_base():
    _, _, _, scene = make_scene()
    frame = asTriad(size=20, axes="z")
    frame.append_to_scene(scene)
    triangles = triangles_world(scene.geoms[: scene.ngeom])
    normals = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    lengths = np.linalg.norm(normals, axis=1)
    assert np.all(lengths > 0)
    normals /= lengths[:, None]
    centers = triangles.mean(axis=1)
    base = np.isclose(centers[:, 2], 0.064, atol=1e-8, rtol=0)
    assert base.sum() == 48
    np.testing.assert_allclose(normals[base], np.tile([0, 0, -1], (48, 1)), atol=1e-6)
    side = ~base
    assert side.sum() == 48
    assert np.all(normals[side, 2] > 0)
    assert np.all(np.sum(normals[side, :2] * centers[side, :2], axis=1) > 0)


def test_physical_size_projects_smaller_with_distance_and_larger_with_resolution():
    triad = asTriad(size=20)
    pixels = []
    for distance in [1, 2]:
        _, _, _, scene = make_scene(distance=distance)
        triad.append_to_scene(scene)
        radius = scene.geoms[0].size[0]
        assert radius == pytest.approx(0.010)
        pixels.append(projected_diameter(scene, triad.position, radius, 800))
    assert pixels[1] == pytest.approx(pixels[0] / 2)
    assert projected_diameter(scene, triad.position, radius, 1600) == pytest.approx(
        pixels[1] * 2
    )


def test_scene_display_scaling_does_not_change_model_space_dimensions():
    _, _, _, scene = make_scene()
    triad = asTriad(size=20)
    triad.append_to_scene(scene)
    sizes = np.array([g.size.copy() for g in scene.geoms[: scene.ngeom]])
    scene.ngeom = 0
    scene.enabletransform = True
    scene.scale = 3
    scene.rotate[:] = [1, 0, 0, 0]
    scene.translate[:] = 0
    triad.append_to_scene(scene)
    np.testing.assert_allclose([g.size for g in scene.geoms[: scene.ngeom]], sizes)


def test_one_size_scales_every_geometric_dimension_and_position():
    _, _, _, scene = make_scene()
    triad = asTriad(size=10)
    triad.append_to_scene(scene)
    first_sizes = np.array([g.size.copy() for g in scene.geoms[: scene.ngeom]])
    first_positions = np.array([g.pos.copy() for g in scene.geoms[: scene.ngeom]])
    scene.ngeom = 0
    triad.set_size(25)
    triad.append_to_scene(scene)
    np.testing.assert_allclose(
        [g.size for g in scene.geoms[: scene.ngeom]],
        first_sizes * 2.5,
        rtol=2e-6,
        atol=1e-9,
    )
    np.testing.assert_allclose(
        [g.pos for g in scene.geoms[: scene.ngeom]],
        first_positions * 2.5,
        rtol=2e-6,
        atol=1e-9,
    )


def test_pose_rotates_and_translates_entire_rendered_frame():
    _, _, _, scene = make_scene()
    triad = asTriad(size=20)
    triad.append_to_scene(scene)
    original_positions = np.array([g.pos.copy() for g in scene.geoms[: scene.ngeom]])
    original_matrices = np.array([g.mat.copy() for g in scene.geoms[: scene.ngeom]])
    rotation = np.array([[0.0, -1, 0], [1, 0, 0], [0, 0, 1]])
    origin = np.array([0.2, 0.4, 0.3])
    triad.set_pose(origin, rotation)
    scene.ngeom = 0
    triad.append_to_scene(scene)
    np.testing.assert_allclose(
        [g.pos for g in scene.geoms[: scene.ngeom]],
        original_positions @ rotation.T + origin,
        atol=1e-6,
    )
    # The origin sphere is rotationally symmetric; axis parts preserve proper rotations.
    for geom, before in zip(scene.geoms[1 : scene.ngeom], original_matrices[1:]):
        np.testing.assert_allclose(geom.mat, rotation @ before, atol=1e-6)


def test_capacity_failure_does_not_partially_append():
    triad = asTriad()
    _, _, _, scene = make_scene(maxgeom=triad.geom_count - 1)
    before = scene.ngeom
    with pytest.raises((ValueError, RuntimeError)):
        triad.append_to_scene(scene)
    assert scene.ngeom == before


def test_hidden_axes_release_scene_capacity():
    triad = asTriad(axes="xz")
    _, _, _, scene = make_scene(maxgeom=triad.geom_count)
    assert triad.append_to_scene(scene) == scene.maxgeom
    scene.ngeom = 0
    triad.set_axes("xyz")
    with pytest.raises(ValueError):
        triad.append_to_scene(scene)
    assert scene.ngeom == 0


def test_anchor_behind_camera_keeps_geometry_for_renderer_clipping_but_hides_labels():
    _, _, _, scene = make_scene(distance=3)
    triad = asTriad(position=(0, -4, 0))
    assert triad.append_to_scene(scene) == triad.geom_count
    assert not triad.label_positions(scene)


def test_physical_geometry_can_be_added_to_camera_free_viewer_user_scene():
    model = mujoco.MjModel.from_xml_string("<mujoco/>")
    triad = asTriad(size=20, position=(0.1, 0.2, 0.3))
    scene = mujoco.MjvScene(model, maxgeom=triad.geom_count)
    assert triad.append_to_scene(scene) == triad.geom_count
    np.testing.assert_allclose(scene.geoms[0].pos, [0.1, 0.2, 0.3])
    assert scene.geoms[0].size[0] == pytest.approx(0.01)


@pytest.mark.parametrize(
    "size", [0, -1, float("inf"), float("nan"), np.bool_(True), 10**1000]
)
def test_invalid_size_is_rejected(size):
    with pytest.raises((ValueError, TypeError)):
        asTriad(size=size)


@pytest.mark.parametrize("axes", ["q", "xyq"])
def test_unknown_axes_are_rejected(axes):
    with pytest.raises(ValueError):
        asTriad(axes=axes)


@pytest.mark.parametrize(
    "rotation", [np.zeros((3, 3)), np.diag([1.0, 1, -1]), np.eye(2)]
)
def test_invalid_rotations_are_rejected(rotation):
    with pytest.raises(ValueError):
        asTriad(rotation=rotation)
