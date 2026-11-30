"""Compile actual exported MJCF and inspect the resulting scene geometry."""

import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
import pytest

from asmagic.Triad.mjcf import export_mjcf, to_mjcf


def scene(size=20, axes="xyz"):
    model = mujoco.MjModel.from_xml_string(to_mjcf(size=size, axes=axes))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return model, data


def mesh_world_vertices(model, data, geom_name):
    geom = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, geom_name)
    mesh = model.geom_dataid[geom]
    start = model.mesh_vertadr[mesh]
    count = model.mesh_vertnum[mesh]
    vertices = model.mesh_vert[start:start + count]
    return vertices @ data.geom_xmat[geom].reshape(3, 3).T + data.geom_xpos[geom]


def test_standalone_scene_compiles_with_physical_dimensions_and_native_labels():
    model, data = scene()
    assert model.ngeom == 6
    assert model.nq == 0
    assert not model.geom_contype.any()
    assert not model.geom_conaffinity.any()
    assert not model.body_mass.any()
    origin = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "origin")
    assert model.site_type[origin] == mujoco.mjtGeom.mjGEOM_SPHERE
    np.testing.assert_allclose(model.site_size[origin, 0], 0.01)
    np.testing.assert_allclose(data.site_xpos[origin], [0, 0, 0])

    for axis in "xyz":
        index = "xyz".index(axis)
        shaft = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, axis + "_shaft")
        assert model.geom_group[shaft] == index
        np.testing.assert_allclose(model.geom_size[shaft, :2], [0.0036, 0.032])
        expected_site = np.zeros(3)
        expected_site[index] += 0.08
        site = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, axis.upper())
        assert model.site_group[site] == index
        np.testing.assert_allclose(data.site_xpos[site], expected_site)
        vertices = mesh_world_vertices(model, data, axis + "_head")
        # Measure the compiler-transformed mesh in world space, independently of
        # its internally centered/oriented vertex representation.
        extent = np.ptp(vertices, axis=0)
        np.testing.assert_allclose(extent, [0.016, 0.016, 0.016], rtol=1e-5, atol=1e-9)
        assert vertices[:, index].max() == pytest.approx(expected_site[index], abs=1e-8)
        assert vertices[:, index].min() == pytest.approx(expected_site[index] - 0.016, abs=1e-8)

    options = mujoco.MjvOption()
    options.label = mujoco.mjtLabel.mjLABEL_SITE
    camera = mujoco.MjvCamera()
    camera.distance = 0.5
    view = mujoco.MjvScene(model, maxgeom=30)
    mujoco.mjv_updateScene(model, data, options, None, camera, mujoco.mjtCatBit.mjCAT_ALL, view)
    assert {geom.label for geom in view.geoms[:view.ngeom] if geom.label} == {"origin", "X", "Y", "Z"}
    assert sum(geom.objtype == mujoco.mjtObj.mjOBJ_GEOM for geom in view.geoms[:view.ngeom]) == 6

    # Native geometry-group controls hide each arrow independently. The origin
    # sphere uses site visibility and remains present when every arrow is hidden.
    for index in range(3):
        options.geomgroup[index] = 0
        mujoco.mjv_updateScene(model, data, options, None, camera, mujoco.mjtCatBit.mjCAT_ALL, view)
        expected = 2 * (2 - index)
        assert sum(geom.objtype == mujoco.mjtObj.mjOBJ_GEOM for geom in view.geoms[:view.ngeom]) == expected
        assert any(geom.objtype == mujoco.mjtObj.mjOBJ_SITE and geom.objid == origin for geom in view.geoms[:view.ngeom])


@pytest.mark.parametrize("axes, count", [("XZ", 4), ("y", 2), ("", 0)])
def test_axis_selection_preserves_only_requested_geometry(axes, count):
    model, _ = scene(axes=axes)
    assert model.ngeom == count
    assert model.nsite == 1 + len(axes)
    for axis in "xyz":
        identifier = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, axis + "_head")
        assert (identifier >= 0) == (axis in axes.lower())


@pytest.mark.parametrize("diameter", [0.001, 0.01, 0.1, 1000])
def test_sizes_outside_web_slider_range_compile_and_scale(diameter):
    model, _ = scene(size=diameter)
    assert model.site_size[0, 0] == pytest.approx(diameter / 2000)


def test_export_creates_one_xml_without_external_asset_dependencies(tmp_path):
    path = tmp_path / "nested" / "triad.xml"
    assert export_mjcf(path, size=30, axes="xz") == path
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    assert not root.findall(".//include")
    assert not any("file" in element.attrib for element in root.iter())
    model = mujoco.MjModel.from_xml_path(str(path))
    assert model.ngeom == 4
    assert model.site_size[0, 0] == pytest.approx(0.015)


def test_portable_model_uses_host_lighting_and_explicit_visual_properties():
    root = ET.fromstring(to_mjcf())
    assert {element.tag for element in root} == {"asset", "worldbody"}
    assert not root.findall(".//light")
    material = root.find("asset/material")
    assert material.get("emission") == "0"
    assert float(material.get("specular")) <= 0.1
    for geom in root.findall(".//geom"):
        assert geom.get("mass") == "0"
        assert geom.get("contype") == geom.get("conaffinity") == "0"
        assert geom.get("material") == material.get("name")
    model, _ = scene()
    assert model.nlight == 0
    np.testing.assert_array_equal(model.mat_emission, 0)


@pytest.mark.parametrize("size", [0, -1, True, float("nan"), float("inf"), 1e-12])
def test_invalid_size_does_not_write_output(tmp_path, size):
    output = tmp_path / "invalid.xml"
    with pytest.raises(ValueError):
        export_mjcf(output, size=size)
    assert not output.exists()


@pytest.mark.parametrize("axes", [None, "xyq", "<xml>"])
def test_invalid_axes_do_not_write_output(tmp_path, axes):
    output = tmp_path / "invalid.xml"
    with pytest.raises(ValueError):
        export_mjcf(output, axes=axes)
    assert not output.exists()


def test_wrong_extension_is_rejected(tmp_path):
    output = tmp_path / "triad.stl"
    with pytest.raises(ValueError, match="end in .xml"):
        export_mjcf(output)
    assert not output.exists()


def test_export_command_writes_loadable_scene_without_opengl(tmp_path):
    output = tmp_path / "from-command.xml"
    result = subprocess.run(
        [sys.executable, "-m", "asmagic.Triad", "export", "--size", "20", "--axes", "xz", "--output", str(output)],
        env=dict(os.environ, MUJOCO_GL="disable"),
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    model = mujoco.MjModel.from_xml_path(str(output))
    assert model.ngeom == 4
    assert model.site_size[0, 0] == pytest.approx(0.01)
