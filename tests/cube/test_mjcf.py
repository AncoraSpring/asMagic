"""Standalone scene checks against the actual MuJoCo compiler."""

import xml.etree.ElementTree as ET

import mujoco
import numpy as np
import pytest

from asmagic.Cube import AsCube, CubeSpec
from asmagic.Cube.mjcf import export_mjcf, to_mjcf


@pytest.mark.parametrize("corner_cuts,pairs", ((True, ()), (True, (0, 2)), (True, True), (False, ())))
def test_standalone_cube_keeps_actual_surface_and_metric_dimensions(corner_cuts, pairs):
    cube = AsCube(spec=CubeSpec(size=35, corner_cuts=corner_cuts, through_pairs=pairs, segments=32))
    xml = cube.to_mjcf()
    tree = ET.fromstring(xml)
    assert not any("file" in element.attrib for element in tree.iter())
    assert not tree.findall("include")
    assert "http" not in xml
    assert "astriad" not in xml.lower()
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    geom = model.geom("calibration_cube").id
    mesh_id = model.geom_dataid[geom]
    start, count = model.mesh_vertadr[mesh_id], model.mesh_vertnum[mesh_id]
    vertices = model.mesh_vert[start:start + count]
    vertices = vertices @ data.geom_xmat[geom].reshape(3, 3).T + data.geom_xpos[geom]
    np.testing.assert_allclose(np.ptp(vertices, axis=0), (.035,) * 3, atol=4e-9)
    assert model.mesh_facenum[mesh_id] == len(cube.mesh.faces)
    # Check the embedded triangles themselves, before compiler recentering.
    asset = tree.find("asset/mesh[@name='ascube_surface']")
    actual_vertices = np.fromstring(asset.get("vertex"), sep=" ").reshape(-1, 3)
    actual_faces = np.fromstring(asset.get("face"), sep=" ", dtype=int).reshape(-1, 3)
    np.testing.assert_allclose(actual_vertices, cube.mesh.vertices * .001, atol=1e-15)
    np.testing.assert_array_equal(actual_faces, cube.mesh.faces)
    assert model.nq == model.nv == 0
    assert model.nmesh == model.ngeom == model.nbody == 1
    assert model.nsite == 0
    assert not np.any(model.geom_contype)
    assert not np.any(model.geom_conaffinity)


@pytest.mark.parametrize("corner_cuts", (True, False))
def test_export_loads_from_file_without_sibling_assets(tmp_path, corner_cuts):
    destination = tmp_path / "nested" / "asCube.xml"
    cube = AsCube(size=50, flat_diameter=12, segments=32, corner_cuts=corner_cuts)
    assert cube.export_mjcf(destination) == destination
    assert list(destination.parent.iterdir()) == [destination]
    model = mujoco.MjModel.from_xml_path(str(destination))
    assert model.nmesh == model.ngeom == model.nbody == 1
    assert model.nsite == 0


def test_module_export_and_invalid_output(tmp_path):
    target = tmp_path / "cube.XML"
    assert export_mjcf(target, CubeSpec(segments=32)) == target
    with pytest.raises(ValueError, match=".xml"):
        export_mjcf(tmp_path / "cube.stl")
    with pytest.raises(TypeError, match="CubeSpec"):
        to_mjcf("40 mm")
