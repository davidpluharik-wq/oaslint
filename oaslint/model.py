"""Data types shared by the oaslint modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    """A single lint finding tied to a JSON Pointer in the document."""

    code: str
    severity: str
    pointer: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": self.severity,
            "pointer": self.pointer,
            "message": self.message,
        }


@dataclass(frozen=True)
class OperationSummary:
    """One operations entry discovered under paths or webhooks."""

    path: str
    method: str
    operation_id: str = ""
    parameters: int = 0
    responses: int = 0
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "path": self.path,
            "operation_id": self.operation_id,
            "parameters": self.parameters,
            "responses": self.responses,
            "tags": list(self.tags),
        }


@dataclass(frozen=True)
class Stats:
    """Counts of the main OpenAPI objects in a document."""

    paths: int = 0
    operations: int = 0
    components: int = 0
    schemas: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "paths": self.paths,
            "operations": self.operations,
            "components": self.components,
            "schemas": self.schemas,
        }


@dataclass(frozen=True)
class LintResult:
    """Combined lint result for one OpenAPI document."""

    openapi_version: str = ""
    title: str = ""
    stats: Stats = field(default_factory=Stats)
    operations: list[OperationSummary] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return sum(1 for finding in self.findings if finding.severity == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for finding in self.findings if finding.severity == "warning")

    @property
    def ok(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "openapi": self.openapi_version,
            "title": self.title,
            "errors": self.errors,
            "warnings": self.warnings,
            "stats": self.stats.to_dict(),
            "operations": [operation.to_dict() for operation in self.operations],
            "findings": [finding.to_dict() for finding in self.findings],
        }
