"""Camera geometry, pointer routing and actual offscreen compositing."""

import itertools

import mujoco
import numpy as np
import pytest
from asmagic.Cube.geometry import CubeSpec, build_mesh
from asmagic.Cube.widget import ViewCube, camera_direction, snap


@pytest.fixture(scope="module")
def widget():
    return ViewCube(CubeSpec(segments=32))


@pytest.fixture
def camera():
    camera = mujoco.MjvCamera()
    mujoco.mjv_defaultCamera(camera)
    camera.lookat[:] = (.4, -.2, .1)
    camera.distance = 1.7
    camera.azimuth = 135
    camera.elevation = -30
    return camera


@pytest.fixture
def viewport():
    return mujoco.MjrRect(13, 27, 1200, 800)


def test_size_keyword_uses_same_physical_mesh_as_specification():
    direct = ViewCube(size=32)
    configured = ViewCube(CubeSpec(size=32))
    assert direct.spec == configured.spec
    np.testing.assert_allclose(direct.mesh.extents, (32, 32, 32), atol=1e-6)
    np.testing.assert_array_equal(direct.mesh.vertices, configured.mesh.vertices)
    np.testing.assert_array_equal(direct.mesh.faces, configured.mesh.faces)


def test_size_keyword_rejects_conflicting_specification():
    with pytest.raises(ValueError, match="either spec or size"):
        ViewCube(CubeSpec(), size=40)
    with pytest.raises(TypeError, match="CubeSpec"):
        ViewCube(spec=object())


def test_widget_centers_the_unchanged_printable_cube(widget, camera, viewport):
    original = build_mesh(widget.spec)
    np.testing.assert_array_equal(widget.mesh.vertices, original.vertices)
    np.testing.assert_array_equal(widget.mesh.faces, original.faces)
    np.testing.assert_allclose(widget.mesh.bounds.mean(axis=0), 0, atol=1e-6)
    rect = widget.rect(viewport)
    np.testing.assert_allclose(widget.project((0, 0, 0), camera, viewport),
                               (rect.left + rect.width / 2, rect.bottom + rect.height / 2))


def test_rect_is_upper_right_and_contains_boundaries(widget, viewport):
    rect = widget.rect(viewport)
    assert rect.left + rect.width == viewport.left + viewport.width - widget.margin
    assert rect.bottom + rect.height == viewport.bottom + viewport.height - widget.margin
    assert widget.contains(rect.left, rect.bottom, viewport)
    assert not widget.contains(rect.left + rect.width, rect.bottom, viewport)
    assert not widget.contains(rect.left, rect.bottom + rect.height, viewport)


def test_tiny_viewport_keeps_widget_inside(widget):
    viewport = mujoco.MjrRect(7, 11, 20, 9)
    rect = widget.rect(viewport)
    assert rect.width == rect.height > 0
    assert viewport.left <= rect.left < rect.left + rect.width <= viewport.left + viewport.width
    assert viewport.bottom <= rect.bottom < rect.bottom + rect.height <= viewport.bottom + viewport.height


_DIRECTIONS = [v for v in itertools.product((-1, 0, 1), repeat=3) if any(v)]


@pytest.mark.parametrize("direction", _DIRECTIONS)
def test_snap_and_pick_all_26_cad_views(widget, camera, viewport, direction):
    initial_lookat, initial_distance = camera.lookat.copy(), camera.distance
    snap(camera, direction)
    expected = np.asarray(direction) / np.linalg.norm(direction)
    np.testing.assert_allclose(camera_direction(camera), expected, atol=1e-12)
    np.testing.assert_array_equal(camera.lookat, initial_lookat)
    assert camera.distance == initial_distance
    rect = widget.rect(viewport)
    # Even when the center ray looks through a screw opening, its logical
    # corner region must remain selectable.
    hit = widget.hit_test(rect.left + rect.width / 2, rect.bottom + rect.height / 2,
                          viewport, camera)
    np.testing.assert_allclose(hit, expected, atol=1e-12)


