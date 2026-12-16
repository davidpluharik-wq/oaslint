"""Load OpenAPI JSON documents and detect the specification family."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from oaslint.errors import InputError

VERSION_RE = re.compile(r"^3\.(0|1)\.(\d+)$")


def load_json_file(path: Path) -> Any:
    """Read ``path`` and parse it as JSON."""

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise InputError(f"cannot read {path}: file is not valid UTF-8") from None
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}") from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(
            f"invalid JSON in {path}: {exc.msg} at line {exc.lineno}, column {exc.colno}"
        ) from None


def parse_document(text: str) -> Any:
    """Parse JSON text into a Python value."""

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(
            f"invalid JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}"
        ) from None


def detect_family(document: Any) -> tuple[str, str]:
    """Return ``(openapi_version, family)`` where family is ``3.0`` or ``3.1``."""

    if not isinstance(document, dict):
        raise InputError("OpenAPI document must be a JSON object")
    version = document.get("openapi")
    if version is None:
        raise InputError("document has no 'openapi' version field")
    if not isinstance(version, str):
        raise InputError("'openapi' must be a string version such as 3.0.3 or 3.1.0")
    match = VERSION_RE.match(version)
    if not match:
        raise InputError(
            f"unsupported OpenAPI version {version!r}; only 3.0.x and 3.1.x are supported"
        )
    return version, "3." + match.group(1)
