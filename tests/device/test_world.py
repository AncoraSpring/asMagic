from math import cos, pi, sin
import unittest

from asmagic.Device import DeviceFrames, DeviceWorld, Transform, UnknownTransformError


class DeviceWorldTests(unittest.TestCase):
    def assertPointClose(self, actual, expected):
        for value, target in zip(actual, expected):
            self.assertAlmostEqual(value, target, places=11)

    def reference_pose(self):
        return Transform.from_rotation_translation(
            ((0, -1, 0), (1, 0, 0), (0, 0, 1)), (1, 2, 3),
        )

    def test_reference01_and_rotated_crossdevice_point(self):
        phone = DeviceFrames()
        anchor = self.reference_pose()
        world = DeviceWorld.from_reference_01("first", phone, tracking_from_01=anchor)
        self.assertTrue(world.world_from_frame("first").is_close(Transform.identity()))
        world.set_device("second", DeviceFrames(orientation="portrait"),
                         tracking_from_01=Transform.from_translation(4, 5, 3))
        self.assertPointClose(world.position("second"), (3, -3, 0))
        result = world.transform(world.frame("first", "03"), world.frame("second", "01"))
        self.assertPointClose(result.apply_point((1, 0, 0)), (-3, -4, -0.00875))
        graph = world.to_graph()
        self.assertPointClose(graph.transform_point(world.world_frame, world.frame("second"),
                                                   (1, 0, 0)), (3, -4, 0))

    def test_fixed_world_keeps_initial_pose_when_reference_moves(self):
        phone = DeviceFrames()
        world = DeviceWorld.from_reference_01("first", phone,
                                             tracking_from_01=self.reference_pose())
        moved = self.reference_pose() @ Transform.from_translation(.2, .3, .4)
        world.set_device("first", phone, tracking_from_01=moved)
        self.assertTrue(world.tracking_from_world.is_close(self.reference_pose()))
        self.assertPointClose(world.position("first"), (.2, .3, .4))

    def test_following_world_rebases_every_device_after_rotation(self):
        phone = DeviceFrames()
        initial = self.reference_pose()
        world = DeviceWorld.from_reference_01("first", phone, tracking_from_01=initial,
                                             mode="reference_following")
        world.set_device("second", phone,
                         tracking_from_01=initial @ Transform.from_translation(.5, .1, .2))
        quarter_turn = Transform.from_rotation_translation(
            ((0, -1, 0), (1, 0, 0), (0, 0, 1)), (.1, 0, 0),
        )
        world.set_device("first", phone, tracking_from_01=initial @ quarter_turn)
        self.assertTrue(world.world_from_frame("first").is_close(Transform.identity()))
        self.assertPointClose(world.position("second"), (.1, -.4, .2))

    def test_unknown_device_or_optical_frame_does_not_resolve(self):
        phone = DeviceFrames(revision=4)
        world = DeviceWorld.from_reference_01("first", phone,
                                             tracking_from_01=Transform.identity())
        with self.assertRaises(UnknownTransformError):
            world.position("unseen")
        for frame in ("11'''", "11'"):
            with self.subTest(frame=frame), self.assertRaises(UnknownTransformError):
                world.world_from_frame("first", frame)
            name = world.frame("first", frame)
            with self.subTest(same_frame=frame), self.assertRaises(UnknownTransformError):
                world.transform(name, name)

    def test_pose_validation_and_graph_snapshot_independence(self):
        phone = DeviceFrames()
        for bad in ("", "bad:id"):
            with self.subTest(device_id=bad), self.assertRaises(ValueError):
                DeviceWorld.from_reference_01(bad, phone, tracking_from_01=Transform.identity())
        with self.assertRaises(ValueError):
            DeviceWorld.from_reference_01("phone", phone, tracking_from_01=Transform.identity(),
                                         mode="automatic")
        world = DeviceWorld.from_reference_01("phone", phone,
                                             tracking_from_01=Transform.identity())
        before = world.to_graph()
        world.set_device("phone", phone, tracking_from_01=Transform.from_translation(1, 2, 3))
        self.assertPointClose(before.transform("world:00", world.frame("phone")).translation,
                              (0, 0, 0))
        self.assertPointClose(world.position("phone"), (1, 2, 3))

    def test_canonical_prime_aliases_and_exported_graph_are_independent(self):
        calibrated = DeviceFrames(revision=4, transforms_01_from_frame={
            "11'''": Transform.from_translation(.03, .04, .05),
        })
        world = DeviceWorld.from_reference_01("phone", calibrated,
                                             tracking_from_01=Transform.identity())
        transform = world.transform("world:00", "phone:iPhone17Pro_11‴")
        self.assertPointClose(transform.translation, (.03, .04, .05))
        exported = world.to_graph()
        exported.set_transform("world:00", world.frame("phone"),
                               Transform.from_translation(3, 4, 5), status="illustrative")
        self.assertPointClose(world.position("phone"), (0, 0, 0))

    def test_quaternion_roundtrip_including_half_turns(self):
        axes = ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 2, 3))
        for axis in axes:
            length = sum(v*v for v in axis) ** .5
            for angle in (0, pi/2, pi, 3*pi/2, 2*pi/3):
                q = (cos(angle/2), *(v / length * sin(angle/2) for v in axis))
                transform = Transform.from_quaternion_translation(q, (.1, -.2, .3))
                restored = Transform.from_quaternion_translation(transform.quaternion_wxyz,
                                                                  transform.translation)
                with self.subTest(axis=axis, angle=angle):
                    self.assertTrue(transform.is_close(restored))
                    self.assertAlmostEqual(sum(x*x for x in transform.quaternion_wxyz), 1)
        x_to_y = Transform.from_quaternion_translation((1, 0, 0, 1))
        self.assertPointClose(x_to_y.apply_direction((1, 0, 0)), (0, 1, 0))
        for bad in ((0, 0, 0, 0), (1, 0, 0), (1, float("nan"), 0, 0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Transform.from_quaternion_translation(bad)


if __name__ == "__main__":
    unittest.main()
