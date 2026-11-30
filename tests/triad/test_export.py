"""Read actual exported STL files using an independent mesh implementation."""

import os
from pathlib import Path
import struct
import subprocess
import sys

import numpy as np
import pytest


pytest.importorskip("manifold3d")
trimesh = pytest.importorskip("trimesh")

from asmagic.Triad.export import export_stl


def load_stl(path):
    mesh = trimesh.load(path, force="mesh", process=True)
    assert isinstance(mesh, trimesh.Trimesh)
    return mesh


def face_component_count(mesh):
    """Count components by shared edges without optional graph dependencies."""
    parents = list(range(len(mesh.faces)))

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    owners = {}
    for index, face in enumerate(mesh.faces):
        for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
            edge = tuple(sorted((int(a), int(b))))
            if edge in owners:
                parents[root(index)] = root(owners[edge])
            else:
                owners[edge] = index
    return len({root(index) for index in range(len(mesh.faces))})


def test_binary_stl_is_one_closed_printable_solid_in_millimeters(tmp_path):
    output = tmp_path / "nested" / "triad-20mm.stl"
    result = export_stl(output, size=20)
    assert Path(result).resolve() == output.resolve()
    content = output.read_bytes()
    triangle_count = struct.unpack("<I", content[80:84])[0]
    assert len(content) == 84 + 50 * triangle_count

    mesh = load_stl(output)
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert mesh.volume > 0
    assert face_component_count(mesh) == 1
    assert np.all(mesh.area_faces > 1e-10)
    # STL stores raw millimeter coordinates: no meters conversion for slicers.
    np.testing.assert_allclose(mesh.bounds, [[-10, -10, 0], [80, 80, 90]], atol=1e-5)


def test_one_diameter_parameter_scales_lengths_and_volume(tmp_path):
    small = load_stl(export_stl(tmp_path / "small.stl", size=10))
    large = load_stl(export_stl(tmp_path / "large.stl", size=20))
    np.testing.assert_allclose(large.bounds, small.bounds * 2, atol=1e-5)
    assert large.volume / small.volume == pytest.approx(8, rel=1e-5)


@pytest.mark.parametrize(
    "axes, lower, upper",
    [
        ("x", [-5, -5, 0], [40, 5, 10]),
        ("z", [-5, -5, 0], [5, 5, 45]),
        ("XZ", [-5, -5, 0], [40, 5, 45]),
        ("", [-5, -5, 0], [5, 5, 10]),
    ],
)
def test_selected_axes_and_origin_only_export_as_single_solid(
    tmp_path, axes, lower, upper
):
    mesh = load_stl(export_stl(tmp_path / "selected.stl", size=10, axes=axes))
    np.testing.assert_allclose(mesh.bounds, [lower, upper], atol=1e-5)
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert face_component_count(mesh) == 1


def test_exported_cone_height_equals_its_base_diameter(tmp_path):
    diameter = 10
    mesh = load_stl(export_stl(tmp_path / "cone-profile.stl", size=diameter, axes="z"))
    # A Z-only frame rests on the ball, whose center is D/2 above the bed.
    # The compact head begins 3.2D along the 4D origin-to-tip axis.
    base_z = diameter * (0.5 + 3.2)
    ring = mesh.vertices[np.isclose(mesh.vertices[:, 2], base_z, atol=1e-5, rtol=0)]
    assert len(ring) >= 32
    base_diameter = 2 * np.linalg.norm(ring[:, :2], axis=1).max()
    height = mesh.bounds[1, 2] - base_z
    assert height == pytest.approx(base_diameter, rel=2e-6)
    assert height == pytest.approx(0.8 * diameter, rel=2e-6)


def test_exported_shaft_and_compact_head_have_balanced_physical_dimensions(tmp_path):
    diameter = 20
    mesh = load_stl(
        export_stl(tmp_path / "balanced-shaft.stl", size=diameter, axes="z")
    )
    # Measure a real transverse section away from both sphere and cone. The
    # Z-only frame's sphere center is D/2 above the build plate.
    lines = trimesh.intersections.mesh_plane(
        mesh,
        plane_normal=[0, 0, 1],
        plane_origin=[0, 0, diameter * (0.5 + 1.5)],
    )
    assert len(lines) >= 32
    points = lines.reshape(-1, 3)
    shaft_diameter = 2 * np.linalg.norm(points[:, :2], axis=1).max()
    assert shaft_diameter == pytest.approx(0.36 * diameter, rel=2e-6)
    # Measure the actual cone ring, since the sphere is now the widest part.
    base_z = diameter * (0.5 + 3.2)
    ring = mesh.vertices[np.isclose(mesh.vertices[:, 2], base_z, atol=1e-5, rtol=0)]
    head_diameter = 2 * np.linalg.norm(ring[:, :2], axis=1).max()
    assert head_diameter == pytest.approx(0.8 * diameter, rel=2e-6)
    assert head_diameter / shaft_diameter == pytest.approx(0.8 / 0.36, rel=2e-6)


@pytest.mark.parametrize("size", [0, -1, float("nan"), float("inf"), True])
def test_invalid_physical_diameter_does_not_create_file(tmp_path, size):
    output = tmp_path / "invalid.stl"
    with pytest.raises((ValueError, TypeError)):
        export_stl(output, size=size)
    assert not output.exists()


@pytest.mark.parametrize("axes", ["a", "xyq", None])
def test_invalid_axis_selection_does_not_create_file(tmp_path, axes):
    output = tmp_path / "invalid.stl"
    with pytest.raises((ValueError, TypeError)):
        export_stl(output, size=10, axes=axes)
    assert not output.exists()


def test_wrong_extension_is_rejected(tmp_path):
    output = tmp_path / "triad.obj"
    with pytest.raises(ValueError):
        export_stl(output, size=10)
    assert not output.exists()


def test_export_command_works_with_opengl_disabled(tmp_path):
    output = tmp_path / "from-command.stl"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "asmagic.Triad",
            "export",
            "--size",
            "10",
            "--output",
            str(output),
        ],
        env=dict(os.environ, MUJOCO_GL="disable"),
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    mesh = load_stl(output)
    assert mesh.is_watertight
    np.testing.assert_allclose(mesh.bounds, [[-5, -5, 0], [40, 40, 45]], atol=1e-5)
