"""Shape validation for OpenAPI 3.0 and 3.1 Schema Objects."""

from __future__ import annotations

import json
import re
from typing import Any

from oaslint.errors import RefError
from oaslint.pointer import merge_pointer

TYPES_30 = ("string", "number", "integer", "boolean", "array", "object")
TYPES_31 = TYPES_30 + ("null",)
KEYWORDS_31_ONLY = ("const", "prefixItems", "$defs", "patternProperties", "if")
MAX_DEPTH = 64


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return repr(value)


class SchemaChecker:
    """Validates schema objects using the linter for findings and the resolver."""

    def __init__(self, linter: Any) -> None:
        self.linter = linter
        self.family = linter.family
        self.checked: set[str] = linter.checked_schemas

    def error(self, code: str, pointer: str, message: str) -> None:
        self.linter.add(code, "error", pointer, message)

    def warning(self, code: str, pointer: str, message: str) -> None:
        self.linter.add(code, "warning", pointer, message)

    def check(self, node: Any, pointer: str, depth: int = 0) -> None:
        if pointer in self.checked:
            return
        self.checked.add(pointer)
        if depth > MAX_DEPTH:
            self.error(
                "schema-depth",
                pointer,
                f"schema nesting exceeds {MAX_DEPTH} levels",
            )
            return
        if isinstance(node, bool):
            if self.family != "3.1":
                self.error(
                    "schema-boolean",
                    pointer,
                    "boolean schemas require OpenAPI 3.1; use an object schema",
                )
            return
        if not isinstance(node, dict):
            self.error("schema-invalid", pointer, "schema must be an object")
            return

        if "$ref" in node:
            self._check_ref(node, pointer, depth)
            if self.family == "3.0":
                return

        for keyword in KEYWORDS_31_ONLY:
            if keyword in node and self.family == "3.0":
                self.warning(
                    "schema-keyword-version",
                    merge_pointer(pointer, keyword),
                    f"'{keyword}' is an OpenAPI 3.1 / JSON Schema 2020-12 keyword",
                )
        if self.family == "3.0" and ("then" in node or "else" in node):
            self.warning(
                "schema-keyword-version",
                pointer,
                "'if'/'then'/'else' conditionals require OpenAPI 3.1",
            )

        self._check_type(node, pointer)
        self._check_enum(node, pointer)
        self._check_required(node, pointer)
        self._check_properties(node, pointer, depth)
        self._check_items(node, pointer, depth)
        self._check_combinators(node, pointer, depth)
        self._check_numbers(node, pointer)
        self._check_counts(node, pointer)
        self._check_misc(node, pointer, depth)
        if "nullable" in node:
            if self.family == "3.1":
                self.warning(
                    "schema-nullable-removed",
                    merge_pointer(pointer, "nullable"),
                    "'nullable' is not supported in OpenAPI 3.1; use type: [..., 'null']",
                )
            elif not isinstance(node["nullable"], bool):
                self.error(
                    "schema-nullable-invalid",
                    merge_pointer(pointer, "nullable"),
                    "nullable must be a boolean",
                )

    def _check_ref(self, node: dict, pointer: str, depth: int) -> None:
        ref_pointer = merge_pointer(pointer, "$ref")
        try:
            target, target_raw = self.linter.resolver.ref_chain(node, pointer)
        except RefError as exc:
            self.error(exc.code, ref_pointer, str(exc))
            return
        if self.family == "3.0" and len(node) > 1:
            siblings = sorted(key for key in node if key != "$ref")
            self.warning(
                "ref-siblings-ignored",
                ref_pointer,
                "sibling keys next to $ref are ignored in OpenAPI 3.0: {}".format(
                    ", ".join(siblings)
                ),
            )
        self.check(target, "#" + target_raw, depth + 1)

    def _check_type(self, node: dict, pointer: str) -> None:
        if "type" not in node:
            return
        pointer = merge_pointer(pointer, "type")
        value = node["type"]
        allowed = TYPES_31 if self.family == "3.1" else TYPES_30
        if isinstance(value, str):
            if value not in allowed:
                self.error(
                    "schema-type-invalid",
                    pointer,
                    f"type {value!r} is not valid for OpenAPI {self.family}",
                )
            return
        if isinstance(value, list):
            if self.family == "3.0":
                self.error(
                    "schema-type-invalid",
                    pointer,
                    "type arrays require OpenAPI 3.1",
                )
                return
            if not value:
                self.error("schema-type-invalid", pointer, "type array must not be empty")
                return
            seen: list[str] = []
            for item in value:
                if not isinstance(item, str) or item not in allowed:
                    self.error(
                        "schema-type-invalid",
                        pointer,
                        f"type {item!r} is not a valid type name",
                    )
                    return
                if item in seen:
                    self.error(
                        "schema-type-invalid",
                        pointer,
                        f"type {item!r} is listed more than once",
                    )
                    return
                seen.append(item)
            return
        self.error(
            "schema-type-invalid",
            pointer,
            "type must be a string{}".format(
                " or an array of strings" if self.family == "3.1" else ""
            ),
        )

    def _check_enum(self, node: dict, pointer: str) -> None:
        if "enum" not in node:
            return
        pointer = merge_pointer(pointer, "enum")
        value = node["enum"]
        if not isinstance(value, list) or not value:
            self.error("schema-enum-invalid", pointer, "enum must be a non-empty array")
            return
        seen: set[str] = set()
        for item in value:
            key = _canonical(item)
            if key in seen:
                self.warning(
                    "schema-enum-duplicate",
                    pointer,
                    f"enum lists {key} more than once",
                )
                return
            seen.add(key)

    def _check_required(self, node: dict, pointer: str) -> None:
        if "required" not in node:
            return
        pointer = merge_pointer(pointer, "required")
        value = node["required"]
        if not isinstance(value, list):
            self.error("schema-required-invalid", pointer, "required must be an array of names")
            return
        names: list[str] = []
        for index, item in enumerate(value):
            if not isinstance(item, str) or not item:
                self.error(
                    "schema-required-invalid",
                    merge_pointer(pointer, str(index)),
                    "required entries must be non-empty strings",
                )
                return
            if item in names:
                self.error(
                    "schema-required-invalid",
                    merge_pointer(pointer, str(index)),
                    f"required lists {item!r} more than once",
                )
                return
            names.append(item)
        properties = node.get("properties")
        if isinstance(properties, dict):
            for index, name in enumerate(names):
                if name not in properties:
                    self.warning(
                        "schema-required-undefined",
                        merge_pointer(pointer, str(index)),
                        f"required property {name!r} is not declared in properties",
                    )
        elif node.get("additionalProperties") is False:
            for index, name in enumerate(names):
                self.warning(
                    "schema-required-undefined",
                    merge_pointer(pointer, str(index)),
                    f"required property {name!r} has no properties and additionalProperties is false",
                )

    def _check_properties(self, node: dict, pointer: str, depth: int) -> None:
        for keyword in ("properties", "patternProperties", "$defs", "definitions"):
            if keyword not in node:
                continue
            base = merge_pointer(pointer, keyword)
            mapping = node[keyword]
            if not isinstance(mapping, dict):
                self.error("schema-invalid", base, f"{keyword} must be an object")
                continue
            for name in sorted(mapping):
                child = merge_pointer(base, name)
                if keyword == "patternProperties":
                    if not isinstance(name, str) or not name:
                        self.error("schema-pattern-invalid", child, "pattern must not be empty")
                        continue
                    try:
                        re.compile(name)
                    except re.error as exc:
                        self.error(
                            "schema-pattern-invalid",
                            child,
                            f"invalid pattern: {exc}",
                        )
                        continue
                elif not name:
                    self.error("schema-invalid", child, "property name must not be empty")
                    continue
                self.check(mapping[name], child, depth + 1)
        if "additionalProperties" in node:
            value = node["additionalProperties"]
            child = merge_pointer(pointer, "additionalProperties")
            if isinstance(value, bool):
                pass
            elif isinstance(value, dict):
                self.check(value, child, depth + 1)
            else:
                self.error(
                    "schema-invalid",
                    child,
                    "additionalProperties must be a boolean or a schema object",
                )
        if "propertyNames" in node:
            value = node["propertyNames"]
            child = merge_pointer(pointer, "propertyNames")
            if isinstance(value, dict):
                self.check(value, child, depth + 1)
            else:
                self.error("schema-invalid", child, "propertyNames must be a schema object")

    def _check_items(self, node: dict, pointer: str, depth: int) -> None:
        if "items" in node:
            base = merge_pointer(pointer, "items")
            value = node["items"]
            if isinstance(value, list):
                self.error(
                    "schema-invalid",
                    base,
                    "items must be a single schema; use prefixItems for tuples in OpenAPI 3.1",
                )
            elif isinstance(value, (dict, bool)):
                self.check(value, base, depth + 1)
            else:
                self.error("schema-invalid", base, "items must be a schema object")
        for keyword in ("prefixItems", "contains"):
            if keyword not in node:
                continue
            base = merge_pointer(pointer, keyword)
            value = node[keyword]
            if keyword == "prefixItems":
                if not isinstance(value, list) or not value:
                    self.error(
                        "schema-invalid",
                        base,
                        "prefixItems must be a non-empty array of schemas",
                    )
                    continue
                for index, item in enumerate(value):
                    self.check(item, merge_pointer(base, str(index)), depth + 1)
            elif isinstance(value, (dict, bool)):
                self.check(value, base, depth + 1)
            else:
                self.error("schema-invalid", base, "contains must be a schema object")
        for keyword in ("unevaluatedItems", "unevaluatedProperties"):
            if keyword in node and isinstance(node[keyword], (dict, bool)):
                self.check(node[keyword], merge_pointer(pointer, keyword), depth + 1)

    def _check_combinators(self, node: dict, pointer: str, depth: int) -> None:
        for keyword in ("allOf", "anyOf", "oneOf"):
            if keyword not in node:
                continue
            base = merge_pointer(pointer, keyword)
            value = node[keyword]
            if not isinstance(value, list) or not value:
                self.error(
                    "schema-combinator-invalid",
                    base,
                    f"{keyword} must be a non-empty array of schemas",
                )
                continue
            for index, item in enumerate(value):
                self.check(item, merge_pointer(base, str(index)), depth + 1)
        for keyword in ("not", "if", "then", "else"):
            if keyword not in node:
                continue
            if keyword in ("if", "then", "else") and self.family == "3.0":
                continue
            base = merge_pointer(pointer, keyword)
            value = node[keyword]
            if isinstance(value, (dict, bool)):
                self.check(value, base, depth + 1)
            else:
                self.error("schema-invalid", base, f"{keyword} must be a schema object")

    def _check_numbers(self, node: dict, pointer: str) -> None:
        for keyword in ("minimum", "maximum"):
            if keyword in node and not _is_number(node[keyword]):
                self.error(
                    "schema-bounds-invalid",
                    merge_pointer(pointer, keyword),
                    f"{keyword} must be a number",
                )
        if _is_number(node.get("minimum")) and _is_number(node.get("maximum")):
            if node["minimum"] > node["maximum"]:
                self.error(
                    "schema-range-invalid",
                    pointer,
                    "minimum {} is greater than maximum {}".format(
                        node["minimum"], node["maximum"]
                    ),
                )
        for keyword in ("exclusiveMinimum", "exclusiveMaximum"):
            if keyword not in node:
                continue
            child = merge_pointer(pointer, keyword)
            value = node[keyword]
            if self.family == "3.0":
                if not isinstance(value, bool):
                    self.error(
                        "schema-exclusive-invalid",
                        child,
                        f"{keyword} must be a boolean in OpenAPI 3.0",
                    )
                elif value and not _is_number(node.get(keyword.replace("exclusive", "").lower())):
                    bound = keyword.replace("exclusive", "").lower()
                    self.error(
                        "schema-exclusive-invalid",
                        child,
                        f"{keyword}: true requires {bound}",
                    )
            elif not _is_number(value):
                self.error(
                    "schema-exclusive-invalid",
                    child,
                    f"{keyword} must be a number in OpenAPI 3.1",
                )
        if "multipleOf" in node:
            child = merge_pointer(pointer, "multipleOf")
            value = node["multipleOf"]
            if not _is_number(value) or value <= 0:
                self.error(
                    "schema-multiple-of-invalid",
                    child,
                    "multipleOf must be a number greater than 0",
                )

    def _check_counts(self, node: dict, pointer: str) -> None:
        groups = (
            (
                ("minLength", "maxLength"),
                "schema-length-invalid",
                "{} must be a non-negative integer",
            ),
            (
                ("minItems", "maxItems"),
                "schema-items-count-invalid",
                "{} must be a non-negative integer",
            ),
            (
                ("minProperties", "maxProperties"),
                "schema-properties-count-invalid",
                "{} must be a non-negative integer",
            ),
        )
        for (low, high), code, message in groups:
            for keyword in (low, high):
                if keyword not in node:
                    continue
                value = node[keyword]
                if not _is_int(value) or value < 0:
                    self.error(code, merge_pointer(pointer, keyword), message.format(keyword))
            if _is_int(node.get(low)) and _is_int(node.get(high)):
                if node[low] > node[high]:
                    self.error(
                        code,
                        pointer,
                        f"{low} {node[low]} is greater than {high} {node[high]}",
                    )

    def _check_misc(self, node: dict, pointer: str, depth: int) -> None:
        if "pattern" in node:
            child = merge_pointer(pointer, "pattern")
            value = node["pattern"]
            if not isinstance(value, str):
                self.error("schema-pattern-invalid", child, "pattern must be a string")
            else:
                try:
                    re.compile(value)
                except re.error as exc:
                    self.error(
                        "schema-pattern-invalid",
                        child,
                        f"invalid pattern: {exc}",
                    )
        for keyword in (
            "format",
            "title",
            "description",
            "contentEncoding",
            "contentMediaType",
        ):
            if keyword in node and not isinstance(node[keyword], str):
                self.error(
                    "schema-invalid",
                    merge_pointer(pointer, keyword),
                    f"{keyword} must be a string",
                )
        for keyword in ("uniqueItems", "readOnly", "writeOnly", "deprecated"):
            if keyword in node and not isinstance(node[keyword], bool):
                self.error(
                    "schema-invalid",
                    merge_pointer(pointer, keyword),
                    f"{keyword} must be a boolean",
                )
        if node.get("readOnly") is True and node.get("writeOnly") is True:
            self.warning(
                "schema-read-write-both",
                pointer,
                "readOnly and writeOnly are both true; the property can never be sent or returned",
            )
        if "discriminator" in node:
            self._check_discriminator(
                node["discriminator"], merge_pointer(pointer, "discriminator")
            )
        if "dependencies" in node and isinstance(node["dependencies"], dict):
            for name in sorted(node["dependencies"]):
                dep = node["dependencies"][name]
                if isinstance(dep, dict):
                    self.check(dep, merge_pointer(pointer, "dependencies", name), depth + 1)

    def _check_discriminator(self, value: Any, pointer: str) -> None:
        if not isinstance(value, dict):
            self.error(
                "schema-discriminator-invalid",
                pointer,
                "discriminator must be an object",
            )
            return
        property_name = value.get("propertyName")
        if not isinstance(property_name, str) or not property_name:
            self.error(
                "schema-discriminator-invalid",
                pointer,
                "discriminator requires a non-empty propertyName",
            )
        if "mapping" in value:
            mapping = value["mapping"]
            if not isinstance(mapping, dict):
                self.error(
                    "schema-discriminator-invalid",
                    merge_pointer(pointer, "mapping"),
                    "discriminator mapping must be an object",
                )
            else:
                for key in sorted(mapping):
                    if not isinstance(mapping[key], str):
                        self.error(
                            "schema-discriminator-invalid",
                            merge_pointer(pointer, "mapping", key),
                            "discriminator mapping values must be strings",
                        )
