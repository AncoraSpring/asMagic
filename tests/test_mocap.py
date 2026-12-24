"""Lab coordinates, timing and interoperability from native ARKit packets."""
import csv
import json

import c3d
import numpy as np
import pytest

from asMagic import (ARBodyDataSubscriber, BODY_JOINT_NAMES, BodyTrackingFrame,
                     MocapSpace, MocapTake)
from asmagic.geometry import pose_matrix
from asmagic.proto import armpose_msg_pb2
from asmagic import mocap


def message(t=50., x=0.):
    m = armpose_msg_pb2.Armpose(tracking_state="tracking", session_id="room",
                               timestamp=1000., source_timestamp=t, estimated_scale=2.)
    m.body_transform.position.x = x
    m.body_transform.rotation.w = 1
    for name in reversed(BODY_JOINT_NAMES):
        m.joints[name].position.x = 0
        m.joints[name].rotation.w = 1
        m.tracked_joints[name] = True
    return m


def decode(m):
    return ARBodyDataSubscriber.decode(m.SerializeToString())


@pytest.mark.parametrize("layout", ["body17", "arkit91"])
@pytest.mark.parametrize("yaw", [0, 90, -37])
def test_world_position_and_local_axes(layout, yaw):
    m = message(x=1.5)
    m.body_transform.position.y = 2
    m.body_transform.position.z = -3
    m.body_transform.rotation.z = m.body_transform.rotation.w = np.sqrt(.5)
    wrist = m.joints["left_hand_joint"]
    wrist.position.x = .25
    wrist.rotation.x = wrist.rotation.w = np.sqrt(.5)
    space = MocapSpace(layout=layout, origin_m=(1, 1, -1), yaw_deg=yaw)
    name = "LWrist" if layout == "body17" else "left_hand_joint"
    raw = decode(m)
    high = BodyTrackingFrame.from_bytes(m.SerializeToString(), model="arkit")
    a = np.deg2rad(yaw)
    c, s = np.cos(a), np.sin(a)
    rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    basis = rz @ [[0, 0, -1], [-1, 0, 0], [0, 1, 0]]
    for frame in (raw, high):
        sample = space.convert(frame)
        np.testing.assert_allclose(sample.position_mm(name), rz @ [2000, -500, 1250], atol=1e-4)
        q = sample.rotations_xyzw[sample.labels.index(name)]
        expected = basis @ raw.joint_world_matrix("left_hand_joint")[:3, :3]
        np.testing.assert_allclose(pose_matrix([0, 0, 0, *q])[:3, :3], expected, atol=1e-6)
        assert np.linalg.det(space.world_to_lab) == pytest.approx(1)
    assert raw.joints["left_hand_joint"].position[0] == .25


def test_missing_data_and_discontinuity():
    take = MocapTake(rate_hz=20)
    m = message()
    m.tracked_joints["left_hand_joint"] = False
    del m.tracked_joints["right_hand_joint"]
    m.joints["left_leg_joint"].ClearField("position")
    m.joints["right_leg_joint"].ClearField("rotation")
    s = take.add(decode(m))
    assert all(s.position_mm(n) is None for n in ["LWrist", "RWrist", "LKnee"])
    assert np.isnan(s.rotations_xyzw[s.labels.index("RKnee")]).all()
    take.add(decode(message(50.1, .1)))
    take.add(decode(message(50.35, .35)))
    grid = take.trajectories()
    assert grid.shape == (8, 17, 3)
    assert np.isnan(grid[:2, s.labels.index("LWrist")]).all()
    np.testing.assert_allclose(grid[1, 0], [0, -50, 0])
    assert np.isnan(grid[3:7]).all()
    with pytest.raises(ValueError, match="increase"):
        take.add(decode(message(50.3)))
    m = message(51.)
    m.session_id = "different"
    with pytest.raises(ValueError, match="origin changed"):
        take.add(decode(m))
    assert len(take) == 3


def test_status_frames():
    take = MocapTake(rate_hz=40)
    m = armpose_msg_pb2.Armpose(session_id="room", tracking_state="limited", source_timestamp=50.05)
    status = BodyTrackingFrame.from_bytes(m.SerializeToString(), model="arkit")
    assert not take.add(status).valid.any() and not len(take)
    take.add(decode(message()))
    take.add(status)
    take.add(decode(message(50.1)))
    assert np.isnan(take.trajectories()[1:4]).all()
    m.source_timestamp = 0.
    m.tracking_state = "interrupted"
    with pytest.raises(ValueError, match="interrupted"):
        take.add(decode(m))


def test_invalid_inputs(tmp_path):
    m = message()
    m.ClearField("body_transform")
    take = MocapTake()
    with pytest.raises(ValueError, match="anchor"):
        take.add(decode(m))
    with pytest.raises(ValueError, match="No tracked"):
        take.export(tmp_path / "empty")
    with pytest.raises(ValueError, match="ARKit"):
        take.add(BodyTrackingFrame("mediapipe", 0, 0, "a", "a", "tracking"))
    with pytest.raises(ValueError):
        MocapSpace(origin_m=[1, 2, np.inf])
    with pytest.raises(ValueError):
        MocapTake(rate_hz=0)
    with pytest.raises(ValueError):
        MocapTake(max_gap_s=0)
    with pytest.raises(ValueError):
        MocapSpace(layout="unknown")