def test_camera_basis_matches_actual_mujoco_camera(widget, camera):
    mujoco.mjv_updateScene(widget.model, widget.data, widget.option, None, camera,
                           mujoco.mjtCatBit.mjCAT_ALL, widget.scene)
    gl_camera = mujoco.mjv_averageCamera(widget.scene.camera[0], widget.scene.camera[1])
    actual = np.asarray(gl_camera.pos) - camera.lookat
    actual /= np.linalg.norm(actual)
    np.testing.assert_allclose(camera_direction(camera), actual, atol=1e-6)


def test_empty_widget_space_does_not_snap(widget, camera, viewport):
    rect = widget.rect(viewport)
    x, y = rect.left + 2, rect.bottom + rect.height - 2
    before = (camera.azimuth, camera.elevation)
    assert widget.hit_test(x, y, viewport, camera) is None
    assert widget.pointer_down(x, y, camera, viewport)
    assert widget.pointer_up(x, y, camera, viewport)
    assert before == (camera.azimuth, camera.elevation)


def test_click_snaps_a_face_from_isometric_view(widget, camera, viewport):
    snap(camera, (1, -1, 1))
    x, y = widget.project((widget.spec.size / 2, 0, 0), camera, viewport)
    assert widget.pointer_down(x, y, camera, viewport)
    assert widget.pointer_up(x, y, camera, viewport)
    np.testing.assert_allclose(camera_direction(camera), (1, 0, 0), atol=1e-12)


def test_uncut_spherical_corner_remains_pickable_with_unused_flat_dimensions(camera, viewport):
    widget = ViewCube(CubeSpec(corner_cuts=False, flat_diameter=1000, segments=32))
    snap(camera, (0, -1, 0))
    x, y = widget.project((17.8, 0, 17.8), camera, viewport)
    hit = widget.hit_test(x, y, viewport, camera)
    np.testing.assert_allclose(hit, np.array((1, -1, 1)) / np.sqrt(3), atol=1e-12)


def test_drag_captures_until_release_preserves_zoom_and_pan(widget, camera, viewport):
    rect = widget.rect(viewport)
    x, y = rect.left + rect.width / 2, rect.bottom + rect.height / 2
    before = camera.lookat.copy(), camera.distance
    assert not widget.pointer_down(0, 0, camera, viewport)
    assert widget.pointer_down(x, y, camera, viewport)
    assert widget.pointer_move(x + rect.width * 1.5, y + rect.height * 2, camera, viewport)
    assert camera.azimuth != 135
    assert -90 < camera.elevation < 90
    assert widget.pointer_up(x + rect.width * 1.5, y + rect.height * 2, camera, viewport)
    assert not widget.pointer_move(x, y, camera, viewport)
    np.testing.assert_array_equal(camera.lookat, before[0])
    assert camera.distance == before[1]


