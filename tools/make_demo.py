#!/usr/bin/env python3
"""Generate or verify the deterministic example documents used by the README.

Usage:
    python tools/make_demo.py [--out DIR]
    python tools/make_demo.py --check [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "examples"


def _pet_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["id", "name"],
        "properties": {
            "id": {"type": "integer", "format": "int64", "readOnly": True},
            "name": {"type": "string", "minLength": 1},
            "tag": {"type": "string"},
        },
    }


def _new_pet_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["name"],
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "tag": {"type": "string"},
        },
    }


def _error_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["code", "message"],
        "properties": {
            "code": {"type": "integer"},
            "message": {"type": "string"},
        },
    }


def _valid_document() -> dict[str, Any]:
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "Petstore Lite",
            "version": "1.0.0",
            "description": "Small deterministic example API for oaslint.",
        },
        "tags": [{"name": "pets", "description": "Pet operations"}],
        "paths": {
            "/pets": {
                "get": {
                    "operationId": "listPets",
                    "tags": ["pets"],
                    "summary": "List pets",
                    "parameters": [
                        {
                            "name": "limit",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "integer", "minimum": 1, "maximum": 100},
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "A list of pets",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "array",
                                        "items": {"$ref": "#/components/schemas/Pet"},
                                    }
                                }
                            },
                        },
                        "default": {"$ref": "#/components/responses/Error"},
                    },
                },
                "post": {
                    "operationId": "createPet",
                    "tags": ["pets"],
                    "summary": "Create a pet",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/NewPet"}}
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Created pet",
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}
                            },
                        },
                        "400": {"$ref": "#/components/responses/Error"},
                    },
                },
            },
            "/pets/{petId}": {
                "parameters": [{"$ref": "#/components/parameters/PetId"}],
                "get": {
                    "operationId": "getPet",
                    "tags": ["pets"],
                    "summary": "Fetch one pet",
                    "responses": {
                        "200": {
                            "description": "The pet",
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}
                            },
                        },
                        "404": {"$ref": "#/components/responses/Error"},
                    },
                },
                "delete": {
                    "operationId": "deletePet",
                    "tags": ["pets"],
                    "summary": "Delete one pet",
                    "responses": {
                        "204": {"description": "Deleted"},
                        "404": {"$ref": "#/components/responses/Error"},
                    },
                },
            },
        },
        "components": {
            "schemas": {
                "Pet": _pet_schema(),
                "NewPet": _new_pet_schema(),
                "Error": _error_schema(),
            },
            "parameters": {
                "PetId": {
                    "name": "petId",
                    "in": "path",
                    "required": True,
                    "description": "Numeric id of the pet",
                    "schema": {"type": "integer", "format": "int64"},
                }
            },
            "responses": {
                "Error": {
                    "description": "Unexpected error",
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/Error"}}
                    },
                }
            },
        },
    }


def _issue_document() -> dict[str, Any]:
    return {
        "openapi": "3.0.3",
        "info": {"title": "Petstore Issues", "version": "0.1.0"},
        "tags": [{"name": "pets"}, {"name": "store"}],
        "paths": {
            "/pets": {
                "get": {
                    "operationId": "listPets",
                    "tags": ["pets"],
                    "responses": {
                        "200": {
                            "description": "A list of pets",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "array",
                                        "items": {"$ref": "#/components/schemas/LegacyPet"},
                                    }
                                }
                            },
                        }
                    },
                },
                "post": {
                    "operationId": "listPets",
                    "tags": ["pets"],
                    "requestBody": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/NewPet"}}
                        }
                    },
                    "responses": {"201": {"description": "Created"}},
                },
            },
            "/pets/{petId}": {
                "get": {
                    "operationId": "getPet",
                    "tags": ["pets"],
                    "parameters": [
                        {
                            "name": "id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        }
                    ],
                    "responses": {"200": {"description": "The pet"}},
                }
            },
            "/health": {
                "get": {
                    "responses": {
                        "200": {"description": "Healthy"},
                        "6xx": {"description": "Invalid status key"},
                    }
                }
            },
        },
        "components": {
            "schemas": {
                "LegacyPet": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "count": {"type": "integer", "minimum": 10, "maximum": 2},
                    },
                },
                "NewPet": {
                    "type": "object",
                    "required": ["name", "species"],
                    "properties": {"name": {"type": "string"}},
                },
                "Orphan": {"type": "string", "enum": ["a", "b"]},
            }
        },
    }


def _dump(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def build_files() -> dict[str, str]:
    return {
        "valid.json": _dump(_valid_document()),
        "issues.json": _dump(_issue_document()),
    }


def existing_files(directory: Path) -> list[str]:
    if not directory.exists():
        return []
    return sorted(
        path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file()
    )


def write_files(directory: Path, files: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def check_files(directory: Path, files: dict[str, str]) -> list[str]:
    if not directory.exists():
        return [f"{directory} does not exist"]
    problems: list[str] = []
    on_disk = existing_files(directory)
    expected = sorted(files)
    for name in on_disk:
        if name not in files:
            problems.append(f"unexpected file {name}")
    for name in expected:
        if name not in on_disk:
            problems.append(f"missing file {name}")
            continue
        if (directory / name).read_text(encoding="utf-8") != files[name]:
            problems.append(f"changed file {name}")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="example directory")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the directory instead of writing it",
    )
    args = parser.parse_args(argv)
    directory = Path(args.out)
    files = build_files()
    if args.check:
        problems = check_files(directory, files)
        if problems:
            for problem in problems:
                print(f"out of date: {problem}")
            return 1
        print(f"{directory} is up to date ({len(files)} files)")
        return 0
    write_files(directory, files)
    print(f"wrote {directory} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
