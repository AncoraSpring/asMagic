"""Verify real free-camera projection changes without opening a window."""

import mujoco
import glfw
import pytest

from asmagic.Triad import asTriad
from asmagic.Triad.demo import (
    Demo,
    _Slider,
    _move_camera,
    load_model,
    make_camera,
    update_projection,
)


def _scene(model, data, camera):
    scene = mujoco.MjvScene(model, maxgeom=model.ngeom + asTriad().geom_count)
    mujoco.mjv_updateScene(
        model, data, mujoco.MjvOption(), None, camera, mujoco.mjtCatBit.mjCAT_ALL, scene
    )
    return scene


def test_projection_button_changes_actual_camera_and_orthographic_zoom():
    model, data = load_model()
    camera = make_camera()
    demo = Demo(model, data, asTriad(), camera)
    demo._action("projection")
    update_projection(model, camera, demo.perspective_fovy)
    scene = _scene(model, data, camera)
    assert scene.camera[0].orthographic
    span = scene.camera[0].frustum_top - scene.camera[0].frustum_bottom

    camera.distance /= 2
    update_projection(model, camera, demo.perspective_fovy)
    zoomed = _scene(model, data, camera)
    assert zoomed.camera[0].frustum_top - zoomed.camera[
        0
    ].frustum_bottom == pytest.approx(span / 2)

    demo._action("projection")
    update_projection(model, camera, demo.perspective_fovy)
    assert not _scene(model, data, camera).camera[0].orthographic
    assert model.vis.global_.fovy == demo.perspective_fovy


def test_native_scroll_and_orbit_update_camera():
    model, data = load_model()
    camera = make_camera()
    scene = _scene(model, data, camera)
    before_distance, before_azimuth = camera.distance, camera.azimuth
    _move_camera(model, mujoco.mjtMouse.mjMOUSE_ZOOM, 0, 0.1, scene, camera)
    assert 0 < camera.distance < before_distance
    _move_camera(model, mujoco.mjtMouse.mjMOUSE_ROTATE_H, 0.1, 0, scene, camera)
    assert camera.azimuth != before_azimuth


def test_slider_drag_resizes_geometry_in_mm_without_moving_camera(monkeypatch):
    model, data = load_model()
    camera = make_camera()
    triad = asTriad(size=20)
    app = Demo(model, data, triad, camera)
    app.slider = _Slider(200, 12, 400, 42)
    # A Retina-style framebuffer: pointer positions are logical, controls physical.
    monkeypatch.setattr(glfw, "get_window_size", lambda window: (400, 300))
    monkeypatch.setattr(glfw, "get_framebuffer_size", lambda window: (800, 600))
    monkeypatch.setattr(glfw, "get_cursor_pos", lambda window: (150, 283.5))
    before_camera = camera.azimuth, camera.elevation, camera.distance
    app._mouse(None, glfw.MOUSE_BUTTON_LEFT, glfw.PRESS, 0)
    assert app.slider_dragging and not app.dragging
    assert triad.size == pytest.approx(10.75)

    app._cursor(None, 250, 283.5)
    assert triad.size == pytest.approx(30.25)
    scene = _scene(model, data, camera)
    start = scene.ngeom
    triad.append_to_scene(scene)
    assert scene.geoms[start].size[0] == pytest.approx(0.03025 / 2)
    assert scene.geoms[start + 1].type == mujoco.mjtGeom.mjGEOM_CYLINDER
    assert scene.geoms[start + 1].size[0] * 2 == pytest.approx(0.03025 * 0.36)
    assert scene.ngeom == start + triad.geom_count
    assert (camera.azimuth, camera.elevation, camera.distance) == before_camera

    app._cursor(None, 999, 283.5)
    assert triad.size == app.slider_max
    app._mouse(None, glfw.MOUSE_BUTTON_LEFT, glfw.RELEASE, 0)
    assert not app.slider_dragging
    app._cursor(None, 100, 283.5)
    assert triad.size == app.slider_max
