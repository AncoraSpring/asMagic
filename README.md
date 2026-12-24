<h1 align="center">
  <img src="docs/assets/sdk-banner.png" alt="asMagic Swift and Python SDK">
</h1>

<p align="center">
  <strong>Spatial capture and live sensor streaming for robotics and computer vision.</strong><br>
  Available on iPhone, iPad, and Mac.
</p>

<p align="center">
  <a href="https://apps.apple.com/app/id6661033548"><img src="docs/assets/app-store-badge.svg" alt="Download asMagic on the App Store" height="40"></a>
</p>

<p align="center"><a href="https://doc.ancoraspring.com/asmagic">Documentation</a></p>

<p align="center">
  <a href="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml/badge.svg"></a>
  <a href="#quick-start"><img alt="Python 3.10 and later" src="https://img.shields.io/badge/Python-3.10%2B-385b91?logo=python&amp;logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/License-MIT-397161"></a>
</p>

## asMagic app

- **Capture and track.** Use a supported iPhone to record RGB video, depth, camera pose, and motion, or to track bodies, hands, and faces.
- **Stream live data.** Send camera, motion, and tracking data to a computer over Wi-Fi, Ethernet, or USB.
- **Connect devices and robots.** Use Dashboard on iPhone or iPad to configure nearby sensors, or use iPhone motion to control a supported Universal Robots arm.

## What this repository provides

