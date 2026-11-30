"""Compose exported coordinate frames into physical MuJoCo models."""

import mujoco
import numpy as np
import pytest

from asmagic.Triad import export_mjcf


def robot_xml(*, attachment=False):
    asset = '<model name="triad" file="triad.xml"/>' if attachment else ""
    frame = """
      <frame pos="0.12 0 0.025">
        <attach model="triad" body="asTriad" prefix="tool_"/>
      </frame>""" if attachment else ""
    return f"""<mujoco model="robot">
  <compiler angle="radian"/>
  <option timestep="0.003" gravity="0 0 -3.2"/>
  <default><geom density="450" contype="4" conaffinity="8"/></default>
  <asset>{asset}</asset>
  <worldbody>
    <light name="host_light" pos="0 0 1"/>
    <body name="arm" pos="0.1 0.2 0.3">
      <joint name="shoulder" axis="0 1 0" damping="0.3"/>
      <geom name="link" type="capsule" fromto="0 0 0 0.12 0 0" size="0.015"/>
      <site name="tool_tip" pos="0.12 0 0.025" size="0.001"/>
      {frame}
    </body>
  </worldbody>
</mujoco>"""


def assert_host_preserved_and_frame_follows(baseline, decorated, diameter):
    assert decorated.nq == baseline.nq == 1
    assert decorated.nv == baseline.nv == 1
    assert decorated.nlight == baseline.nlight == 1
    assert decorated.opt.timestep == baseline.opt.timestep
    np.testing.assert_array_equal(decorated.opt.gravity, baseline.opt.gravity)

    original_arm = baseline.body("arm")
    decorated_arm = decorated.body("arm")
    np.testing.assert_allclose(decorated_arm.mass, original_arm.mass)
    np.testing.assert_allclose(decorated_arm.inertia, original_arm.inertia)
    assert decorated.geom("link").contype == baseline.geom("link").contype == 4
    assert decorated.geom("link").conaffinity == baseline.geom("link").conaffinity == 8
    assert decorated.body("tool_asTriad").mass == 0
    assert decorated.site("tool_origin").size[0] == pytest.approx(diameter / 2000)
    for axis in "xyz":
        for part in ("shaft", "head"):
            geom = decorated.geom(f"tool_{axis}_{part}")
            assert geom.contype == 0
            assert geom.conaffinity == 0

    original_data = mujoco.MjData(baseline)
    decorated_data = mujoco.MjData(decorated)
    original_inertia = np.empty(baseline.nv)
    decorated_inertia = np.empty(decorated.nv)
    unit_acceleration = np.ones(baseline.nv)
    for angle in (-0.4, 0.8):
        original_data.qpos[0] = decorated_data.qpos[0] = angle
        mujoco.mj_forward(baseline, original_data)
        mujoco.mj_forward(decorated, decorated_data)
        assert abs(original_data.qfrc_bias[0]) > 1e-6
        mujoco.mj_mulM(baseline, original_data, original_inertia, unit_acceleration)
        mujoco.mj_mulM(decorated, decorated_data, decorated_inertia, unit_acceleration)
        np.testing.assert_allclose(decorated_inertia, original_inertia)
        np.testing.assert_allclose(decorated_data.qfrc_bias, original_data.qfrc_bias)
        np.testing.assert_allclose(
            decorated_data.site("tool_origin").xpos,
            decorated_data.site("tool_tip").xpos,
        )
        rotation = decorated_data.site("tool_tip").xmat.reshape(3, 3)
        origin = decorated_data.site("tool_origin").xpos
        for axis in "XYZ":
            direction = np.eye(3)["XYZ".index(axis)]
            np.testing.assert_allclose(
                decorated_data.site(f"tool_{axis}").xpos,
                origin + rotation @ (direction * 4 * diameter / 1000),
                atol=1e-12,
            )


@pytest.mark.parametrize("diameter", [20, 30])
def test_xml_model_asset_attaches_frame_preserving_robot_dynamics(tmp_path, diameter):
    export_mjcf(tmp_path / "triad.xml", size=diameter)
    scene_path = tmp_path / "robot.xml"
    scene_path.write_text(robot_xml(attachment=True), encoding="utf-8")
    baseline = mujoco.MjModel.from_xml_string(robot_xml())
    decorated = mujoco.MjModel.from_xml_path(str(scene_path))
    assert_host_preserved_and_frame_follows(baseline, decorated, diameter)


def test_mjspec_attaches_exported_file_and_serializes_combined_scene(tmp_path):
    triad_path = export_mjcf(tmp_path / "triad.xml", size=20)
    scene = mujoco.MjSpec.from_string(robot_xml())
    triad = mujoco.MjSpec.from_file(str(triad_path))
    scene.attach(triad, prefix="tool_", site=scene.site("tool_tip"))
    decorated = scene.compile()
    baseline = mujoco.MjModel.from_xml_string(robot_xml())
    assert_host_preserved_and_frame_follows(baseline, decorated, 20)

    combined_path = tmp_path / "robot_with_triad.xml"
    combined_path.write_text(scene.to_xml(), encoding="utf-8")
    reloaded = mujoco.MjModel.from_xml_path(str(combined_path))
    assert_host_preserved_and_frame_follows(baseline, reloaded, 20)
