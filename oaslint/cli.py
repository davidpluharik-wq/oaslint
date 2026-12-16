"""Command line interface for oaslint."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from oaslint import __version__
from oaslint.errors import OasLintError
from oaslint.lint import lint_file
from oaslint.render import render_lint


class CliParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        sys.stderr.write(f"oaslint: {message}\n")
        raise SystemExit(2)


def dump_json(data: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(data, indent=2) + "\n")


def build_parser() -> CliParser:
    parser = CliParser(
        prog="oaslint",
        description=(
            "Offline OpenAPI 3.x JSON linter: resolves local $ref pointers, checks paths, "
            "operations, parameters, responses and schemas, and reports unused components."
        ),
    )
    parser.add_argument("--version", action="version", version=f"oaslint {__version__}")
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="emit JSON instead of text (accepted before or after the subcommand)",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    common = CliParser(add_help=False)
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit JSON instead of text",
    )

    lint = subparsers.add_parser(
        "lint",
        parents=[common],
        help="lint an OpenAPI 3.0 or 3.1 JSON document",
        description=(
            "Read an OpenAPI 3.0.x or 3.1.x JSON document, resolve local $ref pointers and "
            "report structural findings. Exits 1 when any finding is reported."
        ),
    )
    lint.add_argument("document", metavar="FILE", help="OpenAPI JSON document to lint")
    lint.set_defaults(func=cmd_lint)

    return parser


def cmd_lint(args: argparse.Namespace) -> int:
    result = lint_file(Path(args.document))
    if args.json:
        dump_json(result.to_dict())
    else:
        sys.stdout.write(render_lint(result))
    return 0 if result.ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not getattr(args, "command", None):
        parser.error("a command is required (lint)")
    try:
        return int(args.func(args))
    except OasLintError as exc:
        sys.stderr.write(f"oaslint: {exc}\n")
        return exc.exit_code
