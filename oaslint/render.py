"""Text rendering for lint results."""

from __future__ import annotations

from oaslint.model import Finding, LintResult


def plural(count: int, word: str) -> str:
    return "{} {}".format(count, word if count == 1 else word + "s")


def finding_line(finding: Finding) -> str:
    return f"{finding.severity} [{finding.code}] {finding.pointer}: {finding.message}"


def render_lint(result: LintResult) -> str:
    title = result.title or "(untitled)"
    lines: list[str] = [
        f"{title} (OpenAPI {result.openapi_version})",
        "{}, {}, {}, {}".format(
            plural(result.stats.paths, "path"),
            plural(result.stats.operations, "operation"),
            plural(result.stats.components, "component"),
            plural(result.stats.schemas, "schema"),
        ),
    ]
    for finding in result.findings:
        lines.append(finding_line(finding))
    if result.findings:
        lines.append(
            "{}: {}, {}".format(
                plural(len(result.findings), "finding"),
                plural(result.errors, "error"),
                plural(result.warnings, "warning"),
            )
        )
    else:
        lines.append("no findings")
    return "\n".join(lines) + "\n"
