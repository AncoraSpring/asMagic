"""High-level integration keeps simulation ownership with the caller."""

from types import SimpleNamespace

import glfw
import mujoco
import numpy as np
import pytest
import trimesh
from asmagic.Triad.proportions import SHAFT_RADIUS

from asmagic.Cube.api import Viewer, launch
from asmagic.Cube.demo import Viewer as NativeViewer
from asmagic.Cube.geometry import CubeSpec


HOST_XML = '''<mujoco><option timestep=".002"/>
  <worldbody><body pos="0 0 1"><joint name="hinge" axis="0 1 0"/>
    <geom type="capsule" size=".025 .2" mass="1"/>
  </body></worldbody>
  <actuator><motor joint="hinge"/></actuator>
</mujoco>'''


@pytest.fixture
def host():
    model = mujoco.MjModel.from_xml_string(HOST_XML)
    data = mujoco.MjData(model)
    data.qpos[:] = .37
    data.qvel[:] = -.4
    data.ctrl[:] = .13
    data.time = 2.5
    mujoco.mj_forward(model, data)
    return model, data


@pytest.fixture
def native_window(monkeypatch):
    """Exercise actual lifecycle/dispatch without creating a desktop GL window."""
    events = []
    window = object()
    monkeypatch.setattr(glfw, "init", lambda: True)
    monkeypatch.setattr(glfw, "create_window", lambda *args: window)
    monkeypatch.setattr(glfw, "get_window_size", lambda window: (1200, 800))
    monkeypatch.setattr(glfw, "get_framebuffer_size", lambda window: (1200, 800))
    monkeypatch.setattr(glfw, "window_should_close", lambda window: False)
    for name in ("window_hint", "set_window_size_limits", "make_context_current", "swap_interval",
                 "set_key_callback", "set_char_callback", "set_mouse_button_callback",
                 "set_cursor_pos_callback", "set_scroll_callback"):
        monkeypatch.setattr(glfw, name, lambda *args: None)
    monkeypatch.setattr(glfw, "swap_buffers", lambda window: events.append("swap"))
    monkeypatch.setattr(glfw, "poll_events", lambda: events.append("poll"))
    monkeypatch.setattr(glfw, "destroy_window", lambda window: events.append("destroy"))
    monkeypatch.setattr(glfw, "terminate", lambda: pytest.fail("must not terminate caller-owned GLFW windows"))
    monkeypatch.setattr(mujoco, "MjrContext", lambda *args: SimpleNamespace(free=lambda: events.append("free")))
    monkeypatch.setattr(NativeViewer, "render", lambda self, *args: events.append("render"))
    return events


def test_default_main_scene_contains_only_fixed_origin_triad():
    viewer = Viewer(spec=CubeSpec(segments=32))
    try:
        native = viewer._native
        assert viewer.model.ngeom == viewer.model.nmesh == 0
        np.testing.assert_allclose(native.triad.position, (0, 0, 0))
        assert native.triad.size == 20
        np.testing.assert_allclose(viewer.camera.lookat, (.025, .025, .025))
        assert viewer.camera.distance == .42
        assert native.widget.model.nmesh == 1
        model, data, scene, triad = viewer.model, viewer.data, native.scene, native.triad
        viewer.set_size(60)
        assert viewer.model is model and viewer.data is data and native.scene is scene
        assert native.triad is triad and triad.size == 20
        np.testing.assert_allclose(triad.position, (0, 0, 0))
        np.testing.assert_allclose(viewer.camera.lookat, (.025, .025, .025))
        assert viewer.camera.distance == .42
        mujoco.mjv_updateScene(model, data, mujoco.MjvOption(), None, viewer.camera,
                               mujoco.mjtCatBit.mjCAT_ALL, scene)
        assert scene.maxgeom >= model.ngeom + triad.geom_count
        assert triad.append_to_scene(scene) == triad.geom_count
        assert scene.ngeom == triad.geom_count
        shafts = [geom for geom in scene.geoms[:scene.ngeom]
                  if geom.type == mujoco.mjtGeom.mjGEOM_CYLINDER]
        assert len(shafts) == 3
        # Use the dependency's proportions directly: asCube does not substitute
        # arrow geometry or couple the thin shafts to their wider cone heads.
        for shaft in shafts:
            assert shaft.size[0] == pytest.approx(triad.size * .001 * SHAFT_RADIUS)
    finally:
        viewer.close()


