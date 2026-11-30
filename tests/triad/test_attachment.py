"""Exercise object-relative frames against real MuJoCo kinematics and steps."""

import math

import mujoco
import numpy as np
import pytest

from asmagic.Triad import asTriad


XML = """
<mujoco>
  <compiler angle="radian"/>
  <option gravity="0 0 0" timestep="0.01"/>
  <worldbody>
    <body name="object" pos="0.2 0.3 0.4">
      <freejoint/>
      <geom name="surface" type="box" size="0.04 0.06 0.03"
            pos="0.04 -0.02 0.01" euler="0.2 -0.3 0.1"/>
      <site name="tool_tip" pos="0.02 0.01 0.09" euler="-0.1 0.3 -0.2"/>
    </body>
  </worldbody>
</mujoco>
"""

RZ90 = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
RX90 = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])


def model_and_data():
    model = mujoco.MjModel.from_xml_string(XML)
    data = mujoco.MjData(model)
    data.qpos[:3] = (0.3, -0.2, 0.5)
    data.qpos[3:7] = (math.sqrt(0.5), 0, 0, math.sqrt(0.5))
    mujoco.mj_forward(model, data)
    return model, data


def scene_for(model, data):
    camera = mujoco.MjvCamera()
    camera.lookat[:] = (0, 0, 0)
    camera.distance = 3
    camera.azimuth = 90
    camera.elevation = 0
    scene = mujoco.MjvScene(model, maxgeom=model.ngeom + asTriad().geom_count * 2)
    mujoco.mjv_updateScene(
        model, data, mujoco.MjvOption(), None, camera, mujoco.mjtCatBit.mjCAT_ALL, scene
    )
    return scene


@pytest.mark.parametrize(
    "kind,name", [("body", "object"), ("geom", "surface"), ("site", "tool_tip")]
)
@pytest.mark.parametrize("use_id", [False, True])
def test_attachment_uses_actual_target_frame_and_local_pose(kind, name, use_id):
    model, data = model_and_data()
    kind_enum = getattr(mujoco.mjtObj, "mjOBJ_" + kind.upper())
    target_id = mujoco.mj_name2id(model, kind_enum, name)
    target = target_id if use_id else name
    offset = np.array([0.013, -0.021, 0.008])
    frame = asTriad(size=20, position=(1, 2, 3))

    assert frame.attach(model, **{kind: target}, offset=offset, rotation=RX90) is frame
    np.testing.assert_array_equal(frame.position, (1, 2, 3))
    assert frame.attachment == (kind, target_id)
    assert frame.update(data) is frame

    positions = {"body": data.xpos, "geom": data.geom_xpos, "site": data.site_xpos}
    rotations = {"body": data.xmat, "geom": data.geom_xmat, "site": data.site_xmat}
    parent_rotation = rotations[kind][target_id].reshape(3, 3)
    np.testing.assert_allclose(
        frame.position, positions[kind][target_id] + parent_rotation @ offset
    )
    np.testing.assert_allclose(frame.rotation, parent_rotation @ RX90, atol=1e-12)


def test_body_offset_rotates_in_parent_coordinates_instead_of_world_coordinates():
    model, data = model_and_data()
    frame = asTriad().attach(model, body="object", offset=(0.1, 0, 0), rotation=RX90)
    frame.update(data)
    np.testing.assert_allclose(frame.position, (0.3, -0.1, 0.5), atol=1e-12)
    np.testing.assert_allclose(frame.rotation, RZ90 @ RX90, atol=1e-12)


def test_attachment_follows_physics_translation_and_rotation_without_affecting_dynamics():
    model, data = model_and_data()
    frame = asTriad(size=20).attach(model, site="tool_tip")
    frame.update(data)
    old_position, old_rotation = frame.position, frame.rotation
    data.qvel[:] = (0.04, 0.02, 0, 0, 0, 0.7)
    for _ in range(30):
        mujoco.mj_step(model, data)
    mujoco.mj_forward(model, data)
    state_before = (
        data.qpos.copy(),
        data.qvel.copy(),
        data.time,
        model.body_pos.copy(),
        model.geom_pos.copy(),
    )

    frame.update(data)

    assert not np.allclose(frame.position, old_position)
    assert not np.allclose(frame.rotation, old_rotation)
    np.testing.assert_allclose(frame.position, data.site("tool_tip").xpos)
    np.testing.assert_allclose(frame.rotation, data.site("tool_tip").xmat.reshape(3, 3))
    np.testing.assert_array_equal(data.qpos, state_before[0])
    np.testing.assert_array_equal(data.qvel, state_before[1])
    assert data.time == state_before[2]
    np.testing.assert_array_equal(model.body_pos, state_before[3])
    np.testing.assert_array_equal(model.geom_pos, state_before[4])


