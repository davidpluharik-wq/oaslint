"""Tests for the text renderer."""

from __future__ import annotations

import unittest

from oaslint.model import Finding, LintResult, Stats
from oaslint.render import finding_line, plural, render_lint


class HelperTests(unittest.TestCase):
    def test_plural(self):
        self.assertEqual(plural(1, "error"), "1 error")
        self.assertEqual(plural(0, "error"), "0 errors")
        self.assertEqual(plural(2, "warning"), "2 warnings")

    def test_finding_line(self):
        finding = Finding(
            code="info-missing", severity="error", pointer="#/info", message="missing"
        )
        self.assertEqual(finding_line(finding), "error [info-missing] #/info: missing")


class RenderTests(unittest.TestCase):
    def test_clean_result(self):
        result = LintResult(
            openapi_version="3.0.3",
            title="Sample",
            stats=Stats(paths=1, operations=2, components=3, schemas=1),
        )
        self.assertEqual(
            render_lint(result),
            "Sample (OpenAPI 3.0.3)\n1 path, 2 operations, 3 components, 1 schema\nno findings\n",
        )

    def test_untitled_document(self):
        result = LintResult(openapi_version="3.1.0")
        lines = render_lint(result).splitlines()
        self.assertEqual(lines[0], "(untitled) (OpenAPI 3.1.0)")
        self.assertEqual(lines[1], "0 paths, 0 operations, 0 components, 0 schemas")
        self.assertEqual(lines[2], "no findings")

    def test_result_with_findings(self):
        result = LintResult(
            openapi_version="3.0.3",
            title="Sample",
            stats=Stats(paths=1, operations=1),
            findings=[
                Finding("a", "error", "#/a", "first problem"),
                Finding("b", "warning", "#/b", "second problem"),
                Finding("c", "warning", "#/c", "third problem"),
            ],
        )
        text = render_lint(result)
        self.assertTrue(text.endswith("\n"))
        lines = text.splitlines()
        self.assertEqual(lines[2], "error [a] #/a: first problem")
        self.assertEqual(lines[3], "warning [b] #/b: second problem")
        self.assertEqual(lines[4], "warning [c] #/c: third problem")
        self.assertEqual(lines[5], "3 findings: 1 error, 2 warnings")

    def test_singular_finding_counts(self):
        result = LintResult(findings=[Finding("a", "error", "#/a", "only one")])
        self.assertTrue(render_lint(result).endswith("1 finding: 1 error, 0 warnings\n"))
        result = LintResult(findings=[Finding("a", "warning", "#/a", "one warning")])
        self.assertTrue(render_lint(result).endswith("1 finding: 0 errors, 1 warning\n"))


if __name__ == "__main__":
    unittest.main()