@pytest.mark.parametrize("dy", [-12, 12])
def test_vertical_drag_moves_visible_front_face_with_pointer(widget, camera, viewport, dy):
    """Check the rendered motion, rather than just the sign of an angle."""
    snap(camera, (1, -1, 1))
    point = np.array((0, -widget.spec.size / 2, 0))
    start_x, start_y = widget.project(point, camera, viewport)
    framing = camera.lookat.copy(), camera.distance, camera.azimuth
    scene = mujoco.MjvScene(widget.model, maxgeom=16)

    def rendered_y():
        local_camera = mujoco.MjvCamera()
        mujoco.mjv_defaultCamera(local_camera)
        local_camera.lookat[:] = 0
        local_camera.distance = widget.spec.size * .003
        local_camera.azimuth = camera.azimuth
        local_camera.elevation = camera.elevation
        local_camera.orthographic = True
        mujoco.mjv_updateScene(widget.model, widget.data, widget.option, None,
                               local_camera, mujoco.mjtCatBit.mjCAT_ALL, scene)
        gl_camera = mujoco.mjv_averageCamera(scene.camera[0], scene.camera[1])
        # The selected front face must remain visible throughout this gesture.
        assert np.dot((0, -1, 0), -np.asarray(gl_camera.forward)) > .2
        up = np.asarray(gl_camera.up)
        up /= np.linalg.norm(up)
        y = np.dot(point * .001 - np.asarray(gl_camera.pos), up)
        return ((y - gl_camera.frustum_bottom)
                / (gl_camera.frustum_top - gl_camera.frustum_bottom))

    before = rendered_y()
    assert widget.pointer_down(start_x, start_y, camera, viewport)
    assert widget.pointer_move(start_x, start_y + dy, camera, viewport)
    after = rendered_y()
    assert (after - before) * dy > 0
    assert abs(after - before) > .005
    assert (widget.project(point, camera, viewport)[1] - start_y) * dy > 0
    assert widget.pointer_up(start_x, start_y + dy, camera, viewport)
    np.testing.assert_array_equal(camera.lookat, framing[0])
    assert camera.distance == framing[1]
    assert camera.azimuth == framing[2]


@pytest.mark.parametrize("direction", [(0, 0, 0), (float("nan"), 0, 1), (1, 2)])
def test_snap_rejects_invalid_directions(camera, direction):
    with pytest.raises(ValueError):
        snap(camera, direction)


@pytest.mark.parametrize("kwargs", [{"pixel_size": True}, {"pixel_size": 20},
                                  {"pixel_size": 100.5}, {"margin": -1}])
def test_invalid_screen_dimensions(kwargs):
    with pytest.raises(ValueError):
        ViewCube(**kwargs)


