"""Examples, README output and packaging documentation stay in sync."""

from __future__ import annotations

import ast
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from oaslint import __version__
from oaslint.lint import lint_file
from tests.support import ROOT, run_tool

EXAMPLES = ROOT / "examples"
EXPECTED_UNIT_TESTS = 246

DEMO_FILES = ["issues.json", "valid.json"]

MIT_TEXT = (
    "MIT License\n"
    "\n"
    "Copyright (c) 2026 David Pluhařík\n"
    "\n"
    "Permission is hereby granted, free of charge, to any person obtaining a copy\n"
    'of this software and associated documentation files (the "Software"), to deal\n'
    "in the Software without restriction, including without limitation the rights\n"
    "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell\n"
    "copies of the Software, and to permit persons to whom the Software is\n"
    "furnished to do so, subject to the following conditions:\n"
    "\n"
    "The above copyright notice and this permission notice shall be included in all\n"
    "copies or substantial portions of the Software.\n"
    "\n"
    'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\n'
    "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\n"
    "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\n"
    "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\n"
    "LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\n"
    "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\n"
    "SOFTWARE.\n"
)


def directory_files(directory: Path) -> list:
    return sorted(
        path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file()
    )


class DemoFileTests(unittest.TestCase):
    def test_make_demo_check_passes(self):
        proc = run_tool("tools/make_demo.py", "--check")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(proc.stdout, "{} is up to date (2 files)\n".format(EXAMPLES))
        self.assertEqual(proc.stderr, "")

    def test_expected_demo_files_exist(self):
        self.assertEqual(directory_files(EXAMPLES), DEMO_FILES)
        for name in DEMO_FILES:
            path = EXAMPLES / name
            self.assertLess(path.stat().st_size, 20_000, name)
            self.assertGreater(path.stat().st_size, 0, name)

    def test_valid_example_document(self):
        document = json.loads((EXAMPLES / "valid.json").read_text(encoding="utf-8"))
        self.assertEqual(document["openapi"], "3.0.3")
        self.assertEqual(document["info"]["title"], "Petstore Lite")
        self.assertEqual(sorted(document["paths"]), ["/pets", "/pets/{petId}"])
        self.assertEqual(sorted(document["components"]["schemas"]), ["Error", "NewPet", "Pet"])
        result = lint_file(EXAMPLES / "valid.json")
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(
            result.stats.to_dict(),
            {"paths": 2, "operations": 4, "components": 5, "schemas": 3},
        )
        self.assertEqual(
            [entry.operation_id for entry in result.operations],
            ["listPets", "createPet", "getPet", "deletePet"],
        )

    def test_issues_example_findings(self):
        result = lint_file(EXAMPLES / "issues.json")
        self.assertFalse(result.ok)
        self.assertEqual((result.errors, result.warnings), (5, 4))
        self.assertEqual(
            [(finding.code, finding.severity) for finding in result.findings],
            [
                ("operation-id-missing", "warning"),
                ("response-status-invalid", "error"),
                ("schema-range-invalid", "error"),
                ("operation-id-duplicate", "error"),
                ("schema-required-undefined", "warning"),
                ("path-parameter-undeclared", "error"),
                ("path-parameter-missing", "error"),
                ("component-unused", "warning"),
                ("tag-unused", "warning"),
            ],
        )
        self.assertEqual(
            result.stats.to_dict(),
            {"paths": 3, "operations": 4, "components": 3, "schemas": 3},
        )

    def test_issues_example_content(self):
        text = (EXAMPLES / "issues.json").read_text(encoding="utf-8")
        for phrase in (
            '"title": "Petstore Issues"',
            '"/pets/{petId}"',
            '"operationId": "listPets"',
            '"minimum": 10',
            '"maximum": 2',
            '"6xx"',
            '"Orphan"',
            '"store"',
        ):
            self.assertIn(phrase, text, phrase)
        self.assertTrue(text.endswith("\n"))

    def test_make_demo_out_writes_expected_files(self):
        with tempfile.TemporaryDirectory(prefix="oaslint-demo-test-") as tmp:
            out = Path(tmp) / "examples"
            proc = run_tool("tools/make_demo.py", "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertEqual(proc.stdout, "wrote {} (2 files)\n".format(out))
            self.assertEqual(proc.stderr, "")
            self.assertEqual(directory_files(out), DEMO_FILES)
            for name in DEMO_FILES:
                self.assertEqual(
                    (out / name).read_text(encoding="utf-8"),
                    (EXAMPLES / name).read_text(encoding="utf-8"),
                )

    def test_generator_is_deterministic(self):
        with tempfile.TemporaryDirectory(prefix="oaslint-demo-a-") as first:
            with tempfile.TemporaryDirectory(prefix="oaslint-demo-b-") as second:
                for directory in (first, second):
                    proc = run_tool("tools/make_demo.py", "--out", directory)
                    self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                    self.assertEqual(proc.stderr, "")
                for name in DEMO_FILES:
                    self.assertEqual(
                        (Path(first) / name).read_text(encoding="utf-8"),
                        (Path(second) / name).read_text(encoding="utf-8"),
                    )

    def test_check_demo_detects_extra_missing_or_modified_files(self):
        cases = ("extra", "missing_issues", "changed_valid")
        for case in cases:
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory(prefix="oaslint-demo-stale-") as tmp:
                    copy = Path(tmp) / "examples"
                    shutil.copytree(str(EXAMPLES), str(copy))
                    if case == "extra":
                        (copy / "extra.txt").write_text("stray", encoding="utf-8")
                    elif case == "missing_issues":
                        (copy / "issues.json").unlink()
                    else:
                        path = copy / "valid.json"
                        path.write_text(
                            path.read_text(encoding="utf-8").replace("Petstore Lite", "Changed"),
                            encoding="utf-8",
                        )
                    proc = run_tool("tools/make_demo.py", "--out", str(copy), "--check")
                    self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                    self.assertIn("out of date", proc.stdout)
                    self.assertEqual(proc.stderr, "")

    def test_check_demo_missing_directory(self):
        with tempfile.TemporaryDirectory(prefix="oaslint-demo-missing-") as tmp:
            missing = Path(tmp) / "examples-not-here"
            proc = run_tool("tools/make_demo.py", "--out", str(missing), "--check")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("does not exist", proc.stdout)
        self.assertEqual(proc.stderr, "")


class DocumentationTests(unittest.TestCase):
    def test_check_readme_script_matches_current_output(self):
        proc = run_tool("scripts/check_readme.py")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout, "2 of 2 documented command blocks match real output\n")
        self.assertEqual(proc.stderr, "")

    def test_readme_documents_commands_sections_and_behavior(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for phrase in (
            "# oaslint",
            "## What it does",
            "## Quick start",
            "## Install",
            "## Commands",
            "## JSON output",
            "## Finding codes",
            "## Exit codes and errors",
            "## Scope and versions",
            "## Development",
            "## Limitations",
            "## License",
            "oaslint lint",
            "--json",
            "--version",
            "0.1.0",
            "Python 3.9",
            "MIT",
            "zero runtime dependencies",
            "without a",
            "traceback",
            "Offline",
            "OpenAPI 3.0.x or 3.1.x JSON",
            "YAML",
            "External file or URL",
            "No network access",
            "does not enforce",
        ):
            self.assertIn(phrase, text, phrase)
        self.assertNotIn("@" + "@", text)
        self.assertNotIn("TO" + "DO", text)

    def test_readme_documents_finding_codes_and_exit_codes(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for phrase in (
            "operation-id-duplicate",
            "operation-id-missing",
            "path-parameter-missing",
            "path-parameter-undeclared",
            "path-parameter-required",
            "component-unused",
            "schema-type-invalid",
            "schema-range-invalid",
            "schema-keyword-version",
            "ref-unresolved",
            "ref-cycle",
            "security-unknown",
            "Exit codes and errors",
            "stderr",
            "stdout",
            "x-` extension fields are ignored",
            "Only local same-document `$ref` pointers",
        ):
            self.assertIn(phrase, text, phrase)

    def test_readme_console_blocks_are_only_the_checked_ones(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        blocks = text.split("```console\n")[1:]
        self.assertEqual(len(blocks), 2)
        commands = [block.splitlines()[0] for block in blocks]
        self.assertEqual(
            commands,
            [
                "$ oaslint lint examples/valid.json",
                "$ oaslint lint examples/issues.json",
            ],
        )

    def test_readme_json_example_matches_cli(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        parts = text.split("```json\n")
        self.assertEqual(len(parts), 2)
        documented = json.loads(parts[1].split("```")[0])
        proc = run_tool("-m", "oaslint", "lint", "examples/valid.json", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), documented)
        self.assertEqual(
            set(documented),
            {"ok", "openapi", "title", "errors", "warnings", "stats", "operations", "findings"},
        )
        self.assertTrue(documented["ok"])
        self.assertEqual(documented["findings"], [])

    def test_changelog_is_current(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Changelog\n\n## 0.1.0\n\nFirst release.\n"))
        for phrase in (
            "oaslint lint FILE [--json]",
            "OpenAPI 3.0.x or 3.1.x JSON",
            "operation-id-duplicate",
            "path-parameter-missing",
            "component-unused",
            "security-scheme-invalid",
            "Exit codes",
            "Python 3.9",
            "zero runtime dependencies",
            "MIT licensed",
        ):
            self.assertIn(phrase, text, phrase)
        self.assertEqual(
            text.rstrip("\n").splitlines()[-1],
            "- Python 3.9+, zero runtime dependencies, {} unit tests; MIT licensed.".format(
                EXPECTED_UNIT_TESTS
            ),
        )

    def test_ci_workflow_shape(self):
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for phrase in (
            'python-version: ["3.9", "3.11", "3.13", "3.14"]',
            "actions/checkout@v7",
            "actions/setup-python@v7",
            "python -m pip install -e .",
            "python -m unittest discover -s tests -t . -v",
            "oaslint --version",
            "oaslint lint examples/valid.json",
            "oaslint lint examples/issues.json",
            "oaslint lint examples/issues.json --json",
            "oaslint lint missing.json",
            "test $? -eq 1",
            "test $? -eq 2",
            'python-version: "3.12"',
            "python tools/make_demo.py --check",
            "python scripts/check_readme.py",
            "ruff==0.17.7",
            "ruff check .",
            "ruff format --check .",
        ):
            self.assertIn(phrase, text, phrase)


class PackagingTests(unittest.TestCase):
    def pyproject(self) -> str:
        return (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    def test_readme_is_shipped_as_project_readme(self):
        pyproject = self.pyproject()
        self.assertIn('readme = "README.md"', pyproject)
        self.assertIn('oaslint = "oaslint.cli:main"', pyproject)
        self.assertIn('license-files = ["LICENSE"]', pyproject)
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for phrase in (
            "include LICENSE",
            "include README.md",
            "include CHANGELOG.md",
            "recursive-include examples *",
            "recursive-include tests *.py",
            "recursive-include scripts *.py",
            "recursive-include tools *.py",
        ):
            self.assertIn(phrase, manifest, phrase)

    def test_pyproject_metadata(self):
        pyproject = self.pyproject()
        for phrase in (
            'name = "oaslint"',
            'version = "0.1.0"',
            'requires-python = ">=3.9"',
            'license = "MIT"',
            "David Pluhařík",
            "https://github.com/davidpluharik-wq/oaslint",
            "Offline OpenAPI 3.x JSON linter",
            "line-length = 100",
            'target-version = "py39"',
            'select = ["E", "F", "I", "B"]',
            'ignore = ["E501"]',
            'known-first-party = ["oaslint"]',
            'oaslint = ["py.typed"]',
            'packages = ["oaslint"]',
            '"openapi"',
            '"oas"',
            '"api"',
            '"lint"',
            '"json"',
            '"schema"',
            '"cli"',
            '"validator"',
        ):
            self.assertIn(phrase, pyproject, phrase)

    def test_no_runtime_dependencies_declared(self):
        pyproject = self.pyproject()
        self.assertNotIn("dependencies", pyproject)
        self.assertNotIn("optional-dependencies", pyproject)

    def test_package_imports_only_stdlib(self):
        allowed = {
            "__future__",
            "argparse",
            "collections",
            "dataclasses",
            "json",
            "pathlib",
            "re",
            "sys",
            "typing",
            "urllib",
        }
        for path in sorted((ROOT / "oaslint").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                for name in names:
                    if name == "oaslint":
                        continue
                    self.assertIn(name, allowed, "{} imports {}".format(path.name, name))

    def test_package_module_list(self):
        names = sorted(path.name for path in (ROOT / "oaslint").glob("*.py"))
        self.assertEqual(
            names,
            [
                "__init__.py",
                "__main__.py",
                "cli.py",
                "components.py",
                "errors.py",
                "lint.py",
                "loader.py",
                "model.py",
                "pointer.py",
                "render.py",
                "schema.py",
            ],
        )

    def test_tools_and_scripts_import_only_stdlib(self):
        allowed = {
            "__future__",
            "argparse",
            "json",
            "pathlib",
            "subprocess",
            "sys",
            "typing",
        }
        for directory in ("tools", "scripts"):
            for path in sorted((ROOT / directory).glob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    names = []
                    if isinstance(node, ast.Import):
                        names = [alias.name.split(".")[0] for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        names = [node.module.split(".")[0]]
                    for name in names:
                        self.assertIn(name, allowed, "{} imports {}".format(path.name, name))

    def test_version_is_consistent(self):
        self.assertEqual(__version__, "0.1.0")
        init = (ROOT / "oaslint" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn('__version__ = "0.1.0"', init)
        self.assertTrue((ROOT / "oaslint" / "py.typed").is_file())
        self.assertEqual((ROOT / "LICENSE").read_text(encoding="utf-8"), MIT_TEXT)

    def test_publish_script_metadata(self):
        text = (ROOT / "publish.sh").read_text(encoding="utf-8")
        for phrase in (
            'REPO="davidpluharik-wq/oaslint"',
            "v0.1.0",
            "Offline OpenAPI 3.x JSON linter",
            '"api","cli","json","lint","oas","openapi","schema","validator"',
        ):
            self.assertIn(phrase, text, phrase)
        self.assertEqual(text.count('"names":'), 1)
        self.assertIn("8 topics", text)


if __name__ == "__main__":
    unittest.main()
