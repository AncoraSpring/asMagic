from __future__ import annotations

from dataclasses import FrozenInstanceError
import unittest

from asmagic.Device import (
    DeviceFrames, MissingFrameParameterError, Orientation, Transform,
    UndefinedFrameError, UnknownDefinitionError, UnknownTransformError,
    resolve_frame,
)


class NamedFrameTests(unittest.TestCase):
    def assertPointClose(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for a, e in zip(actual, expected):
            self.assertAlmostEqual(a, e, places=12)

    def test_default_landscape_has_numeric_04_matrix_and_point(self):
        frames = DeviceFrames("iPhone17Pro")
        transform = frames.transform(target="01", source="04")
        self.assertTrue(transform.is_close(Transform.from_translation(-0.072365, 0.033285, 0)))
        self.assertPointClose(
            frames.transform_point("01", "04", (0.01, -0.02, 0.003)),
            (-0.062365, 0.013285, 0.003),
        )
        self.assertEqual(frames.orientation, Orientation.LANDSCAPE_LEFT)
        self.assertEqual(frames.definition_revision, 5)

    def test_portrait_04_uses_its_own_display_corner(self):
        frames = DeviceFrames(orientation="portrait")
        self.assertPointClose(frames.resolve_frame("04").origin_in_01_m, (-0.033285, 0.072365, 0))
        self.assertPointClose(frames.transform_point("04", "01", (0, 0, 0)), (0.033285, -0.072365, 0))
        for orientation in Orientation:
            with self.subTest(orientation=orientation):
                current = DeviceFrames(orientation=orientation)
                expected = (-0.072365, 0.033285, 0) if orientation.is_landscape else (-0.033285, 0.072365, 0)
                self.assertPointClose(current.resolve_frame("04").origin_in_01_m, expected)

    def test_02_is_proper_rotation_and_crossframe_composition_roundtrips(self):
        frames = DeviceFrames()
        transform = frames.transform("01", "02")
        ex = transform.apply_direction((1, 0, 0))
        ey = transform.apply_direction((0, 1, 0))
        ez = transform.apply_direction((0, 0, 1))
        cross = (ex[1]*ey[2]-ex[2]*ey[1], ex[2]*ey[0]-ex[0]*ey[2], ex[0]*ey[1]-ex[1]*ey[0])
        self.assertEqual(cross, ez)
        self.assertPointClose(transform.apply_point((0.01, 0.02, 0.03)), (0.01, -0.02, -0.03))
        direct = frames.transform("04", "02")
        chained = frames.transform("04", "01") @ transform
        self.assertTrue(direct.is_close(chained))
        self.assertTrue((frames.transform("02", "04") @ direct).is_close(Transform.identity()))

    def test_revision1_back_datum_requires_explicit_distance_even_to_itself(self):
        frames = DeviceFrames(revision=1)
        with self.assertRaisesRegex(MissingFrameParameterError, "screen_to_back_m"):
            frames.resolve_frame("03")
        with self.assertRaises(MissingFrameParameterError):
            frames.transform("03", "03")
        explicit = DeviceFrames(revision=1, screen_to_back_m=0.009)
        self.assertEqual(explicit.resolve_frame("03").origin_in_01_m, (0, 0, -0.009))
        self.assertEqual(explicit.transform("01", "03").apply_direction((0, 0, 1)), (0, 0, 1))
        for invalid in (0, -0.01, True, float("nan"), float("inf"), "0.01"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                DeviceFrames(screen_to_back_m=invalid)

    def test_rear_view_axes_follow_current_display_up_in_all_orientations(self):
        for orientation in Orientation:
            with self.subTest(orientation=orientation):
                rear = resolve_frame("iPhone17Pro_03", orientation=orientation)
                screen_from_rear = rear.T_01_from_frame
                self.assertEqual(rear.definition_revision, 5)
                self.assertPointClose(rear.origin_in_01_m, (0, 0, -0.00875))
                for axis, expected in (((1, 0, 0), (-1, 0, 0)),
                                       ((0, 1, 0), (0, 1, 0)),
                                       ((0, 0, 1), (0, 0, -1))):
                    self.assertPointClose(screen_from_rear.apply_direction(axis), expected)
                self.assertPointClose(screen_from_rear.apply_point((0.01, 0.02, 0.03)),
                                      (-0.01, 0.02, -0.03875))

    def test_explicit_older_revisions_retain_their_screen_parallel_03_axes(self):
        for revision in (2, 3):
            with self.subTest(revision=revision):
                rear = DeviceFrames(revision=revision).resolve_frame("03")
                self.assertPointClose(rear.origin_in_01_m, (0, 0, -0.00875))
                self.assertPointClose(rear.T_01_from_frame.apply_direction((1, 2, 3)), (1, 2, 3))

    def test_reserved_and_role_only_frames_are_not_calibration_placeholders(self):
        frames = DeviceFrames(revision=1)
        for code in ("11", "12", "13", "14", "11'", "11''", "13'''"):
            with self.subTest(code=code), self.assertRaises(UndefinedFrameError):
                frames.transform(code, code)
            with self.subTest(override=code), self.assertRaises(UndefinedFrameError):
                DeviceFrames(revision=1, transforms_01_from_frame={code: Transform.identity()})
        with self.assertRaises(MissingFrameParameterError):
            frames.resolve_frame("11'''")
        self.assertTrue(issubclass(UndefinedFrameError, UnknownTransformError))
        self.assertTrue(issubclass(MissingFrameParameterError, UnknownTransformError))

    def test_optical_calibration_is_explicit_and_expressed_in_current_01(self):
        calibrated = Transform.from_rotation_translation(
            ((0, 0, 1), (0, 1, 0), (-1, 0, 0)), (0.012, -0.023, -0.006)
        )
        overrides = {"iPhone17Pro_11‴": calibrated}
        frames = DeviceFrames(orientation="portrait", revision=4, transforms_01_from_frame=overrides)
        overrides["iPhone17Pro_11‴"] = Transform.identity()
        resolved = frames.resolve_frame("11'''")
        self.assertEqual(resolved.T_01_from_frame, calibrated)
        self.assertEqual(resolved.canonical_name, "iPhone17Pro_11'''")
        self.assertPointClose(frames.transform_point("01", "11‴", (0, 0, 1)), (1.012, -0.023, -0.006))
        self.assertTrue(frames.transform("11'''", "01").is_close(calibrated.inverse()))
        with self.assertRaises(ValueError):
            DeviceFrames(revision=4, transforms_01_from_frame={"01": Transform.identity()})
        with self.assertRaises(ValueError):
            DeviceFrames(revision=4, transforms_01_from_frame={"11'''": calibrated, "11‴": calibrated})

    def test_world_transform_requires_external_pose_and_composes_in_right_order(self):
        frames = DeviceFrames()
        world_from_01 = Transform.from_rotation_translation(
            ((0, -1, 0), (1, 0, 0), (0, 0, 1)), (0.1, 0.2, 0.3)
        )
        world_from_04 = frames.world_from_frame("04", world_from_01=world_from_01)
        self.assertPointClose(world_from_04.translation, (0.066715, 0.127635, 0.3))
        point = (0.01, -0.02, 0.003)
        expected = world_from_01.apply_point(frames.transform_point("01", "04", point))
        self.assertPointClose(world_from_04.apply_point(point), expected)
        with self.assertRaises(TypeError):
            frames.world_from_frame("04")
        with self.assertRaises(TypeError):
            frames.world_from_frame("04", world_from_01=None)

    def test_custom_user_frame_direction_is_01_from_00(self):
        custom = Transform.from_rotation_translation(
            ((0, -1, 0), (1, 0, 0), (0, 0, 1)), (0.1, -0.2, 0.3)
        )
        frames = DeviceFrames(T_01_from_00=custom)
        self.assertEqual(frames.transform("01", "00"), custom)
        self.assertEqual(frames.transform("00", "01"), custom.inverse())
        self.assertTrue(DeviceFrames().transform("01", "00").is_close(Transform.identity()))

    def test_full_names_short_codes_aliases_and_immutable_resolution(self):
        frames = DeviceFrames(orientation="portrait")
        self.assertEqual(frames.resolve_frame("iPhone17Pro_04"), frames.resolve_frame("04"))
        resolved = resolve_frame("iPhone17Pro_04", orientation="portrait")
        self.assertEqual(resolved, frames.resolve_frame("04"))
        with self.assertRaises(FrozenInstanceError):
            resolved.canonical_name = "changed"
        with self.assertRaises(AttributeError):
            frames.orientation = Orientation.LANDSCAPE_RIGHT

    def test_malformed_names_unknown_models_and_revisions_do_not_fall_back(self):
        frames = DeviceFrames()
        for name in ("1", "001", " 01", "01 ", "０１", "01\n", "11’", "11''''", "phone-1:iPhone17Pro_01", 1, None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                frames.resolve_frame(name)
        for name in ("iPhone17ProMax_01", "iphone17pro_01"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                frames.transform("01", name)
        for name in ("99", "iPhone17Pro_01'"):
            with self.subTest(name=name), self.assertRaises(UnknownDefinitionError):
                frames.resolve_frame(name)
        with self.assertRaises(ValueError):
            resolve_frame("01")
        with self.assertRaises(UnknownDefinitionError):
            DeviceFrames("unregisteredModel")
        with self.assertRaises(UnknownDefinitionError):
            DeviceFrames(revision=100)
        with self.assertRaises(ValueError):
            DeviceFrames(revision=True)
        with self.assertRaises(ValueError):
            DeviceFrames(orientation="face_up")

    def test_revision2_numeric_back_sensor_and_flash_datums(self):
        frames = DeviceFrames(revision=2)
        self.assertEqual(frames.definition_revision, 2)
        self.assertPointClose(frames.resolve_frame("03").origin_in_01_m, (0, 0, -0.00875))
        portrait_positions = {
            "11": (0.021555, 0.041395, 0),
            "12": (0.021555, 0.060635, 0),
            "13": (-0.022105, 0.040845, 0),
            "14": (0.000015, 0.067015, 0),
            "15": (-0.022105, 0.061185, 0),
        }
        for orientation in Orientation:
            current = DeviceFrames(orientation=orientation, revision=2)
            for code, position in portrait_positions.items():
                x, y, z = position
                expected = {
                    Orientation.PORTRAIT: (x, y, z),
                    Orientation.PORTRAIT_UPSIDE_DOWN: (-x, -y, z),
                    Orientation.LANDSCAPE_LEFT: (y, -x, z),
                    Orientation.LANDSCAPE_RIGHT: (-y, x, z),
                }[orientation]
                with self.subTest(orientation=orientation, code=code):
                    resolved = current.resolve_frame(code)
                    self.assertPointClose(resolved.origin_in_01_m, expected)
                    self.assertEqual(resolved.T_01_from_frame.apply_direction((1, 2, 3)), (1, 2, 3))
                    self.assertEqual(resolved.definition_revision, 2)
        # A sensor point can be converted directly into another device datum.
        self.assertPointClose(frames.transform_point("04", "11", (0, 0, 0)), (0.1164, -0.05748, 0))
        direct = frames.transform("04", "15")
        via_main = frames.transform("04", "11") @ frames.transform("11", "15")
        self.assertTrue(direct.is_close(via_main))

    def test_revision2_nominal_mechanical_datums_cannot_be_replaced_by_calibration(self):
        for code in ("11", "12", "13", "14", "15"):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "optical subframe"):
                DeviceFrames(revision=2, transforms_01_from_frame={code: Transform.identity()})
        with self.assertRaisesRegex(ValueError, "fixed by this definition revision"):
            DeviceFrames(revision=2, screen_to_back_m=0.009)
        self.assertPointClose(
            DeviceFrames(revision=2, screen_to_back_m=0.00875).resolve_frame("03").origin_in_01_m,
            (0, 0, -0.00875),
        )

    def test_old_04_body_corner_revisions_stay_callable(self):
        for revision in (1, 2):
            with self.subTest(revision=revision):
                portrait = DeviceFrames(revision=revision, orientation="portrait")
                landscape = DeviceFrames(revision=revision, orientation="landscape_left")
                self.assertPointClose(portrait.resolve_frame("04").origin_in_01_m, (-0.035925, 0.075005, 0))
                self.assertPointClose(landscape.resolve_frame("04").origin_in_01_m, (-0.075005, 0.035925, 0))
                with self.assertRaisesRegex(ValueError, "UI-canvas 04"):
                    landscape.pixel_to_frame((0, 0), canvas_size_px=(100, 50))
                with self.assertRaisesRegex(ValueError, "UI-canvas 04"):
                    DeviceFrames(revision=revision, ui_viewport_native_m=(0.01, 0.02, 0.05, 0.10))

    def test_revision3_telephoto_reference_rotates_in_all_orientations(self):
        expected = {
            "portrait": (0.003565, 0.051015, 0),
            "portrait_upside_down": (-0.003565, -0.051015, 0),
            "landscape_left": (0.051015, -0.003565, 0),
            "landscape_right": (-0.051015, 0.003565, 0),
        }
        for orientation, point in expected.items():
            with self.subTest(orientation=orientation):
                frames = DeviceFrames(orientation=orientation, revision=3)
                self.assertPointClose(frames.resolve_frame("16").origin_in_01_m, point)
                self.assertPointClose(frames.resolve_frame("03").origin_in_01_m, (0, 0, -0.00875))
        with self.assertRaises(UnknownDefinitionError):
            DeviceFrames(revision=2).resolve_frame("16")
        with self.assertRaises(UnknownDefinitionError):
            DeviceFrames().resolve_frame("16'''")

    def test_ui_pixel_grid_corners_centres_and_roundtrips_in_all_orientations(self):
        for orientation in Orientation:
            with self.subTest(orientation=orientation):
                frames = DeviceFrames(orientation=orientation)
                size = (2622, 1206) if orientation.is_landscape else (1206, 2622)
                width_m, height_m = frames.ui_canvas_size_m
                origin = frames.resolve_frame("04").origin_in_01_m
                self.assertPointClose(frames.pixel_to_frame((0, 0), canvas_size_px=size), origin)
                self.assertPointClose(frames.pixel_to_frame((0, 0), canvas_size_px=size, target="04"), (0, 0, 0))
                self.assertPointClose(frames.pixel_to_frame((size[0]/2, size[1]/2), canvas_size_px=size), (0, 0, 0))
                self.assertPointClose(frames.frame_to_pixel((0, 0, 0), canvas_size_px=size), (size[0]/2, size[1]/2))
                self.assertPointClose(
                    frames.pixel_to_frame((0.5, 0.5), canvas_size_px=size),
                    (origin[0] + width_m/(2*size[0]), origin[1] - height_m/(2*size[1]), 0),
                )
                for pixel in ((0, 0), (0.5, 0.5), (17.25, 103.75), size, (-10, size[1]+20)):
                    point = frames.pixel_to_frame(pixel, canvas_size_px=size)
                    self.assertPointClose(frames.frame_to_pixel(point, canvas_size_px=size), pixel)
                point_in_02 = frames.pixel_to_frame((0.5, 0.5), canvas_size_px=size, target="02")
                self.assertPointClose(frames.frame_to_pixel(point_in_02, canvas_size_px=size, source="02"), (0.5, 0.5))

    def test_explicit_nonsymmetric_ui_subviewport_changes_04_and_pixel_mapping(self):
        bounds = (0.010, 0.020, 0.050, 0.100)
        expected = {
            "portrait": ((-0.025925, 0.055005, 0), (0.04, 0.08)),
            "portrait_upside_down": ((-0.014075, 0.024995, 0), (0.04, 0.08)),
            "landscape_left": ((-0.024995, 0.025925, 0), (0.08, 0.04)),
            "landscape_right": ((-0.055005, 0.014075, 0), (0.08, 0.04)),
        }
        for orientation, (origin, physical_size) in expected.items():
            with self.subTest(orientation=orientation):
                frames = DeviceFrames(orientation=orientation, ui_viewport_native_m=bounds)
                self.assertEqual(frames.ui_viewport_native_m, bounds)
                self.assertPointClose(frames.resolve_frame("04").origin_in_01_m, origin)
                self.assertPointClose(frames.ui_canvas_size_m, physical_size)
                self.assertPointClose(frames.pixel_to_frame((0, 0), canvas_size_px=(800, 400)), origin)
                far = frames.pixel_to_frame((800, 400), canvas_size_px=(800, 400))
                self.assertPointClose(far, (origin[0]+physical_size[0], origin[1]-physical_size[1], 0))
                self.assertPointClose(frames.frame_to_pixel(far, canvas_size_px=(800, 400)), (800, 400))
        resolved = resolve_frame("iPhone17Pro_04", orientation="portrait", ui_viewport_native_m=bounds)
        self.assertPointClose(resolved.origin_in_01_m, expected["portrait"][0])

    def test_pixel_mapping_rejects_invalid_sizes_bounds_and_off_plane_points(self):
        frames = DeviceFrames()
        for size in ((0, 100), (100, -1), (True, 50), (100.0, 50), (100,), (100, 50, 20)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                frames.pixel_to_frame((0, 0), canvas_size_px=size)
        for pixel in ((0,), (0, 0, 0), (float("nan"), 0)):
            with self.subTest(pixel=pixel), self.assertRaises(ValueError):
                frames.pixel_to_frame(pixel, canvas_size_px=(100, 50))
        for bounds in ((0, 0, 0.01, 0.02), (0.01, 0.02, 0.09, 0.10),
                       (0.05, 0.02, 0.01, 0.10), (0.01, 0.02, 0.05),
                       (0.01, float("inf"), 0.05, 0.10)):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                DeviceFrames(ui_viewport_native_m=bounds)
        with self.assertRaisesRegex(ValueError, "UI canvas plane"):
            frames.frame_to_pixel((0, 0, 0.001), canvas_size_px=(100, 50))


if __name__ == "__main__":
    unittest.main()
