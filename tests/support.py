"""Shared helpers for the oaslint test suite."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple

from oaslint.cli import main
from oaslint.lint import lint_document
from oaslint.model import LintResult

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args: str) -> Tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args))
    except SystemExit as exc:
        value = exc.code
        code = value if isinstance(value, int) else (0 if value is None else 2)
    return code, out.getvalue(), err.getvalue()


def run_tool(*args: str) -> Any:
    return subprocess.run(
        [sys.executable, *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def minimal_document(version: str = "3.0.3", **extra: Any) -> Dict[str, Any]:
    document: Dict[str, Any] = {
        "openapi": version,
        "info": {"title": "Sample", "version": "1.0.0"},
        "paths": {
            "/ping": {
                "get": {
                    "operationId": "ping",
                    "responses": {"200": {"description": "pong"}},
                }
            }
        },
    }
    document.update(extra)
    return document


def operation(path: str = "/items", method: str = "get", **fields: Any) -> Dict[str, Any]:
    body: Dict[str, Any] = {
        "operationId": "op" + method,
        "responses": {"200": {"description": "ok"}},
    }
    body.update(fields)
    return {path: {method: body}}


def lint(doc: Any) -> LintResult:
    return lint_document(doc)


def codes(result: LintResult) -> List[str]:
    return [finding.code for finding in result.findings]


def findings(result: LintResult, code: str) -> List[Any]:
    return [finding for finding in result.findings if finding.code == code]


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory(prefix="oaslint-test-")
        self.addCleanup(self._tempdir.cleanup)
        self.tmp = Path(self._tempdir.name)

    def write(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_json(self, name: str, data: Any) -> Path:
        return self.write(name, json.dumps(data))
