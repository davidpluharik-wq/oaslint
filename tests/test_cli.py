"""Tests for the command line interface."""

from __future__ import annotations

import json
import unittest

from oaslint import __version__
from oaslint.lint import lint_file
from oaslint.render import render_lint
from tests.support import (
    ROOT,
    TempDirTestCase,
    minimal_document,
    run_cli,
    run_tool,
)

EXAMPLES = ROOT / "examples"


class CliLintTests(TempDirTestCase):
    def test_valid_document_text_output(self):
        code, out, err = run_cli("lint", str(EXAMPLES / "valid.json"))
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertTrue(out.startswith("Petstore Lite (OpenAPI 3.0.3)\n"))
        self.assertTrue(out.endswith("no findings\n"))

    def test_text_output_matches_renderer(self):
        code, out, _ = run_cli("lint", str(EXAMPLES / "issues.json"))
        self.assertEqual(code, 1)
        expected = render_lint(lint_file(EXAMPLES / "issues.json"))
        self.assertEqual(out, expected)

    def test_issues_exit_one_with_summary(self):
        code, out, err = run_cli("lint", str(EXAMPLES / "issues.json"))
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("error [operation-id-duplicate]", out)
        self.assertIn("9 findings: 5 errors, 4 warnings\n", out)

    def test_json_after_subcommand(self):
        code, out, err = run_cli("lint", str(EXAMPLES / "valid.json"), "--json")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertEqual(data["openapi"], "3.0.3")
        self.assertEqual(
            data["stats"], {"paths": 2, "operations": 4, "components": 5, "schemas": 3}
        )
        self.assertEqual(data["findings"], [])
        self.assertEqual(
            [op["operation_id"] for op in data["operations"]],
            ["listPets", "createPet", "getPet", "deletePet"],
        )

    def test_json_before_subcommand(self):
        code, out, err = run_cli("--json", "lint", str(EXAMPLES / "valid.json"))
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertTrue(json.loads(out)["ok"])

    def test_json_with_findings_exits_one(self):
        code, out, err = run_cli("lint", str(EXAMPLES / "issues.json"), "--json")
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        data = json.loads(out)
        self.assertFalse(data["ok"])
        self.assertEqual(data["errors"], 5)
        self.assertEqual(data["warnings"], 4)
        self.assertEqual(len(data["findings"]), 9)
        self.assertEqual(set(data["findings"][0]), {"code", "severity", "pointer", "message"})

    def test_parseable_json_has_no_extra_text(self):
        code, out, err = run_cli("lint", str(EXAMPLES / "issues.json"), "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["title"], "Petstore Issues")
        self.assertEqual(err, "")


class CliErrorTests(TempDirTestCase):
    def test_missing_file(self):
        code, out, err = run_cli("lint", str(self.tmp / "missing.json"))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("oaslint: cannot read"))
        self.assertNotIn("Traceback", err)

    def test_invalid_json(self):
        path = self.write("broken.json", "{oops")
        code, out, err = run_cli("lint", str(path))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("invalid JSON in", err)
        self.assertIn("line 1", err)
        self.assertNotIn("Traceback", err)

    def test_non_utf8_file(self):
        path = self.tmp / "binary.json"
        path.write_bytes(b"\xff\xfe")
        code, out, err = run_cli("lint", str(path))
        self.assertEqual(code, 2)
        self.assertIn("not valid UTF-8", err)
        self.assertNotIn("Traceback", err)

    def test_unsupported_version(self):
        path = self.write_json("old.json", {"openapi": "2.0", "info": {}, "paths": {}})
        code, _, err = run_cli("lint", str(path))
        self.assertEqual(code, 2)
        self.assertIn("unsupported OpenAPI version", err)
        self.assertNotIn("Traceback", err)

    def test_non_object_document(self):
        path = self.write_json("list.json", [1, 2])
        code, _, err = run_cli("lint", str(path))
        self.assertEqual(code, 2)
        self.assertIn("must be a JSON object", err)

    def test_no_command(self):
        code, out, err = run_cli()
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertEqual(err, "oaslint: a command is required (lint)\n")

    def test_unknown_command(self):
        code, _, err = run_cli("check", "x.json")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("oaslint: "))
        self.assertNotIn("Traceback", err)

    def test_missing_document_argument(self):
        code, _, err = run_cli("lint")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("oaslint: "))

    def test_unknown_option(self):
        code, _, err = run_cli("lint", "--yaml", "x.json")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("oaslint: "))


class CliMetaTests(TempDirTestCase):
    def test_version(self):
        code, out, err = run_cli("--version")
        self.assertEqual(code, 0)
        self.assertEqual(out, "oaslint {}\n".format(__version__))
        self.assertEqual(err, "")

    def test_help(self):
        code, out, err = run_cli("--help")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("usage: oaslint", out)
        self.assertIn("lint", out)
        code, out, err = run_cli("lint", "--help")
        self.assertEqual(code, 0)
        self.assertIn("OpenAPI", out)

    def test_minimal_document_from_file(self):
        path = self.write_json("doc.json", minimal_document())
        code, out, err = run_cli("lint", str(path))
        self.assertEqual(code, 0)
        self.assertEqual(
            out,
            "Sample (OpenAPI 3.0.3)\n1 path, 1 operation, 0 components, 0 schemas\nno findings\n",
        )
        self.assertEqual(err, "")

    def test_module_entry_point(self):
        proc = run_tool("-m", "oaslint", "--version")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "oaslint 0.1.0\n")
        self.assertEqual(proc.stderr, "")

    def test_module_entry_point_lints_example(self):
        proc = run_tool("-m", "oaslint", "lint", "examples/issues.json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertIn("9 findings: 5 errors, 4 warnings", proc.stdout)


if __name__ == "__main__":
    unittest.main()
