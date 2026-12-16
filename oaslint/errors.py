"""Exceptions raised by the oaslint library."""

from __future__ import annotations


class OasLintError(Exception):
    """Base class for errors reported without a traceback.

    ``exit_code`` is 2 for usage, input and parsing problems and 1 when a lint
    run reports findings.
    """

    exit_code = 2


class InputError(OasLintError):
    """A file or value could not be read or parsed as the expected input."""


class RefError(OasLintError):
    """A local JSON pointer could not be resolved."""

    def __init__(self, message: str, code: str = "ref-invalid") -> None:
        super().__init__(message)
        self.code = code
