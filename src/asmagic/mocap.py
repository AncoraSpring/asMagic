"""Single-iPhone ARKit motion in a right-handed, Z-up laboratory frame."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
import time
import warnings

import numpy as np

from ._subscriber import DEFAULT_TIMEOUT, Subscriber
from .arBodyDataSubscriber import DEFAULT_PORT

from asmagic import (ARBodyDataSubscriber, ARBodyFrame, BODY_JOINT_NAMES,
                     BodyTrackingFrame, BodyTrackingModel)

# Match asMagic.arkit-body-17.v1. Labels denote estimated joint centers.
_BODY17 = {
    "Hips": "hips_joint", "Spine": "spine_4_joint", "Neck": "neck_1_joint",
    "Head": "head_joint", "LShoulder": "left_arm_joint", "LElbow": "left_forearm_joint",
    "LWrist": "left_hand_joint", "RShoulder": "right_arm_joint",
    "RElbow": "right_forearm_joint", "RWrist": "right_hand_joint",
    "LHip": "left_upLeg_joint", "LKnee": "left_leg_joint", "LAnkle": "left_foot_joint",
    "RHip": "right_upLeg_joint", "RKnee": "right_leg_joint", "RAnkle": "right_foot_joint",
    "Jaw": "jaw_joint",
}


def _compose(a, b):
    """Hamilton product, xyzw. b may be a row array."""
    v = a[3] * b[..., :3] + b[..., 3:] * a[:3] + np.cross(a[:3], b[..., :3])
    w = a[3] * b[..., 3] - b[..., :3] @ a[:3]
    return np.concatenate((v, w[..., None]), axis=-1)


@dataclass(frozen=True)
class MocapFrame:
    """One source sample. Missing or untracked joints have NaN coordinates."""
    source_timestamp: float
    session_id: str
    tracking_state: str
    labels: tuple[str, ...]
    positions_mm: np.ndarray
    rotations_xyzw: np.ndarray
    valid: np.ndarray

    def position_mm(self, label: str) -> np.ndarray | None:
        i = self.labels.index(label)
        return self.positions_mm[i] if self.valid[i] else None

    def rotation_xyzw(self, label: str) -> np.ndarray | None:
        """Return the joint-to-lab quaternion, or None when unavailable."""
        q = self.rotations_xyzw[self.labels.index(label)]
        return q if np.isfinite(q).all() else None


class MocapSpace:
    """Convert native ARKit world meters into forward/left/up millimeters."""

    def __init__(self, *, layout="body17", origin_m=(0, 0, 0), yaw_deg=0.0):
        if layout not in ("body17", "arkit91"):
            raise ValueError("layout must be body17 or arkit91")
        self.layout = layout
        mapping = _BODY17 if layout == "body17" else {n: n for n in BODY_JOINT_NAMES}
        self.labels = tuple(mapping)
        self.joint_names = tuple(mapping.values())
        self.origin_m = np.array(origin_m, dtype=float, copy=True)
        self.yaw_deg = float(yaw_deg)
        if (self.origin_m.shape != (3,) or not np.isfinite(self.origin_m).all()
                or not math.isfinite(self.yaw_deg)):
            raise ValueError("Provide three finite origin coordinates and a finite yaw")
        angle = math.radians(self.yaw_deg)
        c, s = math.cos(angle), math.sin(angle)
        self.world_to_lab = np.array([[s, 0, -c], [-c, 0, -s], [0, 1, 0]])
        yaw = np.array([0, 0, math.sin(angle / 2), math.cos(angle / 2)])
        self._q = _compose(yaw, np.array([0.5, -0.5, -0.5, 0.5]))
        self.origin_m.setflags(write=False)
        self.world_to_lab.setflags(write=False)

    def convert(self, frame: ARBodyFrame | BodyTrackingFrame) -> MocapFrame:
        """Use the world anchor once. Retain each joint's ARKit local axes."""
        if isinstance(frame, BodyTrackingFrame):
            if frame.model != BodyTrackingModel.ARKIT or len(frame.people) > 1:
                raise ValueError("Select ARKit for single-iPhone motion capture")
            body = frame.people[0] if frame.people else None
            session = frame.world_frame_id
        elif isinstance(frame, ARBodyFrame):
            body = frame
            session = frame.session_id
        else:
            raise TypeError("Expected an ARBodyFrame or ARKit BodyTrackingFrame")
        n = len(self.labels)
        p = np.full((n, 3), np.nan)
        q = np.full((n, 4), np.nan)
        valid = np.zeros(n, dtype=bool)
        sample = MocapFrame(frame.source_timestamp, session, frame.tracking_state,
                            self.labels, p, q, valid)
        if frame.tracking_state != "tracking":
            if frame.tracking_state not in {"limited", "searching", "interrupted", "unavailable", "failed"}:
                raise ValueError("Unknown ARKit tracking state")
            return sample
        if body is None or body.body_transform is None or not session:
            raise ValueError("ARKit world anchor or session ID missing. Check the iPhone stream")
        anchor = body.body_transform
        if not np.isfinite(anchor.position).all():
            raise ValueError("Invalid body origin")
        skeleton = body.skeleton()
        if isinstance(body, ARBodyFrame):
            rows = {name: i for i, name in enumerate(skeleton.names)}
        else:
            rows = {body.joints[name].native_name: i for i, name in enumerate(skeleton.names)
                    if name in body.joints}
        indices = np.array([rows.get(name, -1) for name in self.joint_names])
        selected = indices >= 0
        idx = indices[selected]
        valid[selected] = (skeleton.valid[idx] & skeleton.tracked[idx]
                           & np.isfinite(skeleton.positions[idx]).all(axis=1))
        # The SDK's low-level decoder supplies a zero vector for absent submessages.
        if frame.protobuf is not None:
            if not frame.protobuf.body_transform.HasField("position"):
                raise ValueError("Missing ARKit world position")
            for i in np.flatnonzero(valid):
                name = self.joint_names[i]
                if name not in frame.protobuf.joints or not frame.protobuf.joints[name].HasField("position"):
                    valid[i] = False
        basis = self.world_to_lab @ anchor.matrix[:3, :3]
        offset = self.world_to_lab @ (anchor.position - self.origin_m)
        p[valid] = 1000 * (skeleton.positions[indices[valid]] @ basis.T + offset)
        r = skeleton.rotations[indices[valid]].astype(float)
        norms = np.linalg.norm(r, axis=1)
        good = np.isfinite(norms) & (norms > 1e-8)
        world_q = _compose(self._q, anchor.rotation.astype(float))
        q[np.flatnonzero(valid)[good]] = _compose(
            world_q / np.linalg.norm(world_q), r[good] / norms[good, None])
        return sample