@pytest.mark.filterwarnings("ignore:No analog data found")
@pytest.mark.parametrize("layout,count", [("body17", 17), ("arkit91", 91)])
def test_files(tmp_path, layout, count):
    take = MocapTake(space=MocapSpace(layout=layout), rate_hz=30)
    first = message()
    first.tracked_joints["left_hand_joint"] = False
    take.add(decode(first))
    take.add(decode(message(50.1, .15)))
    d = take.export(tmp_path / "walk")
    with pytest.raises(FileExistsError):
        take.export(d)
    with pytest.raises(FileExistsError):
        take.write_c3d(d / "motion.c3d")
    i = take.space.joint_names.index("left_hand_joint")
    with (d / "motion.c3d").open("rb") as f:
        reader = c3d.Reader(f)
        assert reader.point_rate == 30 and reader.point_used == count
        assert reader.get("POINT:UNITS").string_value.strip() == "mm"
        assert tuple(label.strip() for label in reader.point_labels) == take.space.labels
        points = np.stack([p for _, p, _ in reader.read_frames()])
        assert points.shape == (4, count, 5)
        assert np.all(points[:3, i, 3] < 0) and points[3, i, 3] == 0
        np.testing.assert_allclose(points[:, 0, 1], [0, -50, -100, -150], atol=.0001)
    metadata = json.loads((d / "metadata.json").read_text())
    assert metadata["missing_points"] == 3 and metadata["source_samples"] == 2
    with (d / "trajectories.csv").open() as f:
        rows = list(csv.reader(f))
    assert rows[:2] == [["Trajectories"], ["30"]]
    assert rows[5][2+i*3:5+i*3] == [""] * 3
    assert rows[-1][:2] == ["4", "0"]
    with (d / "samples.csv").open() as f:
        records = list(csv.DictReader(f))
    assert len(records) == 2 * count and records[i]["qx"] == ""
    assert float(records[-1]["source_s"]) == 50.1


def test_cli_keeps_partial_take_on_reset(tmp_path, monkeypatch):
    m = message(51)
    m.session_id = "new"

    class Receiver:
        frames = iter([decode(message()), decode(message(50.1)), decode(m)])

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.closed = True

        def receive(self, timeout):
            return next(self.frames)

    receiver = Receiver()
    monkeypatch.setattr(mocap, "ARBodyDataSubscriber", lambda *a, **kw: receiver)
    dest = tmp_path / "partial"
    assert mocap.main(["usb", str(dest)]) == 1
    assert receiver.closed
    assert json.loads((dest / "metadata.json").read_text())["session_id"] == "room"


def test_single_frame_stays_valid_and_cannot_be_overwritten(tmp_path):
    take = MocapTake()
    reading = take.add(decode(message()))
    with pytest.raises(ValueError):
        reading.positions_mm[0, 0] = 42
    with pytest.raises(ValueError, match="frame limit"):
        take.add(decode(message(50 + 65535 / 30)))
    take.write_c3d(tmp_path / "single.c3d")
    assert take.trajectories().shape == (1, 17, 3)
    assert (tmp_path / "single.c3d").stat().st_size > 512


@pytest.mark.parametrize("layout,label", [("body17", "LWrist"), ("arkit91", "left_hand_joint")])
def test_live_points_and_recording_share_one_source(monkeypatch, layout, label):
    from asMagic import MocapSubscriber, subscribe
    import asmagic.usb

    raw = message(x=1)
    raw.joints["left_hand_joint"].ClearField("rotation")
    packets = [raw.SerializeToString(), message(50.1, x=2).SerializeToString()]
    reset = message(50.2)
    reset.session_id = "different"
    packets.append(reset.SerializeToString())

    class Reader:
        def __init__(self, *args):
            assert args == ("usb", 8100, 120, False)
            self.closed = False

        def read(self, timeout):
            return packets.pop(0)

        def close(self):
            self.closed = True

    monkeypatch.setattr(asmagic.usb, "USBPortReader", Reader)
    space = MocapSpace(layout=layout, origin_m=(0.5, 0, 0), yaw_deg=90)
    take = MocapTake(space=space, rate_hz=10)
    with subscribe("mocap", transport="usb", take=take) as receiver:
        assert isinstance(receiver, MocapSubscriber)
        device = receiver._usb
        assert receiver.decode(packets[0]).labels == space.labels and not len(take)
        first = receiver.receive(timeout=1000)
        second = next(receiver.stream())
        np.testing.assert_allclose(first.position_mm(label), [500, 0, 0], atol=1e-6)
        assert first.rotation_xyzw(label) is None
        assert second.rotation_xyzw(label).shape == (4,)
        with pytest.raises(ValueError, match="origin changed"):
            next(receiver)
        assert len(take) == 2
        np.testing.assert_allclose(take.trajectories(), [first.positions_mm, second.positions_mm])
    assert device.closed
    with pytest.raises(StopIteration):
        receiver.receive(timeout=0)


def test_live_untracked_and_invalid_options():
    from asmagic import MocapSubscriber

    with pytest.raises(ValueError, match="space"):
        MocapSubscriber("usb", space=MocapSpace(), take=MocapTake())
    with MocapSubscriber("127.0.0.1") as receiver:
        m = message()
        m.tracked_joints["left_hand_joint"] = False
        sample = receiver.decode(m.SerializeToString())
        assert sample.position_mm("LWrist") is None
        assert sample.rotation_xyzw("LWrist") is None
        assert receiver.received_frames == 0
        with pytest.raises(ValueError, match="positions_mm"):
            receiver.stream(plot=True)
