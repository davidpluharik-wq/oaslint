"""Tests for JSON loading and OpenAPI version detection."""

from __future__ import annotations

import unittest

from oaslint.errors import InputError
from oaslint.loader import detect_family, load_json_file, parse_document
from tests.support import TempDirTestCase


class ParseDocumentTests(unittest.TestCase):
    def test_parse_valid_json(self):
        self.assertEqual(parse_document('{"a": [1, 2]}'), {"a": [1, 2]})

    def test_parse_invalid_json_reports_position(self):
        with self.assertRaises(InputError) as caught:
            parse_document("{not json")
        message = str(caught.exception)
        self.assertIn("invalid JSON", message)
        self.assertIn("line 1", message)
        self.assertEqual(caught.exception.exit_code, 2)

    def test_parse_accepts_any_json_scalar(self):
        self.assertEqual(parse_document("3"), 3)
        self.assertIsNone(parse_document("null"))


class LoadFileTests(TempDirTestCase):
    def test_loads_document_from_file(self):
        path = self.write_json("doc.json", {"openapi": "3.1.0"})
        self.assertEqual(load_json_file(path), {"openapi": "3.1.0"})

    def test_missing_file_is_input_error(self):
        with self.assertRaises(InputError) as caught:
            load_json_file(self.tmp / "missing.json")
        self.assertIn("cannot read", str(caught.exception))

    def test_directory_is_input_error(self):
        with self.assertRaises(InputError):
            load_json_file(self.tmp)

    def test_invalid_json_mentions_file(self):
        path = self.write("broken.json", '{"openapi": "3.0.3",}')
        with self.assertRaises(InputError) as caught:
            load_json_file(path)
        message = str(caught.exception)
        self.assertIn("invalid JSON", message)
        self.assertIn("broken.json", message)
        self.assertIn("line 1", message)

    def test_non_utf8_file_is_input_error(self):
        path = self.tmp / "binary.json"
        path.write_bytes(b"\xff\xfe\x00")
        with self.assertRaises(InputError):
            load_json_file(path)


class DetectFamilyTests(unittest.TestCase):
    def test_openapi_30(self):
        self.assertEqual(detect_family({"openapi": "3.0.3"}), ("3.0.3", "3.0"))
        self.assertEqual(detect_family({"openapi": "3.0.10"}), ("3.0.10", "3.0"))

    def test_openapi_31(self):
        self.assertEqual(detect_family({"openapi": "3.1.0"}), ("3.1.0", "3.1"))
        self.assertEqual(detect_family({"openapi": "3.1.2"}), ("3.1.2", "3.1"))

    def test_document_must_be_object(self):
        for value in ([], "3.0.3", 3, None):
            with self.subTest(value=value):
                with self.assertRaises(InputError) as caught:
                    detect_family(value)
                self.assertIn("JSON object", str(caught.exception))

    def test_missing_version(self):
        with self.assertRaises(InputError) as caught:
            detect_family({"info": {}})
        self.assertIn("openapi", str(caught.exception))

    def test_non_string_version(self):
        with self.assertRaises(InputError):
            detect_family({"openapi": 3.1})

    def test_unsupported_versions(self):
        for version in ("2.0", "3.2.0", "4.0.0", "3.0", "3.1.0-rc1", "three"):
            with self.subTest(version=version):
                with self.assertRaises(InputError) as caught:
                    detect_family({"openapi": version})
                self.assertIn("unsupported OpenAPI version", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