class MocapTake:
    """One continuous ARKit world. Use a new take after resetting the origin."""

    def __init__(self, *, space: MocapSpace | None = None, rate_hz=30, max_gap_s=0.1):
        self.space = space or MocapSpace()
        if type(rate_hz) is not int or not 1 <= rate_hz <= 240:
            raise ValueError("rate_hz must be an integer from 1 to 240")
        if not math.isfinite(max_gap_s) or max_gap_s <= 0:
            raise ValueError("max_gap_s must be finite and positive")
        self.rate_hz = rate_hz
        self.max_gap_s = max_gap_s
        self._samples: list[MocapFrame] = []

    def __len__(self):
        return len(self._samples)

    @property
    def duration_s(self):
        return (self._samples[-1].source_timestamp - self._samples[0].source_timestamp
                if self._samples else 0.)

    def add(self, frame: ARBodyFrame | BodyTrackingFrame) -> MocapFrame:
        """Return the live reading and retain it from the first valid point onward."""
        return self._retain(self.space.convert(frame))

    def _retain(self, sample: MocapFrame) -> MocapFrame:
        if not self._samples and not sample.valid.any():
            return sample
        if self._samples and sample.session_id != self._samples[0].session_id:
            raise ValueError("World origin changed. Export this take and start another")
        t = sample.source_timestamp
        if not math.isfinite(t) or t < 0:
            raise ValueError("Invalid ARKit source timestamp")
        if not t and sample.tracking_state != "tracking":
            # Interrupt notifications without an ARFrame carry no capture time.
            raise ValueError("Tracking interrupted without a timestamp. Start a new take")
        if self._samples:
            if t <= self._samples[-1].source_timestamp:
                raise ValueError("ARKit source times must increase")
            if (t - self._samples[0].source_timestamp) * self.rate_hz + 1e-7 >= 65535:
                raise ValueError("C3D frame limit reached. Start a new take")
        # Keep the take intact when callers retain the live reading.
        for array in (sample.valid, sample.positions_mm, sample.rotations_xyzw):
            array.setflags(write=False)
        self._samples.append(sample)
        return sample

    def trajectories(self) -> np.ndarray:
        """Fixed-rate (frames, labels, xyz) in mm. No extrapolation across gaps."""
        if not self._samples:
            raise ValueError("No tracked points. Keep one person in view and enable Data streaming")
        times = np.array([s.source_timestamp for s in self._samples], dtype=float)
        times -= times[0]
        points = np.stack([s.positions_mm for s in self._samples])
        ticks = np.arange(math.floor(times[-1] * self.rate_hz + 1e-7) + 1) / self.rate_hz
        out = np.full((len(ticks), *points.shape[1:]), np.nan)
        hi = np.searchsorted(times, ticks).clip(max=len(times) - 1)
        lo = (hi - 1).clip(min=0)
        nearest = np.where(abs(times[hi] - ticks) < abs(times[lo] - ticks), hi, lo)
        exact = abs(times[nearest] - ticks) <= 1e-8
        out[exact] = points[nearest[exact]]
        span = times[hi] - times[lo]
        blend = ~exact & (span > 0) & (span <= self.max_gap_s + 1e-9)
        start = points[lo[blend]]
        alpha = ((ticks[blend] - times[lo[blend]]) / span[blend])[:, None, None]
        # NaN in either bracket keeps that joint missing.
        out[blend] = start + alpha * (points[hi[blend]] - start)
        return out

    def write_c3d(self, path: str | Path):
        """Write a new C3D point file. Never overwrite a previous recording."""
        self._write_c3d(Path(path), self.trajectories())

    def _write_c3d(self, path, points):
        import c3d
        writer = c3d.Writer(point_rate=self.rate_hz, point_units="mm", point_scale=-1.)
        writer.set_point_labels(self.space.labels)
        writer.set_screen_axis("+X", "+Z")
        descriptions = ["Estimated ARKit joint / " + name for name in self.space.joint_names]
        packed, width = writer.pack_labels(descriptions)
        writer.point_group.add_str("DESCRIPTIONS", "Point sources", packed, width, len(descriptions))
        data = np.zeros((*points.shape[:2], 5), dtype=np.float32)
        data[:, :, :3] = np.nan_to_num(points)
        data[:, :, 3] = np.where(np.isfinite(points).all(axis=2), 0, -1)
        analog = np.empty((0, 0))
        writer.add_frames([(row, analog) for row in data])
        with path.open("xb") as handle, warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="No analog data found in file.", module="c3d.c3d")
            writer.write(handle)

    def export(self, directory: str | Path) -> Path:
        """Create a new directory containing C3D, trajectory CSV, source CSV and metadata."""
        points = self.trajectories()
        dest = Path(directory)
        dest.mkdir(parents=True, exist_ok=False)
        self._write_c3d(dest / "motion.c3d", points)
        with (dest / "trajectories.csv").open("x", newline="", encoding="utf-8") as f:
            csv_out = csv.writer(f)
            csv_out.writerow(["Trajectories"])
            csv_out.writerow([self.rate_hz])
            csv_out.writerow(["", "", *[s for label in self.space.labels
                                       for s in ("Body:" + label, "", "")]])
            csv_out.writerow(["Frame", "Sub Frame", *(["X", "Y", "Z"] * len(self.space.labels))])
            csv_out.writerow(["", "", *(["mm"] * (3 * len(self.space.labels)))])
            for i, row in enumerate(points, 1):
                csv_out.writerow([i, 0, *[f"{v:.6f}" if np.isfinite(v) else "" for v in row.flat]])
        with (dest / "samples.csv").open("x", newline="", encoding="utf-8") as f:
            csv_out = csv.writer(f)
            csv_out.writerow(["source_s", "state", "joint", "valid", "x_mm", "y_mm", "z_mm",
                              "qx", "qy", "qz", "qw"])
            for sample in self._samples:
                for i, label in enumerate(sample.labels):
                    values = (*sample.positions_mm[i], *sample.rotations_xyzw[i])
                    csv_out.writerow([sample.source_timestamp, sample.tracking_state, label,
                                      int(sample.valid[i]), *[v if np.isfinite(v) else "" for v in values]])
        meta = dict(schema="asMagic.arkit-trajectory.v1", session_id=self._samples[0].session_id,
                    layout=self.space.layout, joints=dict(zip(self.space.labels, self.space.joint_names)),
                    axes=["forward", "left", "up"], units="mm", rotation="joint-to-lab xyzw",
                    origin_arkit_m=self.space.origin_m.tolist(), yaw_deg=self.space.yaw_deg,
                    lab_from_world_rotation=self.space.world_to_lab.tolist(),
                    first_source_s=self._samples[0].source_timestamp, source_samples=len(self),
                    rate_hz=self.rate_hz, frames=len(points), max_gap_s=self.max_gap_s,
                    missing_points=int(np.isnan(points[:, :, 0]).sum()))
        (dest / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return dest


class MocapSubscriber(Subscriber[MocapFrame]):
    """Read one iPhone's ARKit stream in the same lab space used for export.

    By default keep only the newest packet. Pass a MocapTake to queue and
    retain the samples you receive, using that take's space. No resampling
    occurs until export. A timeout returns None, tracking loss returns a
    sample with a false position mask, and a discontinuity stops retention
    with ValueError so the earlier take can still be exported.
    """

    _message_type = ARBodyDataSubscriber._message_type

    def __init__(self, ip: str, *, space: MocapSpace | None = None,
                 take: MocapTake | None = None, port: int = DEFAULT_PORT,
                 hwm: int | None = None, conflate: bool | None = None,
                 verbose: bool = False):
        if take is not None and space is not None:
            raise ValueError("Configure space on the take when recording")
        self._take = take
        self.space = take.space if take is not None else (space or MocapSpace())
        if hwm is None:
            hwm = 120 if take is not None else 1
        if conflate is None:
            conflate = take is None
        super().__init__(ip, port, hwm, conflate, verbose)

    def decode(self, payload: bytes) -> MocapFrame:
        """Convert one saved packet without appending it to a recording."""
        return self.space.convert(ARBodyDataSubscriber.decode(payload))

    def get_frame(self, timeout: int = DEFAULT_TIMEOUT) -> MocapFrame | None:
        sample = super().get_frame(timeout)
        if self._take is None or sample is None:
            return sample
        # Keep time/session errors outside the recoverable wire decode path.
        return self._take._retain(sample)

    def stream(self, timeout=DEFAULT_TIMEOUT, on_frame=None, *, plot=False, plot_options=None):
        if plot:
            raise ValueError("Use positions_mm and valid to plot lab points")
        return super().stream(timeout, on_frame)


def main(argv=None):
    from zmq import ZMQError

    parser = argparse.ArgumentParser(description="Record one iPhone ARKit body stream as C3D and CSV.")
    parser.add_argument("host", help="iPhone IP, usb, or usb:UDID")
    parser.add_argument("directory", type=Path, help="New output directory")
    parser.add_argument("--seconds", type=float, default=10, help="Capture duration from first tracked point")
    parser.add_argument("--rate", type=int, default=30, help="Output samples per second")
    parser.add_argument("--layout", choices=("body17", "arkit91"), default="body17")
    parser.add_argument("--origin-m", nargs=3, type=float, default=(0, 0, 0), metavar=("X", "Y", "Z"))
    parser.add_argument("--yaw-deg", type=float, default=0, help="Rotate output around +Z in degrees")
    args = parser.parse_args(argv)
    if args.directory.exists():
        parser.error("Choose a new directory. Existing files will be preserved")
    if not 1 <= args.rate <= 240 or not 0 < args.seconds * args.rate < 65535:
        parser.error("Use 1–240 Hz and a positive duration with fewer than 65535 sample intervals")
    try:
        space = MocapSpace(layout=args.layout, origin_m=args.origin_m, yaw_deg=args.yaw_deg)
        take = MocapTake(space=space, rate_hz=args.rate)
    except ValueError as exc:
        parser.error(str(exc))
    print("Waiting for ARKit on port 8100. Press Ctrl+C to finish early.", flush=True)
    error = None
    try:
        with ARBodyDataSubscriber(args.host, hwm=120, conflate=False) as receiver:
            deadline = time.monotonic() + 15
            next_print = 0.
            while take.duration_s < args.seconds:
                frame = receiver.receive(timeout=250)
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError("Capture timed out. Check ARKit, Data streaming and the connection")
                if frame is None:
                    continue
                if frame.tracking_state in {"failed", "unavailable", "interrupted"}:
                    raise ValueError(f"ARKit {frame.tracking_state}. Restart Body tracking for a new take")
                sample = take.add(frame)
                if len(take) == 1:
                    deadline = now + args.seconds + 5
                if now >= next_print:
                    print(f"{take.duration_s:.2f} s  {sample.tracking_state}  "
                          f"{sample.valid.sum()}/{len(sample.labels)} points", flush=True)
                    next_print = now + 1
    except KeyboardInterrupt:
        if not len(take):
            return 130
    except (ValueError, OSError, RuntimeError, StopIteration, ZMQError) as exc:
        error = str(exc) or "Stream closed"
        print(error, file=sys.stderr)
    if not len(take):
        return 1
    try:
        path = take.export(args.directory)
    except (OSError, ValueError) as exc:
        print(f"Export failed: {exc}", file=sys.stderr)
        return 1
    print(f"{'Partial take' if error else 'Saved'} ({take.duration_s:.2f} s) in {path}")
    return 1 if error else 0


if __name__ == "__main__":
    raise SystemExit(main())