def test_append_updates_binding_and_keeps_physical_thin_axis_geometry():
    model, data = model_and_data()
    frame = asTriad(size=20).attach(model, body="object", offset=(0.1, 0, 0))
    scene = scene_for(model, data)
    original_count = scene.ngeom

    assert frame.append_to_scene(scene, data=data) == frame.geom_count
    assert scene.ngeom == original_count + frame.geom_count
    geoms = scene.geoms[original_count : scene.ngeom]
    assert geoms[0].size[0] == pytest.approx(0.010)
    np.testing.assert_allclose(geoms[0].pos, (0.3, -0.1, 0.5), atol=1e-6)
    shafts = [g for g in geoms if g.type == mujoco.mjtGeom.mjGEOM_CYLINDER]
    assert len(shafts) == 3
    for index, shaft in enumerate(shafts):
        np.testing.assert_allclose(shaft.mat[:, 2], RZ90[:, index], atol=1e-6)
        assert shaft.size[0] * 2 == pytest.approx(0.0072)
        expected_center = frame.position + RZ90[:, index] * (0.020 * 1.6)
        np.testing.assert_allclose(shaft.pos, expected_center, atol=1e-6)


def test_explicit_update_then_append_without_data_is_supported():
    model, data = model_and_data()
    frame = asTriad().attach(model, geom="surface")
    frame.update(data)
    scene = scene_for(model, data)
    assert frame.append_to_scene(scene) == frame.geom_count
    np.testing.assert_allclose(frame.position, data.geom("surface").xpos)


def test_detach_preserves_last_pose_and_manual_pose_detaches():
    model, data = model_and_data()
    frame = asTriad().attach(model, body="object").update(data)
    pose = frame.position, frame.rotation
    assert frame.detach() is frame
    assert frame.attachment is None
    data.qpos[0] += 0.2
    mujoco.mj_forward(model, data)
    assert frame.update(data) is frame
    np.testing.assert_array_equal(frame.position, pose[0])
    np.testing.assert_array_equal(frame.rotation, pose[1])

    frame.attach(model, body="object")
    frame.set_pose((0.7, 0.8, 0.9), RX90)
    assert frame.attachment is None
    frame.update(data)
    np.testing.assert_array_equal(frame.position, (0.7, 0.8, 0.9))
    np.testing.assert_array_equal(frame.rotation, RX90)


@pytest.mark.parametrize(
    "targets",
    [
        {},
        {"body": "object", "site": "tool_tip"},
        {"body": "missing"},
        {"geom": -1},
        {"site": 99},
        {"body": 1.5},
        {"body": True},
    ],
)
def test_invalid_attachment_is_atomic(targets):
    model, data = model_and_data()
    frame = asTriad().attach(model, body="object").update(data)
    before = frame.position, frame.rotation, frame.attachment
    with pytest.raises((ValueError, TypeError)):
        frame.attach(model, **targets)
    np.testing.assert_array_equal(frame.position, before[0])
    np.testing.assert_array_equal(frame.rotation, before[1])
    assert frame.attachment == before[2]


@pytest.mark.parametrize(
    "pose",
    [
        {"offset": (float("nan"), 0, 0)},
        {"rotation": np.zeros((3, 3))},
    ],
)
def test_invalid_local_pose_preserves_existing_binding(pose):
    model, data = model_and_data()
    frame = asTriad().attach(model, site="tool_tip").update(data)
    before = frame.position, frame.rotation, frame.attachment
    with pytest.raises(ValueError):
        frame.attach(model, body="object", **pose)
    np.testing.assert_array_equal(frame.position, before[0])
    np.testing.assert_array_equal(frame.rotation, before[1])
    assert frame.attachment == before[2]


def test_invalid_manual_pose_does_not_remove_attachment():
    model, data = model_and_data()
    frame = asTriad().attach(model, body="object").update(data)
    with pytest.raises(ValueError):
        frame.set_pose((0, 0, 0), np.zeros((3, 3)))
    assert frame.attachment == ("body", model.body("object").id)


def test_wrong_model_data_is_rejected_before_changing_frame_pose():
    model, data = model_and_data()
    _, other_data = model_and_data()
    frame = asTriad().attach(model, body="object").update(data)
    before = frame.position, frame.rotation
    with pytest.raises(ValueError):
        frame.update(other_data)
    np.testing.assert_array_equal(frame.position, before[0])
    np.testing.assert_array_equal(frame.rotation, before[1])


def test_world_body_can_be_used_as_a_fixed_attachment():
    model, data = model_and_data()
    frame = asTriad().attach(model, body=0, offset=(0.1, 0.2, 0.3), rotation=RX90)
    frame.update(data)
    np.testing.assert_allclose(frame.position, (0.1, 0.2, 0.3))
    np.testing.assert_allclose(frame.rotation, RX90)
