from __future__ import annotations

import json
from importlib.resources import files
from math import inf, nan
from importlib.resources import files
import unittest

from asmagic.Device import (
    CameraIntrinsics, DeviceProfile, FrameGraph, OpticalRay, Orientation,
    Transform, UnknownTransformError, device_graph, frame_id, mirror_pixel_x,
)


class CoordinateTests(unittest.TestCase):
    def assertVectorAlmostEqual(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for value, reference in zip(actual, expected):
            self.assertAlmostEqual(value, reference, places=10)

    def profile(self, **changes):
        values = dict(device_id="phone-1", model="Synthetic fixture", width_m=0.072,
                      height_m=0.150, screen_to_back_m=0.008)
        values.update(changes)
        return DeviceProfile(**values)

    def test_02_is_right_handed_and_reverses_y_and_z(self):
        profile = self.profile()
        graph = device_graph(profile)
        self.assertVectorAlmostEqual(graph.transform_point("phone-1:01", "phone-1:02", (0.01, 0.02, 0.03)), (0.01, -0.02, -0.03))
        transform = graph.transform("phone-1:01", "phone-1:02")
        self.assertTrue((transform @ transform).is_close(Transform.identity()))

    def test_03_uses_rear_view_axes_at_the_back_datum(self):
        graph = device_graph(self.profile())
        screen_from_rear = graph.transform("phone-1:01", "phone-1:03")
        self.assertVectorAlmostEqual(screen_from_rear.apply_point((0, 0, 0)), (0, 0, -0.008))
        self.assertVectorAlmostEqual(screen_from_rear.apply_direction((1, 2, 3)), (-1, 2, -3))

    def test_04_uses_body_dimensions_and_effective_ui_orientation(self):
        for orientation, expected in (
            (Orientation.PORTRAIT, (-0.036, 0.075, 0)),
            (Orientation.PORTRAIT_UPSIDE_DOWN, (-0.036, 0.075, 0)),
            (Orientation.LANDSCAPE_LEFT, (-0.075, 0.036, 0)),
            (Orientation.LANDSCAPE_RIGHT, (-0.075, 0.036, 0)),
        ):
            with self.subTest(orientation=orientation):
                graph = device_graph(self.profile(orientation=orientation))
                self.assertVectorAlmostEqual(graph.transform_point("phone-1:01", "phone-1:04", (0, 0, 0)), expected)

    def test_all_orientation_rotations_in_native_portrait_frame(self):
        expected_x = {
            Orientation.PORTRAIT: (1, 0, 0), Orientation.PORTRAIT_UPSIDE_DOWN: (-1, 0, 0),
            Orientation.LANDSCAPE_LEFT: (0, 1, 0), Orientation.LANDSCAPE_RIGHT: (0, -1, 0),
        }
        for orientation, direction in expected_x.items():
            with self.subTest(orientation=orientation):
                rotation = orientation.portrait_from_display
                self.assertVectorAlmostEqual(rotation.apply_direction((1, 0, 0)), direction)
                self.assertVectorAlmostEqual(rotation.apply_direction((0, 0, 1)), (0, 0, 1))

    def test_local_00_is_screen_default_and_devices_are_distinct(self):
        graph = device_graph(self.profile())
        device_graph(self.profile(device_id="phone-2"), graph=graph)
        self.assertTrue(graph.transform("phone-1:00", "phone-1:01").is_close(Transform.identity()))
        with self.assertRaises(UnknownTransformError):
            graph.transform("phone-1:00", "phone-2:00")
        with self.assertRaises(ValueError):
            device_graph(self.profile(), graph=graph)

    def test_shared_world_composes_measured_extrinsics(self):
        graph = device_graph(self.profile())
        device_graph(self.profile(device_id="phone-2"), graph=graph)
        world_from_phone1 = Transform.from_rotation_translation(((0, -1, 0), (1, 0, 0), (0, 0, 1)), (1, 2, 0))
        world_from_phone2 = Transform.from_translation(4, 5, 0)
        graph.set_transform("world:00", "phone-1:01", world_from_phone1, status="measured")
        graph.set_transform("world:00", "phone-2:01", world_from_phone2, status="measured")
        # phone-2 point=(1,0,0) -> world=(5,5,0) -> phone-1=(3,-4,0).
        self.assertVectorAlmostEqual(graph.transform_point("phone-1:01", "phone-2:01", (1, 0, 0)), (3, -4, 0))

    def test_inverse_and_composition_order(self):
        a_from_b = Transform.from_rotation_translation(((0, -1, 0), (1, 0, 0), (0, 0, 1)), (1, 2, 3))
        b_from_c = Transform.from_translation(0.5, 0, 0)
        point = (0.1, 0.2, 0.3)
        composed = a_from_b @ b_from_c
        self.assertVectorAlmostEqual(composed.apply_point(point), a_from_b.apply_point(b_from_c.apply_point(point)))
        self.assertVectorAlmostEqual(composed.inverse().apply_point(composed.apply_point(point)), point)

    def test_missing_camera_extrinsics_raise_instead_of_identity(self):
        graph = device_graph(self.profile())
        for sensor in ("11", "12", "13", "14"):
            with self.subTest(sensor=sensor), self.assertRaises(UnknownTransformError):
                graph.transform("phone-1:01", frame_id("phone-1", sensor + "'''"))
        self.assertTrue(graph.transform("phone-1:11'''", "phone-1:11'''").is_close(Transform.identity()))
        with self.assertRaises(UnknownTransformError):
            graph.transform("unregistered", "unregistered")

    def test_explicit_camera_calibration_enables_ray_conversion(self):
        graph = device_graph(self.profile())
        graph.set_transform("phone-1:01", "phone-1:11'''", Transform.from_rotation_translation(
            ((1, 0, 0), (0, -1, 0), (0, 0, -1)), (0.03, 0.06, -0.008)
        ), status="measured")
        ray = graph.transform_ray("phone-1:01", "phone-1:11'''", OpticalRay())
        self.assertVectorAlmostEqual(ray.origin, (0.03, 0.06, -0.008))
        self.assertVectorAlmostEqual(ray.direction, (0, 0, -1))

    def test_graph_serialisation_preserves_unknown_and_provenance(self):
        graph = device_graph(self.profile())
        data = graph.to_dict()
        unknown = [link for link in data["transforms"] if link["status"] == "unknown"]
        self.assertEqual(len(unknown), 16)
        self.assertTrue(all(link["matrix"] is None for link in unknown))
        restored = FrameGraph.from_json(graph.to_json())
        self.assertEqual(restored.to_dict(), graph.to_dict())
        with self.assertRaises(UnknownTransformError):
            restored.transform("phone-1:01", "phone-1:11'''")
        self.assertIn("illustrative", {link["status"] for link in data["transforms"]})

    def test_graph_rejects_inconsistent_cycles(self):
        graph = FrameGraph()
        graph.set_transform("a", "b", Transform.from_translation(1, 0, 0), status="measured")
        graph.set_transform("b", "c", Transform.from_translation(0, 2, 0), status="measured")
        with self.assertRaisesRegex(ValueError, "inconsistent cycle"):
            graph.set_transform("a", "c", Transform.identity(), status="nominal")
        graph.set_transform("a", "c", Transform.from_translation(1, 2, 0), status="measured")
        self.assertVectorAlmostEqual(graph.transform_point("a", "c", (0, 0, 0)), (1, 2, 0))

    def test_02_cannot_be_constructed_by_flipping_z_only(self):
        with self.assertRaisesRegex(ValueError, "determinant"):
            Transform.from_rotation_translation(((1, 0, 0), (0, 1, 0), (0, 0, -1)))

    def test_nonrigid_nonfinite_and_malformed_matrices_rejected(self):
        for matrix in (
            ((2, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)),
            ((1, 0.2, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)),
            ((1, 0, 0, nan), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)),
            ((1, 0, 0, inf), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)),
            ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 1, 1)),
            ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
        ):
            with self.subTest(matrix=matrix), self.assertRaises(ValueError):
                Transform(matrix)

    def test_ray_has_no_far_endpoint_and_translation_does_not_rotate_direction(self):
        ray = OpticalRay((1, 2, 3), (0, 0, 10))
        self.assertVectorAlmostEqual(ray.point_at(1e9), (1, 2, 1e9 + 3))
        moved = ray.transformed(Transform.from_translation(4, 5, 6))
        self.assertVectorAlmostEqual(moved.origin, (5, 7, 9))
        self.assertVectorAlmostEqual(moved.direction, (0, 0, 1))
        for invalid in (-1, nan, inf):
            with self.subTest(distance=invalid), self.assertRaises(ValueError):
                ray.point_at(invalid)
        with self.assertRaises(ValueError):
            OpticalRay(direction=(0, 0, 0))

    def test_pinhole_rays_use_pixel_centres_and_clip_in_optical_depth(self):
        camera = CameraIntrinsics(500, 500, 319.5, 239.5, 640, 480)
        self.assertVectorAlmostEqual(camera.ray_for_pixel(319.5, 239.5).direction, (0, 0, 1))
        points = camera.frustum_points(2)
        self.assertVectorAlmostEqual(points[0], (-1.278, -0.958, 2))
        self.assertVectorAlmostEqual(points[2], (1.278, 0.958, 2))
        for point, ray in zip(points, camera.corner_rays()):
            self.assertVectorAlmostEqual(OpticalRay(direction=point).direction, ray.direction)
        with self.assertRaises(ValueError):
            camera.frustum_points(0)

    def test_front_preview_mirror_is_2d_only(self):
        self.assertEqual(mirror_pixel_x(0, 640), 639)
        self.assertEqual(mirror_pixel_x(639, 640), 0)
        self.assertEqual(mirror_pixel_x(319.5, 640), 319.5)
        self.assertVectorAlmostEqual(OpticalRay().direction, (0, 0, 1))

    def test_profile_json_roundtrip_units_schema_and_extra_metadata(self):
        profile = self.profile()
        data = profile.to_dict()
        data["metadata"] = {"camera_extrinsics": None}
        self.assertEqual(DeviceProfile.from_json(json.dumps(data)), profile)
        for changes in ({"unit": "mm"}, {"schema_version": "1.0"}, {"width_m": 0},
                        {"height_m": nan}, {"measurement_status": "calibrated"},
                        {"device_id": "a:b"}, {"orientation": "face_up"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                DeviceProfile.from_dict(data | changes)

    def test_invalid_camera_parameters_and_unknown_status_rejected(self):
        for fx, width in ((0, 640), (nan, 640), (500, 0), (500, 640.0)):
            with self.subTest(fx=fx, width=width), self.assertRaises(ValueError):
                CameraIntrinsics(fx, 500, 319.5, 239.5, width, 480)
        graph = FrameGraph()
        with self.assertRaises(ValueError):
            graph.set_transform("a", "b", None, status="measured")
        with self.assertRaises(ValueError):
            graph.set_transform("a", "b", Transform.identity(), status="unknown")

    def test_device_conformance_fixture(self):
        path = files("asmagic.Device").joinpath("data", "conformance-v0.1.json")
        fixture = json.loads(path.read_text(encoding="utf-8"))
        profile = DeviceProfile.from_dict(fixture["profile"])
        graph = device_graph(profile)
        for case in fixture["point_cases"]:
            with self.subTest(case=case):
                self.assertVectorAlmostEqual(graph.transform_point(
                    profile.frame(case["target"]), profile.frame(case["source"]), case["point"]
                ), case["expected"])
        for case in fixture["orientation_cases"]:
            with self.subTest(case=case):
                self.assertVectorAlmostEqual(Orientation(case["orientation"]).portrait_from_display.apply_direction((1, 0, 0)), case["display_x_in_portrait"])


if __name__ == "__main__":
    unittest.main()
