from __future__ import annotations

import json
from importlib.resources import files
import unittest

from asmagic.Device import (
    UnknownDefinitionError, get_definition, get_model, list_definitions,
    normalize_definition_name,
)


class CatalogTests(unittest.TestCase):
    def test_exact_01_name_and_nominal_apple_dimensions(self):
        definition = get_definition("iPhone17Pro_01", revision=1)
        self.assertEqual(definition["definition_name"], "iPhone17Pro_01")
        self.assertEqual(definition["model_key"], "iPhone17Pro")
        self.assertEqual(definition["frame_code"], "01")
        self.assertEqual(definition["prime_count"], 0)
        self.assertEqual(definition["status"], "defined")
        self.assertEqual(definition["measurement_status"], "nominal")
        self.assertEqual(definition["dimensions"]["width_m"], 0.07185)
        self.assertEqual(definition["dimensions"]["height_m"], 0.15001)
        self.assertEqual(definition["dimension_provenance"]["width_m"]["source_value"], "71.85")
        self.assertEqual(definition["sources"][1]["drawing_sheet"], "1 of 4")
        self.assertIsInstance(definition["coordinate_rule_provenance"], dict)
        self.assertTrue(definition["coordinate_rule_provenance"])
        center = definition["origin"]["portrait_top_left_uv_m"]
        self.assertAlmostEqual(center[0], definition["dimensions"]["width_m"] / 2)
        self.assertAlmostEqual(center[1], definition["dimensions"]["height_m"] / 2)

    def test_01_does_not_require_unknown_back_datum_or_camera_extrinsics(self):
        definition = get_definition("iPhone17Pro_01", revision=1)
        self.assertIsNone(definition["dimensions"]["screen_to_back_m"])
        self.assertEqual(definition["required_parameters"], ["orientation"])
        self.assertEqual(definition["axes"]["z"], "screen_outward")
        self.assertNotIn("matrix", definition)
        back = get_definition("iPhone17Pro_03", revision=1)
        self.assertEqual(back["status"], "provisional")
        self.assertIsNone(back["origin"]["position_in_01_m"])

    def test_unicode_primes_are_explicit_canonical_aliases(self):
        for glyph, ascii_primes in (("′", "'"), ("″", "''"), ("‴", "'''")):
            with self.subTest(glyph=glyph):
                canonical = "iPhone17Pro_11" + ascii_primes
                self.assertEqual(normalize_definition_name("iPhone17Pro_11" + glyph, revision=1), canonical)
                self.assertEqual(get_definition("iPhone17Pro_11" + glyph, revision=1)["definition_name"], canonical)
        self.assertEqual(get_definition("iPhone17Pro_11‴", revision=1)["prime_count"], 3)

    def test_malformed_or_lookalike_names_are_rejected(self):
        for name in ("iPhone17Pro_1", "iPhone17Pro_001", " iPhone17Pro_01", "iPhone17Pro_01 ",
                     "iPhone 17 Pro_01", "iPhone17Pro_11’", "iPhone17Pro_11''''", "iPhone17Pro_11`",
                     "../iPhone17Pro_01", "iPhone17Pro_01\n", "iPhone17Pro_０１", "iPhone17Pro_01/../../x"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                get_definition(name, revision=1)
        for value in (None, 1, ["iPhone17Pro_01"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_definition_name(value, revision=1)

    def test_unknown_model_code_and_case_are_not_silently_matched(self):
        for name in ("iphone17pro_01", "iPhone19Pro_01", "iPhone17Pro_99", "iPhone17Pro_01'"):
            with self.subTest(name=name):
                with self.assertRaises(UnknownDefinitionError):
                    get_definition(name, revision=1)
                with self.assertRaises(UnknownDefinitionError):
                    normalize_definition_name(name, revision=1)
        with self.assertRaises(UnknownDefinitionError):
            get_model("../iPhone17Pro", revision=1)

    def test_unknown_revision_never_falls_back(self):
        for revision in (6, 100):
            with self.subTest(revision=revision):
                with self.assertRaises(UnknownDefinitionError):
                    get_definition("iPhone17Pro_01", revision=revision)
                with self.assertRaises(UnknownDefinitionError):
                    get_model("iPhone17Pro", revision=revision)
        for revision in (0, -1, True, 1.0, "1", []):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                get_definition("iPhone17Pro_01", revision=revision)

    def test_revision2_adds_numeric_projected_datums_without_rewriting_revision1(self):
        old = get_model("iPhone17Pro", revision=1)
        current = get_model("iPhone17Pro", revision=2)
        self.assertEqual(get_definition("iPhone17Pro_01", revision=1)["definition_revision"], 1)
        self.assertIsNone(old["dimensions"]["screen_to_back_m"])
        self.assertEqual(old["frame_definitions"]["03"]["status"], "provisional")
        self.assertEqual(old["frame_definitions"]["04"]["status"], "provisional")
        self.assertEqual(len(old["frame_definitions"]), 21)
        self.assertEqual(current["dimensions"]["screen_to_back_m"], 0.00875)
        self.assertEqual(current["frame_definitions"]["03"]["status"], "defined")
        self.assertEqual(current["frame_definitions"]["04"]["status"], "defined")
        for code in ("11", "12", "13", "14"):
            with self.subTest(code=code):
                self.assertEqual(old["frame_definitions"][code]["status"], "role_only")
                self.assertIsNone(old["frame_definitions"][code]["origin"])
                definition = get_definition("iPhone17Pro_" + code, revision=2)
                self.assertEqual(definition["status"], "defined")
                self.assertEqual(definition["geometry_scope"], "projected_external_component_reference")
                self.assertEqual(definition["origin"]["position_in_portrait_01_m"][2], 0)
                self.assertEqual(definition["axes"]["same_as"], "iPhone17Pro_01")
        self.assertEqual(len(list_definitions(revision=2)), 22)
        self.assertIn("iPhone17Pro_15", list_definitions(revision=2))
        self.assertNotIn("iPhone17Pro_15", list_definitions(revision=1))
        self.assertEqual(normalize_definition_name("iPhone17Pro_15", revision=2), "iPhone17Pro_15")
        with self.assertRaises(UnknownDefinitionError):
            get_definition("iPhone17Pro_15", revision=1)
        with self.assertRaises(UnknownDefinitionError):
            normalize_definition_name("iPhone17Pro_15", revision=1)

    def test_revision3_ui_canvas_and_telephoto_do_not_rewrite_previous_revisions(self):
        current = get_model("iPhone17Pro", revision=3)
        for revision in (1, 2):
            with self.subTest(revision=revision):
                old = get_model("iPhone17Pro", revision=revision)
                self.assertEqual(old["frame_definitions"]["04"]["origin"]["rule"],
                                 "display_oriented_body_rectangle_top_left_on_screen_plane")
                self.assertNotIn("16", old["frame_definitions"])
        canvas = current["frame_definitions"]["04"]
        self.assertEqual(canvas["origin"]["rule"], "ui_canvas_pixel_grid_top_left_on_screen_plane")
        self.assertEqual(canvas["origin"]["active_bounds_native_m"], [0.00264, 0.00264, 0.06921, 0.14737])
        self.assertEqual(current["dimensions"]["display_active_width_m"], 0.06657)
        self.assertEqual(current["dimensions"]["display_active_height_m"], 0.14473)
        self.assertEqual(current["frame_definitions"]["16"]["origin"]["position_in_portrait_01_m"],
                         [0.003565, 0.051015, 0])
        self.assertEqual(len(list_definitions(revision=3)), 23)
        self.assertEqual(normalize_definition_name("iPhone17Pro_16", revision=3), "iPhone17Pro_16")
        self.assertEqual(get_model("iPhone17Pro", revision=1)["definition_revision"], 1)

    def test_reserved_coordinates_and_unknown_extrinsics_stay_explicit(self):
        for code in ("11'", "11''", "13'''"):
            with self.subTest(code=code):
                definition = get_definition("iPhone17Pro_" + code, revision=1)
                self.assertEqual(definition["status"], "reserved")
                self.assertIsNone(definition["origin"])
                self.assertIsNone(definition["axes"])
        camera = get_definition("iPhone17Pro_11'''", revision=1)
        self.assertEqual(camera["extrinsics_to_other_frames"], "unknown")
        self.assertEqual(camera["geometry_scope"], "abstract_optical_convention")
        self.assertEqual(camera["required_parameters"], ["camera_model"])
        self.assertIsNone(camera["origin"]["position_in_01_m"])
        self.assertIsNone(camera["origin"]["position_in_11_m"])
        self.assertEqual(get_definition("iPhone17Pro_00", revision=1)["status"], "contextual")
        for code in ("11", "12", "13", "14"):
            role = get_definition("iPhone17Pro_" + code, revision=1)
            self.assertEqual(role["status"], "role_only")
            self.assertIsNone(role["origin"])
            self.assertIsNone(role["axes"])
            self.assertEqual(role["extrinsics_to_other_frames"], "unknown")

    def test_returned_nested_records_are_independent_copies(self):
        definition = get_definition("iPhone17Pro_01", revision=1)
        definition["dimensions"]["width_m"] = 999
        definition["sources"][0]["title"] = "changed"
        definition["origin"]["position_in_self_m"][0] = 999
        fresh = get_definition("iPhone17Pro_01", revision=1)
        self.assertEqual(fresh["dimensions"]["width_m"], 0.07185)
        self.assertNotEqual(fresh["sources"][0]["title"], "changed")
        self.assertEqual(fresh["origin"]["position_in_self_m"], [0, 0, 0])
        model = get_model("iPhone17Pro", revision=1)
        model["frame_definitions"]["01"]["status"] = "changed"
        self.assertEqual(get_definition("iPhone17Pro_01", revision=1)["status"], "defined")

    def test_listed_definitions_exist_and_fixture_stays_illustrative(self):
        names = list_definitions(revision=1)
        self.assertIsInstance(names, tuple)
        self.assertEqual(names[:2], ("iPhone17Pro_00", "iPhone17Pro_01"))
        self.assertIn("iPhone17Pro_11'''", names)
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertEqual(get_definition(name, revision=1)["definition_name"], name)
        path = files("asmagic.Device").joinpath("data", "conformance-v0.1.json")
        fixture = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(fixture["profile"]["measurement_status"], "illustrative")
        self.assertEqual(fixture["profile"]["model"], "Synthetic fixture")
        self.assertEqual(fixture["profile"]["height_m"], 0.150)


if __name__ == "__main__":
    unittest.main()
