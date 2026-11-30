import subprocess
import sys

import pytest


def test_stream_imports_do_not_initialize_simulation(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", """
import sys
import asMagic as am
import asmagic
from asMagic import ARDataSubscriber, Device

assert ARDataSubscriber is am.ARDataSubscriber is asmagic.ARDataSubscriber
assert am.__version__ == asmagic.__version__
assert Device is am.Device
assert 'mujoco' not in sys.modules
"""],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_bundled_modules_and_resources():
    import asMagic as am
    from asMagic import Cube, Device, Triad
    from asmagic.Cube.demo import AsTriad as CubeTriad

    assert am.Device is Device
    assert am.Triad is Triad
    assert am.Cube is Cube
    assert CubeTriad is Triad.AsTriad
    phone = Device.DeviceFrames("iPhone17Pro", orientation="portrait")
    assert phone.transform("01", "11").translation == pytest.approx(
        (0.021555, 0.041395, -0.01318)
    )
    assert Triad.AsTriad(size=20).world_diameter() == pytest.approx(0.02)
    cube = Cube.AsCube.from_marker_design("blade34")
    assert cube.spec.size == 34
    assert {face.id for face in cube.marker_layout.faces} == set(range(100, 106))
