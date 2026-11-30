<h1 align="center">
  <img src="docs/assets/sdk-banner.png" alt="asMagic Python SDK">
</h1>

<p align="center">Stream iPhone sensors, work with device coordinates, and build geometry for MuJoCo and 3D printing.</p>

<p align="center">
  <a href="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml/badge.svg"></a>
  <a href="#quick-start"><img alt="Python 3.10 and later" src="https://img.shields.io/badge/Python-3.10%2B-385b91?logo=python&amp;logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/License-MIT-397161"></a>
</p>

<p align="center">
  <a href="#quick-start"><strong>Quick start</strong></a> ·
  <a href="#modules">Modules</a> ·
  <a href="examples/documentation/README.md">Examples</a> ·
  <a href="README.zh-CN.md">简体中文</a>
</p>

## Quick start

Install in a virtual environment with Python 3.10 or later and Git.

```bash
python -m pip install "asmagic @ git+https://github.com/AncoraSpring/asMagic.git@v1.4.0"
```

Query an iPhone frame, export RGB axes for MuJoCo, and generate a printable calibration cube.

```python
import asDevice
import asTriad
import asCube

phone = asDevice.DeviceFrames("iPhone17Pro", orientation="portrait")
print(phone.transform(target="01", source="11").translation)  # meters

asTriad.export_mjcf("axes.xml", size=20)  # origin sphere diameter in mm

cube = asCube.AsCube.from_marker_design("blade34")
cube.export_stl("cube.stl")
cube.export_marker_svg("markers.svg")
```

You can also import all three with `from asMagic import asDevice, asTriad, asCube`. Native MuJoCo viewers require a desktop OpenGL context. The exports above run headlessly.

## Modules

| Import | Use it to | Guide |
| --- | --- | --- |
| `asMagic` | Receive camera, depth, motion, controller, and tracking streams | [Stream examples](examples/documentation/README.md) |
| `asDevice` | Look up iPhone and iPad frames and transform coordinates | [Device coordinate standard](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/device-coordinate-standard) |
| `asTriad` | Draw RGB coordinate axes in MuJoCo and export them for printing | [asTriad guide](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/astriad) |
| `asCube` | Generate ArUco calibration cubes and add MuJoCo view controls | [asCube guide](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/ascube) |

## Receive a stream

In the [asMagic iPhone app](https://apps.apple.com/app/id6661033548), select **Camera + AR** in **Stream**, enable **AR Data** in **Send settings**, and keep the app open. For USB, use asMagic 3.2 or later, connect a data cable, and trust the computer. For Wi-Fi, join the same network and pass the iPhone’s IP address in place of `"usb"`.

```python
from asMagic import ARDataSubscriber

with ARDataSubscriber("usb") as receiver:
    frame = receiver.receive(timeout=3000)  # milliseconds
    if frame is not None:
        print(frame.timestamp)
```

See [USB setup](docs/USB.md) for host requirements and [Wi-Fi and USB examples](examples/documentation/README.md) for individual streams. Use `asmagic-test` for connection diagnostics.

## Contributing

See [Contributing](CONTRIBUTING.md) for local tests and example maintenance, and [Changelog](CHANGELOG.md) for release history.
