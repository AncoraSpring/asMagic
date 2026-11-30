import unittest

from asmagic.Device import DeviceFrames, DeviceWorld, Transform, UnknownDefinitionError, get_model, list_definitions


class CoverFrameTests(unittest.TestCase):
    def test_current_catalog_and_resolver_share_the_simple_revision(self):
        self.assertEqual(get_model("iPhone17Pro")["definition_revision"], 5)
        self.assertEqual(DeviceFrames().definition_revision, 5)
        self.assertEqual(len(list_definitions()), 11)
        self.assertTrue(all(len(name.split("_")[1]) == 2 for name in list_definitions()))
        for name in ("11'", "11''", "11'''", "16‴"):
            with self.subTest(name=name), self.assertRaises(UnknownDefinitionError):
                DeviceFrames().resolve_frame(name)

    def test_cover_surface_depth_and_rear_basis_in_every_orientation(self):
        # Nominal side-view dimension chain, independent of the model record.
        glass_depth = (8.75 + 2.55 + 1.88) / 1000
        window_depth = (8.75 + 2.55) / 1000
        for orientation in ("portrait", "portrait_upside_down", "landscape_left", "landscape_right"):
            frames = DeviceFrames(orientation=orientation)
            for code in ("11", "12", "13", "15", "16"):
                depth = glass_depth if code in ("11", "12", "16") else window_depth
                pose = frames.transform("01", code)
                self.assertAlmostEqual(pose.translation[2], -depth, places=12)
                self.assertEqual(pose.apply_direction((1, 2, 3)), (-1, 2, -3))
                self.assertTrue((pose @ pose.inverse()).is_close(Transform.identity()))
            self.assertEqual(frames.transform("01", "14").apply_direction((1, 2, 3)), (1, 2, 3))
            self.assertEqual(frames.resolve_frame("14").origin_in_01_m[2], 0)

    def test_nonzero_cover_point_and_world_pose_use_the_new_depth_and_basis(self):
        frames = DeviceFrames()
        point = frames.transform_point("01", "11", (.01, .02, .03))
        expected = (.031395, -.001555, -.04318)
        for actual, target in zip(point, expected):
            self.assertAlmostEqual(actual, target, places=12)
        world = DeviceWorld.from_reference_01("phone", frames, tracking_from_01=Transform.identity())
        self.assertEqual(world.world_from_frame("phone", "11").apply_direction((0, 0, 1)), (0, 0, -1))
        self.assertAlmostEqual(world.position("phone", "11")[2], -.01318)
        self.assertEqual(len(world.to_graph().frames), 12)  # 11 local frames plus world.

    def test_revision4_projection_and_prime_names_remain_explicitly_available(self):
        old = DeviceFrames(revision=4)
        self.assertEqual(old.resolve_frame("11").origin_in_01_m, (.041395, -.021555, 0))
        self.assertEqual(old.transform("01", "11").apply_direction((1, 2, 3)), (1, 2, 3))
        self.assertEqual(len(list_definitions(revision=4)), 23)
