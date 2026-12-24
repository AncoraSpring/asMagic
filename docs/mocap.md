# Single-iPhone motion capture

Record a person with ARKit and open the estimated 3D joint trajectories in a C3D reader. For a Vicon workflow, start with the C3D point file or compare the trajectory CSV with your analysis software's column layout. The iPhone supplies estimated joint centers. They have different locations and meanings from physical skin markers. This export does not implement Vicon DataStream, Plug-in Gait or a calibrated Vicon subject model.

## Record a take

On a supported iPhone, open **Body tracking** in asMagic. In **Body tracking settings**, choose **ARKit** and turn on **Data streaming**. Streaming requires access to that feature. Keep one person in view and the app in the foreground. Set the world origin before recording if you need a specific zero point.

Install the Python SDK on your computer, then replace the example IP address with the iPhone's address on the same network.

```bash
python -m pip install "asmagic>=1.9.0"
asmagic-mocap 192.168.1.100 walk01 --seconds 10
```

For a trusted [USB connection](USB.md), replace the IP address with `usb`. The command waits up to 15 seconds for the first tracked point. Recording starts at that point. Press Ctrl+C to save a shorter take. Use a new directory for each recording.

| File in walk01 | Contents |
| --- | --- |
| motion.c3d | Floating-point XYZ trajectories in millimeters. No analog channels or rotations. |
| trajectories.csv | Vicon-style Trajectories section with rate, Body-prefixed labels, Frame, Sub Frame, XYZ and units. Frame 1 is the first sample. |
| samples.csv | Original source times, tracking state, validity, joint coordinates and joint-to-lab quaternions before resampling. |
| metadata.json | World ID, axes, origin, rotation matrix, native joint names, sampling settings and missing point count. Keep this with the C3D file. |

The default `body17` layout includes Hips, Spine, Neck, Head, Jaw and both shoulders, elbows, wrists, hips, knees and ankles. Use `--layout arkit91` for all 91 native node labels. Auxiliary, face and finger nodes can remain empty when ARKit does not track them. The 17-point layout uses the same joint selection as the asMagic multi-view export. A matching label does not establish a common physical origin between systems.

## Subscribe to live points

Use the same iPhone setup over Wi-Fi, Ethernet or USB. Press Ctrl+C to stop.

```python
from asMagic import MocapSubscriber

HOST = "192.168.1.100"  # Or "usb".

try:
    with MocapSubscriber(HOST) as stream:
        for sample in stream:
            wrist = sample.position_mm("LWrist")
            if wrist is None:
                print("Left wrist unavailable", sample.tracking_state)
                continue
            print(sample.source_timestamp, "LWrist (mm)", wrist)
except KeyboardInterrupt:
    pass
```

`subscribe("mocap", HOST)` opens the same receiver. For a timed read, `stream.receive(timeout=1000)` returns `None` after one second without a frame. A frame can arrive with no tracked points. Use `sample.rotation_xyzw("LWrist")` to check the joint orientation separately. Check `session_id` before comparing readings across frames.

Live readings keep the source clock. `LWrist` identifies the same estimated point in Python, C3D and the `Body:LWrist` trajectory columns. Vicon projects can have different point labels and lab axes. Check your project mapping before comparing data.

Each `MocapFrame` contains `labels`, `positions_mm` (N × 3), `rotations_xyzw` (N × 4), `valid` (position mask), `tracking_state`, `source_timestamp` and `session_id`. Missing values are NaN in arrays. Check rotation availability separately with `numpy.isfinite`. In the 91-node layout the left wrist label is `left_hand_joint`.

To record the readings, create `take = MocapTake(space=MocapSpace(), rate_hz=30)` and use `MocapSubscriber(HOST, take=take)`. The receiver queues packets in order and appends each received sample from the first valid point. Call `take.export("walk02")` after closing the stream. The take stays in memory until export. If you already have an ARKit receiver, pass raw frames to `space.convert(frame)` for live use or `take.add(frame)` for recording. Use only one receiver.

## Align the axes

The default is right-handed, +X forward, +Y left, +Z up. In ARKit world coordinates the reference forward direction is −Z, independent of where the person faces or where the phone points later. A meter along ARKit +X maps to −1000 mm along lab Y. A meter up maps to +1000 mm along lab Z.

For a different level lab frame, supply its origin in the current ARKit world in meters and a yaw correction in degrees. For example, `--origin-m 0.2 0.0 -1.0 --yaw-deg 90` first subtracts the origin, then rotates the converted points 90° about +Z, taking +X toward +Y. The Python equivalent is `MocapSpace(origin_m=(0.2, 0, -1), yaw_deg=90)`. If the app already set the desired zero, leave the SDK origin at zero. Confirm the zero, axes and scale against known lab points before comparing sessions. The default zero can be above the floor.

For ARKit world point **p** and selected origin **o**, let **d** = **p** − **o**. The result is 1000 × Rz(yaw) × [−dz, −dx, dy]. The SDK first applies the body's world transform to each model-space joint. The ARKit scale estimate is never applied a second time. Rotations map the original joint-local axes into lab axes, in x, y, z, w order. These axes depend on the source skeleton.

## Timing and missing data

The grid starts at the first tracked point's monotonic ARKit time. Frame n corresponds to `first_source_s + (n - 1) / rate_hz`. The default 30 Hz is an output rate. Change it with `--rate` (1–240). The grid stops at the last tick within the recording. Linear interpolation requires valid endpoints on adjacent packets at most 100 ms apart. A missing flag, an untracked point, a tracking interruption or a longer gap leaves missing positions. C3D uses negative residuals for missing points and zero for processed points. CSV leaves missing fields empty. A zero residual carries no accuracy estimate.

If the origin changes, source time goes backwards, tracking stops without a timestamp or the take exceeds 65,535 output frames, start another take. The CLI saves the previous samples as a partial take and exits with a nonzero status. The Python API raises ValueError and retains earlier samples for export. Avoid switching people in a take. ARKit does not provide persistent identity here.