| What you want to do | Where to start |
| --- | --- |
| Receive live video, depth, camera pose, motion, tracking, or controller input from the app. | [Python stream receivers](#receive-a-stream) |
| Read live ARKit points with `MocapSubscriber` and record the same labels and millimeter coordinates. | [C3D, CSV and live Python readings](docs/mocap.md) |
| Locate a screen or camera cover relative to a device body and transform points between reference frames. | `asDevice` · [Python](#asdevice) · [Swift](#swift-packages) |
| Add labeled XYZ axes to a robot simulation or a native 3D scene. | `asTriad` · [MuJoCo with Python](#astriad) · [RealityKit with Swift](#swift-packages) |
| Export a printable calibration cube and ArUco marker sheet, or add a view cube to a simulation. | `asCube` · [Python](#ascube) |

## Quick start

Use Python 3.10 or later. Install the [asmagic package from PyPI](https://pypi.org/project/asmagic/) for the stream receivers, asTriad, asDevice, and asCube.

```bash
python -m pip install "asmagic>=1.7.0"
```

Query a device frame, export RGB axes for MuJoCo, and create a printable calibration cube. This example runs without an iPhone or a graphics window.

```python
from asMagic import asTriad, asDevice, asCube

phone = asDevice.DeviceFrames("iPhone17Pro", orientation="portrait")
print(phone.transform(target="01", source="11").translation)  # meters

asTriad.export_mjcf("axes.xml", size=20)  # origin sphere diameter in mm

cube = asCube.AsCube.from_marker_design("blade34")
cube.export_stl("cube.stl")
cube.export_marker_svg("markers.svg")
```

## Receive a stream

In the [asMagic iPhone app](https://apps.apple.com/app/id6661033548), select **Camera + AR** in **Stream**, enable **AR Data** in **Send settings**, and keep the app open. For Wi-Fi or Ethernet, replace `"usb"` with the iPhone’s network IP address. For USB, use asMagic 3.2 or later, connect a data cable, and trust the computer. Follow the [connection quick start](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/quick-start) for host setup and device selection.

```python
from asMagic import ARDataSubscriber

with ARDataSubscriber("usb") as receiver:
    frame = receiver.receive(timeout=3000)  # milliseconds
    if frame is not None:
        print(frame.timestamp)
```

### Available data

| Data and Python entry point | What you can read |
| --- | --- |
| [Camera video](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/camera-data-receiving-examples) · `CameraDataSubscriber` | RGB frames from the selected lens, orientation, image dimensions, frame IDs, and JPEG or HEVC payloads. Read decoded arrays, preview upright images, or save frames. |
| [AR and depth](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/ar-data-receiving-examples) · `ARDataSubscriber` | RGB, depth and confidence when available, camera intrinsics, pose matrices, velocity, and shared-world metadata. |
| [iPhone IMU](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/imu-data-receiving-examples) · `IMUDataSubscriber` | Accelerometer, gyroscope, magnetometer, gravity, and user acceleration. Check presence flags for individual sensors. |
| [Controllers](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/joystick-receiving-example) · `JoystickDataSubscriber` | Sticks, named buttons, triggers, D-pad, and available motion, battery, and connection state. |
| [3D body](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/body-tracking) · `BodyTrackingDataSubscriber`, `ARBodyDataSubscriber` | ARKit’s 91-joint skeleton or MediaPipe’s 33-landmark, multi-person output. Read named joints, confidence, person IDs, and available coordinate spaces. See the [joint catalog](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/body-tracking/body-joint-catalog). |
| [2D upper body](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/upper-body-tracking) · `BodyPoseDataSubscriber` | Upper-body landmarks, relative joint positions and angles, confidence, and detection FPS. |
| [Hands](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/hand-tracking) · `HandPoseDataSubscriber` | Left and right hands, up to 21 named joints per hand, confidence, pixel coordinates, and fixed-layout arrays for analysis. |
| [Face](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/face-and-hand-tracking) · `FaceDataSubscriber` | Face location and landmarks. TrueDepth frames can include a metric mesh and 52 blendshapes. Vision frames provide 2D landmarks. |
| [AirPods motion](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/airpods-and-gripper) · `AirPodsDataSubscriber` | Head rotation as an x, y, z, w quaternion and its source timestamp. |
| [Apple Watch motion](docs/api.md#watch-http-interface) · `WatchIMUReceiver` | Attitude, rotation rate, gravity, and acceleration. Receive HTTP batches or iterate samples. The [iPhone USB relay](docs/device-testing.md#usb-device-checks) also carries Watch batches. |
| [Gripper data](docs/protocols.md#controller-motion-and-gripper) · `ClawDataSubscriber` | Gripper angle and optional motor data for the first or second gripper. |

Earlier senders are supported through `FaceAndHandTrackingDataSubscriber`, `MagiClawDataSubscriber`, and `LegacyWatchDataSubscriber`. [Compatibility APIs](docs/api.md#raw-and-legacy-apis) · [Wire protocol reference](docs/protocols.md)

### Processing and diagnostics

| Task | SDK support |
| --- | --- |
| Receive and decode | Read one frame, iterate, or run a callback per frame. Use `subscribe()` to select by name, inspect a frame’s original Protobuf, or decode a saved payload. Use `ProtobufSubscriber` with an explicit schema for raw messages. [Python API reference](docs/api.md) |
| Preview and plot | Display RGB and depth, show body, hand, and face tracks with `TrackingPlotter`, or open the dedicated `HandTrackingWindow`. Save a figure in a headless environment. [Plotting API](docs/api.md#optional-tracking-plots) |
| Discover USB devices | List devices and check the host USB service in Python with `usb_devices()` and `usb_status()`. Use the `asmagic usb` CLI to list a UDID, diagnose, or set up the connection. [USB setup and device selection](docs/USB.md) |
| Exchange USB data | Use `USBConnection` to publish JSON, JPEG, or binary data, receive packets, and exchange acknowledged commands with the app. [Duplex USB examples](docs/USB.md#send-data-and-receive-acknowledged-commands) |
| Test an app stream | Use `asmagic-test` for guided Wi-Fi and USB checks, image and tracking previews, and JSON reports with frame counts and decode errors. [Command-line guide](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/command-line) |

Run the [Wi-Fi and USB examples](examples/documentation/README.md) or use the [troubleshooting guide](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/troubleshooting-and-compatibility) to diagnose a connection or missing field.

## Modules

### asDevice

Device coordinates for 30 iPhone Pro, iPhone Pro Max, and iPad Pro models. The catalog records model revisions, nominal dimensions, and the sources for those dimensions. [Coordinate standard](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard) · [Model reference](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard/models)

- Use `DeviceFrames` to resolve body, screen, and camera-cover references in the current display orientation. Convert UI pixels to a physical display frame using the actual canvas size.
- Compose and invert rigid `Transform` values, map points and directions, and track known or unresolved links with `FrameGraph`.
- Use `DeviceWorld` to relate several tracked devices in one coordinate space. Keep the world fixed at the initial reference pose or let it follow the reference device.
- Build rays and frusta with calibrated `CameraIntrinsics`. Generate a MuJoCo body with reference sites using `mujoco_body_xml()`. Camera-cover dimensions describe mechanical references. Optical alignment requires the camera calibration for the physical device.

### asTriad

Parametric RGB coordinate frames for MuJoCo. The sphere marks the origin. Frame placement uses meters and the sphere diameter is specified in millimeters. [asTriad guide](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad)

- Place frames at fixed poses or attach them to MuJoCo bodies, geoms, and sites with local offsets and rotations. Resize a frame, toggle individual axes, and control labels while it is displayed. [Placement and attachment](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/simulation)
- Display multiple frames in an existing viewer with `TriadOverlay` or use the installed `asTriad` viewer and its attachment demo. [Viewer setup](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/quick-start) · [Robot examples](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/examples)
- Export STL in millimeters for printing or MJCF in meters for MuJoCo. Select the positive axes to include. [Print export](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/printing)

```python
from asMagic import asTriad

frame = asTriad.AsTriad(size=20)
frame.set_label("Tool tip", subtitle="Tracked pose")
```

`TriadOverlay` shows the label in the MuJoCo viewer. To render it elsewhere, use `frame.label_anchor(camera_up)` for its text and world-space anchor.

### asCube

Printable calibration geometry and MuJoCo camera navigation. Cube size is the distance between opposite planar faces, in millimeters. [asCube guide](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube)

- Configure the rounded cube, corner flats, insert seats, and diagonal access bores with `CubeSpec`. Build a mesh, export a printable STL, or export a self-contained MJCF scene. [3D printing](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/printing)
- Use the `blade34` ArUco preset or load a custom `MarkerLayout`. Export marker IDs, the marker-to-cube transforms and corners as JSON, or an SVG label sheet to print at actual size. Toggle marker visibility in MuJoCo. [ArUco markers](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/markers)
- Add `ViewCube` to a simulation for click-to-snap views and drag-to-orbit controls. Use `Viewer` to open an MJCF scene or integrate an active MuJoCo model. The `ascube` command also supports orthographic views, PNG screenshots, and headless exports. [MuJoCo integration](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/simulation) · [Cube quick start](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/quick-start)

Native MuJoCo views require a desktop OpenGL context. Geometry exports run headlessly.

## Swift packages

In Xcode, choose **File → Add Package Dependencies**, enter `https://github.com/AncoraSpring/asMagic.git`, and select **Up to Next Major Version** from **1.7.0**. Add the product your target uses.

| Swift product | Use |
| --- | --- |
| `asDevice` | Resolve model frames, transform coordinates between devices, and work with shared spaces. |
| `asTriad` | Place and customize native RGB coordinate frames in RealityKit. |

These products run on iOS 15+, macOS 12+, and visionOS 1+, and require Xcode 15 or later. The [Swift installation guide](swift/README.md) includes SwiftPM and code examples. Download the [Swift-only source package](https://github.com/AncoraSpring/asMagic/releases/download/v1.7.0/asMagic-Swift-1.7.0.zip) to add it locally in Xcode.

## Contributing

See [Contributing](CONTRIBUTING.md) for local tests and example maintenance, and [Changelog](CHANGELOG.md) for release history. The source is available under the [MIT license](LICENSE).
