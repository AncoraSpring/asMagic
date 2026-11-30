import subprocess
import sys

import pytest


def test_stream_imports_do_not_initialize_simulation(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", """
import sys
import asMagic as am
import asmagic
import asDevice
from asMagic import ARDataSubscriber, Device, asDevice as bundled_device

assert ARDataSubscriber is am.ARDataSubscriber is asmagic.ARDataSubscriber
assert am.__version__ == asmagic.__version__
assert Device is am.Device is bundled_device
assert asDevice.DeviceFrames is Device.DeviceFrames
assert 'mujoco' not in sys.modules
"""],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_bundled_modules_and_resources():
    import asCube
    import asDevice
    import asMagic as am
    import asTriad
    from asMagic import Cube, Device, Triad
    from asmagic.Cube.demo import AsTriad as CubeTriad

    assert am.Device is am.asDevice is Device
    assert am.Triad is am.asTriad is Triad
    assert am.Cube is am.asCube is Cube
    assert asDevice.DeviceFrames is Device.DeviceFrames
    assert asTriad.AsTriad is Triad.AsTriad is CubeTriad
    assert asCube.AsCube is Cube.AsCube
    assert asCube.ViewCube is Cube.ViewCube
    phone = asDevice.DeviceFrames("iPhone17Pro", orientation="portrait")
    assert phone.transform("01", "11").translation == pytest.approx(
        (0.021555, 0.041395, -0.01318)
    )
    assert asTriad.AsTriad(size=20).world_diameter() == pytest.approx(0.02)
    cube = asCube.AsCube.from_marker_design("blade34")
    assert cube.spec.size == 34
    assert {face.id for face in cube.marker_layout.faces} == set(range(100, 106))
