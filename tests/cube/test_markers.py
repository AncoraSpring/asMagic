"""Physical face poses, marker exports and display-state isolation."""

import json
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
import pytest

from asmagic.Cube import AsCube, MarkerLayout, set_marker_visibility
from asmagic.Cube.markers import marker_geom_ids, marker_metadata
from asmagic.Cube.__main__ import main


def test_supplied_face_mapping_and_black_boundary_corners():
    layout = MarkerLayout.load()
    spec = layout.cube_spec()
    assert (spec.size, spec.edge_radius, spec.corner_cuts) == (34, 1.5, False)
    assert layout.white_patch_mm == 30
    assert layout.pattern_mm == pytest.approx(70 / 3)
    for index, face in enumerate(layout.faces):
        assert face.id == 100 + index
        expected = np.eye(3)[index // 2] * (1 if index % 2 == 0 else -1)
        np.testing.assert_allclose(face.normal, expected)
        np.testing.assert_allclose(face.center_mm(spec), expected * 17)
        np.testing.assert_allclose(np.cross(face.paper_right, face.paper_up), expected)
        local = (face.corners_mm(spec, layout.pattern_mm) - face.center_mm(spec)) @ face.rotation
        np.testing.assert_allclose(local, np.array([[-1, 1, 0], [1, 1, 0], [1, -1, 0], [-1, -1, 0]]) * layout.pattern_mm / 2)


def test_visibility_preserves_geometry_and_borrowed_state(tmp_path):
    cube = AsCube.from_marker_design()
    visible = cube.to_mjcf()
    original_mesh = cube.mesh
    cube.show_markers = False
    hidden = cube.to_mjcf()
    np.testing.assert_array_equal(cube.mesh.vertices, original_mesh.vertices)
    np.testing.assert_array_equal(cube.mesh.faces, original_mesh.faces)
    model = mujoco.MjModel.from_xml_string(hidden)
    data = mujoco.MjData(model)
    data.time = 2.5
    assert len(marker_geom_ids(model)) == 223
    assert set_marker_visibility(model, True) == 223
    assert np.all(model.geom_rgba[marker_geom_ids(model), 3] == 1)
    assert data.time == 2.5
    assert np.all(model.geom_contype == 0)
    assert np.all(model.geom_conaffinity == 0)
    assert model.ngeom == mujoco.MjModel.from_xml_string(visible).ngeom == 224
    assert set_marker_visibility(model, False) == 223
    assert np.all(model.geom_rgba[marker_geom_ids(model), 3] == 0)
    with pytest.raises(TypeError):
        set_marker_visibility(model, 1)
    exported = cube.export_marker_layout(tmp_path / 'layout.json')
    restored = AsCube.from_marker_design(exported)
    assert restored.spec == cube.spec
    assert restored.marker_layout.faces == cube.marker_layout.faces


def test_marker_geoms_follow_cube_body_transform():
    root = ET.fromstring(AsCube.from_marker_design().to_mjcf())
    body = root.find('./worldbody/body')
    assert len(body.findall('geom')) == 224
    body.set('pos', '.1 .2 .3')
    body.set('euler', '0 0 1.5707963267948966')
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding='unicode'))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    marker = model.geom('ascube_marker_100_paper').id
    np.testing.assert_allclose(data.geom_xpos[marker], [.1, .217006, .3], atol=1e-9)
    np.testing.assert_allclose(data.geom_xmat[marker].reshape(3, 3)[:, 2], [0, 1, 0], atol=1e-9)


def test_linked_marker_dimensions_and_geometry_roundtrip(tmp_path):
    cube = AsCube.from_marker_design(size=42)
    target = cube.export_marker_layout(tmp_path / 'positions.json')
    value = json.loads(target.read_text())
    assert value['faces'][0]['center_mm'] == [21, 0, 0]
    assert value['white_patch_mm'] == pytest.approx(30 * 42 / 34)
    assert value['pattern_mm'] == pytest.approx((70 / 3) * 42 / 34)
    assert np.linalg.norm(np.subtract(value['faces'][0]['corners_mm'][1], value['faces'][0]['corners_mm'][0])) == pytest.approx(value['pattern_mm'])
    assert AsCube.from_marker_design(target).spec == cube.spec
    with pytest.raises(ValueError, match='planar face'):
        AsCube.from_marker_design(size=20)


def test_marker_cli_preset_and_visibility(tmp_path):
    for flag, visible in [('header', True), ('--no-show-markers', False)]:
        path = tmp_path / (flag + '.xml')
        options = [] if flag == 'header' else [flag]
        assert main(['export', '--marker-design', 'blade34', *options, '-o', str(path)]) == 0
        model = mujoco.MjModel.from_xml_path(str(path))
        assert marker_metadata(model)['layout']['cube_spec']['size'] == 34
        assert np.all(model.geom_rgba[marker_geom_ids(model), 3] == float(visible))


def test_native_infers_existing_markers_and_restores_visibility():
    from asmagic.Cube import Viewer
    cube = AsCube.from_marker_design()
    model = cube.mujoco_model()
    data = mujoco.MjData(model)
    data.time = 3
    set_marker_visibility(model, False)
    with_visibility = Viewer(model, data)
    try:
        assert with_visibility.spec.size == 34
        assert not with_visibility._native.show_markers
        camera = (with_visibility.camera.distance, with_visibility.camera.azimuth)
        with_visibility.set_markers(True)
        assert np.all(model.geom_rgba[marker_geom_ids(model), 3] == 1)
        assert with_visibility.data is data and data.time == 3
        assert (with_visibility.camera.distance, with_visibility.camera.azimuth) == camera
    finally:
        with_visibility.close()
    assert np.all(model.geom_rgba[marker_geom_ids(model), 3] == 0)


def test_native_marker_profile_actions():
    from asmagic.Cube.demo import Viewer
    viewer = Viewer()
    try:
        assert viewer.select_profile('blade34')
        assert viewer.spec.size == 34 and viewer.show_markers
        viewer.action('markers')
        assert not viewer.show_markers
        assert not viewer.change(size=20)
        assert viewer.spec.size == 34
        assert not viewer.select_profile('unknown')
        assert viewer.spec.size == 34
    finally:
        viewer.close()


def test_print_svg_matches_linked_dimensions_and_cli(tmp_path):
    cube = AsCube.from_marker_design(size=51)
    path = cube.export_marker_svg(tmp_path / 'labels.svg')
    root = ET.parse(path).getroot()
    ns = {'svg': 'http://www.w3.org/2000/svg'}
    patches = [r for r in root.findall('svg:rect', ns) if r.get('stroke')]
    assert len(patches) == 6
    assert all(float(r.get('width')) == 45 for r in patches)
    black = [r for r in root.findall('svg:rect', ns) if r.get('fill') == 'black']
    assert len(black) == 217
    assert all(float(r.get('width')) == pytest.approx(5) for r in black)
    labels = [t.text for t in root.findall('svg:text', ns)]
    assert 'UP +Z | RIGHT +Y' in labels
    assert 'UP -Y | RIGHT +X' in labels
    assert main(['export', '--marker-design', 'blade34', '--size', '51', '-o', str(tmp_path / 'cli.svg')]) == 0
    assert (tmp_path / 'cli.svg').read_text() == path.read_text()
