"""Exercise the passive-viewer adapter using real MuJoCo scenes, without GL."""

from contextlib import contextmanager

import mujoco
import numpy as np
import pytest

from asmagic.Triad import asTriad
from asmagic.Triad.viewer import TriadOverlay


def model_data():
    model = mujoco.MjModel.from_xml_string("""
    <mujoco><worldbody>
      <body name="box" pos="0 0 0.1"><freejoint/>
        <geom type="box" size=".02 .02 .02"/>
      </body>
    </worldbody></mujoco>
    """)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return model, data


class Viewer:
    def __init__(self, model, maxgeom=1000):
        self.user_scn = mujoco.MjvScene(model, maxgeom=maxgeom)
        self.cam = mujoco.MjvCamera()
        self.cam.lookat[:] = (0, 0, 0.1)
        self.cam.distance = 0.5
        self.cam.azimuth = 135
        self.cam.elevation = -30
        self.opt = mujoco.MjvOption()
        self.viewport = mujoco.MjrRect(40, 60, 800, 600)
        self.locked = False
        self.images = []

    @contextmanager
    def lock(self):
        assert not self.locked
        self.locked = True
        try:
            yield
        finally:
            self.locked = False

    def set_images(self, images):
        assert not self.locked
        self.images = images


def test_native_user_scene_replaced_without_valid_scene_camera_and_tracks_object():
    model, data = model_data()
    frame = asTriad(size=20).attach(model, body="box", offset=(0.03, 0, 0))
    viewer = Viewer(model)
    overlay = TriadOverlay(model, [frame], labels=False)
    assert overlay.update(viewer, data) == frame.geom_count
    assert viewer.user_scn.ngeom == frame.geom_count
    np.testing.assert_allclose(viewer.user_scn.geoms[0].pos, [0.03, 0, 0.1])
    data.qpos[0] = 0.04
    mujoco.mj_forward(model, data)
    overlay.update(viewer, data)
    assert viewer.user_scn.ngeom == frame.geom_count  # No accumulating duplicate geoms.
    np.testing.assert_allclose(viewer.user_scn.geoms[0].pos, [0.07, 0, 0.1])


def test_labels_are_images_inside_subviewport_and_do_not_add_geometries():
    pytest.importorskip("PIL")
    model, data = model_data()
    frame = asTriad(size=12, name="box").attach(model, body="box")
    viewer = Viewer(model)
    overlay = TriadOverlay(model, [frame])
    overlay.update(viewer, data)
    assert viewer.user_scn.ngeom == frame.geom_count
    assert len(viewer.images) == 4
    viewport = viewer.viewport
    for rect, image in viewer.images:
        assert image.shape == (rect.height, rect.width, 3)
        assert image.dtype == np.uint8
        assert viewport.left <= rect.left <= viewport.left + viewport.width - rect.width
        assert (
            viewport.bottom
            <= rect.bottom
            <= viewport.bottom + viewport.height - rect.height
        )
        assert np.any(image != image[0, 0])  # Actual glyph pixels exist.
    frame.set_axes("x")
    overlay.update(viewer, data)
    assert viewer.user_scn.ngeom == frame.geom_count
    assert len(viewer.images) == 2
    frame.set_labels(False)
    overlay.update(viewer, data)
    assert viewer.images == []


def test_capacity_failure_preserves_previous_user_geometry():
    model, data = model_data()
    viewer = Viewer(model, maxgeom=3)
    viewer.user_scn.ngeom = 1
    with pytest.raises(ValueError, match="geometry slots"):
        TriadOverlay(model, [asTriad()], labels=False).update(viewer, data)
    assert viewer.user_scn.ngeom == 1


def test_custom_caption_moves_with_attachment_and_can_be_cleared():
    model, data = model_data()
    frame = asTriad(size=20, labels=False).attach(model, body="box")
    frame.set_label("Camera 01", subtitle="World origin")
    viewer = Viewer(model)
    overlay = TriadOverlay(model, [frame])
    overlay.update(viewer, data)

    (first_rect, first_image), = viewer.images
    label = frame.label_anchor((0, 0, 1))
    assert label.text == "Camera 01"
    assert label.subtitle == "World origin"
    assert label.anchor == "top"
    np.testing.assert_allclose(label.position, (0, 0, 0.1 - 0.72 * 0.02))
    assert np.any(first_image != first_image[0, 0])

    data.qpos[0] = 0.05
    mujoco.mj_forward(model, data)
    overlay.update(viewer, data)
    (second_rect, second_image), = viewer.images
    assert (first_rect.left, first_rect.bottom) != (second_rect.left, second_rect.bottom)
    assert first_image is second_image

    frame.set_label(None)
    frame.set_labels(True)
    overlay.update(viewer, data)
    assert frame.label_anchor((0, 0, 1)) is None
    assert len(viewer.images) == 3  # Only the axis letters remain.


def test_wrong_model_and_missing_native_label_api_are_reported():
    model, data = model_data()
    _, other_data = model_data()
    viewer = Viewer(model)
    with pytest.raises(ValueError, match="belong"):
        TriadOverlay(model, [], labels=False).update(viewer, other_data)
    viewer.set_images = None
    with pytest.raises(ValueError, match="set_images"):
        TriadOverlay(model, [asTriad()]).update(viewer, data)
    assert (
        TriadOverlay(model, [asTriad()], labels=False).update(viewer, data)
        == asTriad().geom_count
    )