@pytest.mark.parametrize("pixel_size", [190, 412])
def test_actual_gl_composite_preserves_host_and_resizes_for_retina(pixel_size, monkeypatch):
    """Exercise separate FBOs; simply testing image arrays misses this bug."""
    width, height = 640, 512
    model = mujoco.MjModel.from_xml_string(f'''<mujoco>
      <visual><global offwidth="{width}" offheight="{height}"/></visual>
      <worldbody><geom type="box" size=".02 .02 .02"/></worldbody>
    </mujoco>''')
    try:
        gl = mujoco.GLContext(width, height)
        gl.make_current()
    except Exception as error:
        pytest.skip(f"OpenGL context unavailable: {error}")
    host = None
    widget = None
    try:
        host = mujoco.MjrContext(model, mujoco.mjtFontScale.mjFONTSCALE_100)
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, host)
        viewport = mujoco.MjrRect(0, 0, width, height)
        mujoco.mjr_rectangle(viewport, .14, .20, .28, 1)
        before = np.empty((height, width, 3), dtype=np.uint8)
        mujoco.mjr_readPixels(before, None, viewport, host)
        widget = ViewCube(CubeSpec(segments=32), pixel_size=96)
        widget.pixel_size = pixel_size  # A framebuffer resize after construction.
        camera = mujoco.MjvCamera()
        mujoco.mjv_defaultCamera(camera)
        labels_drawn = []
        draw_label = mujoco.mjr_label

        def record_label(rect, font, text, *args):
            labels_drawn.append((text, (rect.left, rect.bottom, rect.width, rect.height)))
            return draw_label(rect, font, text, *args)

        monkeypatch.setattr(mujoco, "mjr_label", record_label)
        snap(camera, (1, -1, 1))
        widget.render(camera, viewport, host)
        assert host.currentBuffer == mujoco.mjtFramebuffer.mjFB_OFFSCREEN
        assert widget._context.offWidth == widget._context.offHeight == pixel_size
        after = np.empty_like(before)
        mujoco.mjr_readPixels(after, None, viewport, host)
        rect = widget.rect(viewport)
        outside = np.ones((height, width), dtype=bool)
        outside[rect.bottom:rect.bottom + rect.height, rect.left:rect.left + rect.width] = False
        np.testing.assert_array_equal(after[outside], before[outside])
        inset = after[rect.bottom:rect.bottom + rect.height, rect.left:rect.left + rect.width]
        assert np.count_nonzero(np.any(inset != before[rect.bottom:rect.bottom + rect.height,
                                                     rect.left:rect.left + rect.width], axis=2)) > 2000
        # Transparent blank widget corners preserve the canvas beneath them.
        np.testing.assert_array_equal(after[rect.bottom + rect.height - 2, rect.left + 2],
                                      before[rect.bottom + rect.height - 2, rect.left + 2])
        # The inset contains only the printable cube and its face names.
        views = [("snap", direction) for direction in _DIRECTIONS]
        views += [("angles", angles) for angles in ((30, 60), (60, 60), (210, -20))]
        face_names = {"FRONT", "BACK", "LEFT", "RIGHT", "TOP", "BOTTOM"}
        for kind, view in views:
            if kind == "snap":
                snap(camera, view)
            else:
                camera.azimuth, camera.elevation = view
            labels_drawn.clear()
            widget.render(camera, viewport, host)
            assert widget.scene.ngeom == 1
            assert widget.scene.geoms[0].type == mujoco.mjtGeom.mjGEOM_MESH
            assert 1 <= len(labels_drawn) <= 3
            assert all(text in face_names for text, _ in labels_drawn)
            gl_camera = mujoco.mjv_averageCamera(widget.scene.camera[0], widget.scene.camera[1])
            forward, up = np.asarray(gl_camera.forward), np.asarray(gl_camera.up)
            right = np.cross(forward, up)
            right /= np.linalg.norm(right)
            up = np.cross(right, forward)
            up /= np.linalg.norm(up)
            span = gl_camera.frustum_top - gl_camera.frustum_bottom
            relative = widget.mesh.vertices * .001 - gl_camera.pos
            x = (relative @ right / span + .5) * rect.width
            y = ((relative @ up - gl_camera.frustum_bottom) / span) * rect.height
            assert np.all((0 <= x) & (x <= rect.width))
            assert np.all((0 <= y) & (y <= rect.height))
        widget.close()
        widget.close()
        with pytest.raises(RuntimeError):
            widget.render(camera, viewport, host)
    finally:
        if widget is not None:
            widget.close()
        if host is not None:
            host.free()
        gl.free()


def test_actual_marker_composite_retains_black_cells():
    from asmagic.Cube import AsCube, ViewCube
    cube = AsCube.from_marker_design()
    model = mujoco.MjModel.from_xml_string('<mujoco><visual><global offwidth="480" offheight="360"/></visual></mujoco>')
    try:
        gl = mujoco.GLContext(480, 360)
        gl.make_current()
    except Exception as error:
        pytest.skip(f"OpenGL context unavailable: {error}")
    host = mujoco.MjrContext(model, 100)
    widget = ViewCube(cube.spec, marker_layout=cube.marker_layout, show_markers=True)
    try:
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, host)
        viewport = mujoco.MjrRect(0, 0, 480, 360)
        mujoco.mjr_rectangle(viewport, .2, .4, .6, 1)
        camera = mujoco.MjvCamera()
        camera.azimuth, camera.elevation = 180, 0
        widget.render(camera, viewport, host)
        pixels = np.empty((360, 480, 3), dtype=np.uint8)
        mujoco.mjr_readPixels(pixels, None, viewport, host)
        rect = widget.rect(viewport)
        inset = pixels[rect.bottom:rect.bottom + rect.height, rect.left:rect.left + rect.width]
        assert np.count_nonzero(np.all(inset == 0, axis=2)) > 1000
        np.testing.assert_array_equal(inset[-2, 2], [51, 102, 153])
        assert np.count_nonzero(np.all(inset > 200, axis=2)) > 1000
    finally:
        widget.close()
        host.free()
        gl.free()
