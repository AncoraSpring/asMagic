# asMagic Python SDK

Receive camera, depth, motion, controller, and tracking streams from the [asMagic iPhone app](https://apps.apple.com/app/id6661033548). The SDK also provides iPhone and iPad coordinate frames, RGB axis markers, and calibration cubes for MuJoCo and 3D printing.

[![CI](https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml/badge.svg)](https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml) [![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE) · [简体中文](README.zh-CN.md)

## Install

Use Python 3.10 or later in a virtual environment. Installation from GitHub requires Git.

```bash
python -m pip install "asmagic @ git+https://github.com/AncoraSpring/asMagic.git@v1.3.0"
```

## Receive a stream

On your iPhone, select **Camera + AR** in **Stream**, enable **AR Data** in **Send settings**, and keep the app open. USB requires asMagic 3.2 or later. Plug in the iPhone with a data cable and trust the computer. For Wi-Fi, use the iPhone’s IP address in place of `"usb"`.

```python
from asMagic import ARDataSubscriber

with ARDataSubscriber("usb") as receiver:
    frame = receiver.receive(timeout=3000)
    if frame is not None:
        print(frame.timestamp)
```

The timeout is in milliseconds. See the [streaming quick start](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/quick-start) for connection setup and the [runnable Wi-Fi and USB examples](examples/documentation/README.md) for individual streams. Existing `asmagic` imports and the `asmagic` and `asmagic-test` commands remain available.

## Use the geometry modules

```python
import asMagic as am

phone = am.Device.DeviceFrames("iPhone17Pro", orientation="portrait")
print(phone.transform(target="01", source="11").translation)  # meters

triad = am.Triad.AsTriad(size=20)  # origin sphere diameter in mm
cube = am.Cube.AsCube.from_marker_design("blade34")  # 34 mm between planar faces
cube.export_stl("cube.stl")
cube.export_marker_svg("markers.svg")
```

You can also use `from asMagic import Device, Triad, Cube`.

| Module | Reference |
| --- | --- |
| `Device` | [Device coordinate standard and model catalog](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/device-coordinate-standard) |
| `Triad` | [Coordinate frames, MuJoCo overlays, and print export](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/astriad) |
| `Cube` | [Calibration cubes, ArUco face labels, and view controls](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/ascube) |

Native MuJoCo viewers need a desktop OpenGL context. STL and MJCF export can run without opening a viewer. Use `asTriad --help` or `ascube --help` for command-line options.

## Contributing

See [Contributing](CONTRIBUTING.md) for local tests and example maintenance. See [MIT](LICENSE) for licensing.