def test_existing_model_data_are_borrowed_without_initial_forward_or_reset(host, monkeypatch):
    model, data = host
    original_forward, original_reset = mujoco.mj_forward, mujoco.mj_resetData

    def forward(candidate_model, candidate_data):
        assert candidate_model is not model, "borrowed data must not be recomputed during construction"
        return original_forward(candidate_model, candidate_data)

    def reset(candidate_model, candidate_data):
        assert candidate_model is not model, "borrowed data must not be reset"
        return original_reset(candidate_model, candidate_data)

    monkeypatch.setattr(mujoco, "mj_forward", forward)
    monkeypatch.setattr(mujoco, "mj_resetData", reset)
    viewer = Viewer(model, data, spec=CubeSpec(segments=32))
    try:
        assert viewer.model is model and viewer.data is data
        scene = viewer._native.scene
        viewer.set_size(55)
        assert viewer.model is model and viewer.data is data and viewer._native.scene is scene
        np.testing.assert_allclose(data.qpos, (.37,))
        np.testing.assert_allclose(data.qvel, (-.4,))
        np.testing.assert_allclose(data.ctrl, (.13,))
        assert data.time == 2.5
    finally:
        viewer.close()


def test_context_sync_never_double_steps_and_closes_its_own_window(host, native_window):
    model, data = host
    original_visual = (model.vis.global_.fovy, model.vis.global_.orthographic)
    with Viewer(model, data, spec=CubeSpec(segments=32)) as viewer:
        assert viewer.is_running()
        assert data.time == 2.5
        for _ in range(3):
            mujoco.mj_step(model, data)
            assert viewer.sync()
        assert data.time == pytest.approx(2.5 + 3 * model.opt.timestep)
        viewer.camera.orthographic = True
    assert not viewer.is_running()
    assert native_window.count("render") == native_window.count("swap") == 3
    assert native_window[-2:] == ["free", "destroy"]
    assert (model.vis.global_.fovy, model.vis.global_.orthographic) == original_visual
    assert viewer.model is model and viewer.data is data


def test_launch_existing_objects_advances_at_timestep_without_reset(host, native_window, monkeypatch):
    model, data = host
    clock = iter((0.0, .004, .008))
    monkeypatch.setattr("asmagic.Cube.demo.time.monotonic", lambda: next(clock))
    launch(model, data, spec=CubeSpec(segments=32), max_frames=2)
    assert data.time == pytest.approx(2.5 + 4 * model.opt.timestep)
    assert native_window.count("render") == 2
    assert native_window[-1] == "destroy"


def test_xml_path_launch_and_explicit_window_use_same_scene(tmp_path, native_window):
    path = tmp_path / "scene.xml"
    path.write_text(HOST_XML)
    with Viewer(path, spec=CubeSpec(segments=32)) as viewer:
        assert viewer.model.nq == 1 and viewer.model.nu == 1
        assert viewer.data.time == 0
        viewer.sync()
        assert viewer.data.time == 0
    launch(path, spec=CubeSpec(segments=32), max_frames=1)


def test_current_size_exports_without_opening_window(tmp_path):
    target = tmp_path / "current.stl"
    viewer = Viewer(spec=CubeSpec(segments=32), output=target)
    try:
        viewer.set_size(48)
        assert viewer.export_stl() == target
        mesh = trimesh.load_mesh(target)
        assert mesh.is_watertight
        np.testing.assert_allclose(mesh.extents, (48, 48, 48), atol=1e-5)
        assert mesh.bounds[0, 2] == 0
        with pytest.raises(ValueError):
            viewer.set_size(0)
        assert viewer.spec.size == 48
    finally:
        viewer.close()


def test_mismatched_existing_data_and_ambiguous_configuration_are_rejected(host):
    model, data = host
    another = mujoco.MjModel.from_xml_string(HOST_XML)
    with pytest.raises(ValueError, match="belong"):
        Viewer(another, data, spec=CubeSpec(segments=32))
    with pytest.raises(ValueError, match="belong"):
        Viewer(data=data, spec=CubeSpec(segments=32))
    with pytest.raises(ValueError, match="either spec"):
        Viewer(size=50, spec=CubeSpec(segments=32))
    with pytest.raises(ValueError, match="positive integer"):
        Viewer(width=0, spec=CubeSpec(segments=32))
    with pytest.raises(TypeError, match="MJCF path"):
        Viewer(42, spec=CubeSpec(segments=32))


def test_close_is_idempotent_and_closed_viewer_cannot_reopen(native_window):
    viewer = Viewer(spec=CubeSpec(segments=32))
    viewer.open()
    viewer.close()
    viewer.close()
    assert native_window.count("destroy") == 1
    with pytest.raises(RuntimeError, match="closed"):
        viewer.open()
