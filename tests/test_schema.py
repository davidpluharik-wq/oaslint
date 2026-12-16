"""Tests for OpenAPI 3.0 and 3.1 Schema Object checks."""

from __future__ import annotations

import unittest
from typing import Any, List

from oaslint.model import LintResult
from tests.support import codes, findings, lint, minimal_document


def lint_schema(schema: Any, version: str = "3.0.3") -> LintResult:
    document = minimal_document(version)
    document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
        "application/json": {"schema": {"$ref": "#/components/schemas/S"}}
    }
    document["components"] = {"schemas": {"S": schema}}
    return lint(document)


def codes_for(schema: Any, version: str = "3.0.3") -> List[str]:
    return codes(lint_schema(schema, version))


class BasicSchemaTests(unittest.TestCase):
    def test_valid_object_schema_has_no_findings(self):
        result = lint_schema(
            {
                "type": "object",
                "required": ["name"],
                "properties": {
                    "name": {"type": "string", "minLength": 1, "maxLength": 50},
                    "age": {"type": "integer", "minimum": 0, "maximum": 150},
                },
                "additionalProperties": False,
            }
        )
        self.assertEqual(result.findings, [])

    def test_boolean_schema_requires_31(self):
        self.assertIn("schema-boolean", codes_for(True, "3.0.3"))
        self.assertEqual(codes_for(True, "3.1.0"), [])

    def test_non_object_schema(self):
        self.assertIn("schema-invalid", codes_for("string"))
        self.assertIn("schema-invalid", codes_for(["type", "string"]))

    def test_ref_cycle_and_unresolved_ref(self):
        document = minimal_document("3.0.3")
        document["components"] = {"schemas": {"Loop": {"$ref": "#/components/schemas/Loop"}}}
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {"schema": {"$ref": "#/components/schemas/Loop"}}
        }
        self.assertIn("ref-cycle", codes(lint(document)))
        bad = lint_schema({"$ref": "#/components/schemas/Missing"})
        self.assertIn("ref-unresolved", codes(bad))

    def test_ref_siblings_warn_only_in_30(self):
        document = minimal_document("3.0.3")
        document["components"] = {
            "schemas": {
                "Target": {"type": "string"},
                "S": {"$ref": "#/components/schemas/Target", "description": "alias"},
            }
        }
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {"schema": {"$ref": "#/components/schemas/S"}}
        }
        result = lint(document)
        self.assertIn("ref-siblings-ignored", codes(result))
        document["openapi"] = "3.1.0"
        self.assertEqual(lint(document).findings, [])

    def test_shared_ref_findings_are_reported_once(self):
        document = minimal_document("3.0.3")
        document["components"] = {"schemas": {"Bad": {"type": "nope"}}}
        for path in ("/a", "/b"):
            document["paths"][path] = {
                "get": {
                    "operationId": "op" + path[1:],
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/Bad"}}
                            },
                        }
                    },
                }
            }
        result = lint(document)
        self.assertEqual(codes(result).count("schema-type-invalid"), 1)

    def test_nested_depth_limit(self):
        schema: Any = {"type": "string"}
        for _ in range(70):
            schema = {"type": "object", "properties": {"child": schema}}
        self.assertIn("schema-depth", codes_for(schema))


class TypeEnumRequiredTests(unittest.TestCase):
    def test_type_names(self):
        for kind in ("string", "number", "integer", "boolean", "array", "object"):
            with self.subTest(kind=kind):
                self.assertEqual(codes_for({"type": kind}), [])
        self.assertEqual(codes_for({"type": "nope"}), ["schema-type-invalid"])
        self.assertEqual(codes_for({"type": "null"}, "3.0.3"), ["schema-type-invalid"])
        self.assertEqual(codes_for({"type": "null"}, "3.1.0"), [])

    def test_type_arrays_only_in_31(self):
        self.assertEqual(codes_for({"type": ["string", "null"]}, "3.0.3"), ["schema-type-invalid"])
        self.assertEqual(codes_for({"type": ["string", "null"]}, "3.1.0"), [])

    def test_type_array_validation(self):
        self.assertIn("schema-type-invalid", codes_for({"type": []}, "3.1.0"))
        self.assertIn("schema-type-invalid", codes_for({"type": ["string", "string"]}, "3.1.0"))
        self.assertIn("schema-type-invalid", codes_for({"type": ["string", "bad"]}, "3.1.0"))
        self.assertIn("schema-type-invalid", codes_for({"type": ["string", 3]}, "3.1.0"))

    def test_type_non_string_non_list(self):
        self.assertIn("schema-type-invalid", codes_for({"type": 5}))
        self.assertIn("schema-type-invalid", codes_for({"type": True}))

    def test_enum_validation(self):
        self.assertEqual(codes_for({"enum": ["a", "b"]}), [])
        self.assertIn("schema-enum-invalid", codes_for({"enum": []}))
        self.assertIn("schema-enum-invalid", codes_for({"enum": "a"}))
        result = lint_schema({"enum": ["a", "b", "a"]})
        self.assertEqual(codes(result), ["schema-enum-duplicate"])
        self.assertEqual(result.warnings, 1)

    def test_enum_with_objects_and_numbers(self):
        self.assertEqual(codes_for({"enum": [{"a": 1}, {"a": 2}, 1, True, None]}), [])
        self.assertIn("schema-enum-duplicate", codes_for({"enum": [{"a": 1}, {"a": 1}]}))

    def test_required_validation(self):
        schema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
        self.assertEqual(codes_for(schema), [])
        self.assertIn("schema-required-invalid", codes_for({"required": "a"}))
        self.assertIn("schema-required-invalid", codes_for({"required": [1]}))
        self.assertIn("schema-required-invalid", codes_for({"required": [""]}))
        self.assertIn("schema-required-invalid", codes_for({"required": ["a", "a"]}))

    def test_required_undefined_warning(self):
        schema = {"type": "object", "properties": {"a": {}}, "required": ["a", "b"]}
        result = lint_schema(schema)
        self.assertEqual(codes(result), ["schema-required-undefined"])
        self.assertIn("'b'", findings(result, "schema-required-undefined")[0].message)

    def test_required_without_properties(self):
        schema = {"type": "object", "additionalProperties": False, "required": ["a"]}
        self.assertIn("schema-required-undefined", codes_for(schema))
        self.assertEqual(codes_for({"type": "object", "required": ["a"]}), [])


class StructureTests(unittest.TestCase):
    def test_properties_shape(self):
        self.assertIn("schema-invalid", codes_for({"properties": []}))
        self.assertIn("schema-invalid", codes_for({"properties": {"": {"type": "string"}}}))
        self.assertIn("schema-type-invalid", codes_for({"properties": {"a": {"type": "bad"}}}))

    def test_pattern_properties(self):
        schema = {"patternProperties": {"^x-": {"type": "string"}}}
        self.assertIn("schema-keyword-version", codes_for(schema, "3.0.3"))
        self.assertEqual(codes_for(schema, "3.1.0"), [])
        self.assertIn(
            "schema-pattern-invalid", codes_for({"patternProperties": {"[": {}}}, "3.1.0")
        )
        self.assertIn("schema-pattern-invalid", codes_for({"patternProperties": {"": {}}}, "3.1.0"))
        self.assertIn("schema-invalid", codes_for({"patternProperties": []}, "3.1.0"))

    def test_additional_properties_and_property_names(self):
        self.assertEqual(codes_for({"additionalProperties": False}), [])
        self.assertEqual(codes_for({"additionalProperties": {"type": "string"}}), [])
        self.assertIn("schema-invalid", codes_for({"additionalProperties": "no"}))
        self.assertIn("schema-type-invalid", codes_for({"additionalProperties": {"type": "bad"}}))
        self.assertEqual(codes_for({"propertyNames": {"pattern": "^[a-z]+$"}}), [])
        self.assertIn("schema-invalid", codes_for({"propertyNames": True}))

    def test_defs_and_definitions_are_checked(self):
        schema = {"$defs": {"Thing": {"type": "bad"}}}
        result = lint_schema(schema, "3.1.0")
        self.assertEqual(codes(result), ["schema-type-invalid"])
        self.assertEqual(
            codes_for({"definitions": {"Thing": {"type": "bad"}}}), ["schema-type-invalid"]
        )

    def test_items(self):
        self.assertEqual(codes_for({"type": "array", "items": {"type": "string"}}), [])
        self.assertIn("schema-invalid", codes_for({"type": "array", "items": []}))
        self.assertIn("schema-invalid", codes_for({"type": "array", "items": "string"}))
        self.assertIn("schema-type-invalid", codes_for({"type": "array", "items": {"type": "bad"}}))

    def test_prefix_items_and_contains(self):
        schema = {"prefixItems": [{"type": "string"}, {"type": "integer"}]}
        self.assertEqual(codes_for(schema, "3.1.0"), [])
        self.assertIn("schema-keyword-version", codes_for(schema, "3.0.3"))
        self.assertIn("schema-invalid", codes_for({"prefixItems": []}, "3.1.0"))
        self.assertIn("schema-invalid", codes_for({"prefixItems": "x"}, "3.1.0"))
        self.assertEqual(codes_for({"contains": {"type": "integer"}}, "3.1.0"), [])
        self.assertIn("schema-invalid", codes_for({"contains": 5}, "3.1.0"))
        self.assertIn("schema-type-invalid", codes_for({"contains": {"type": "bad"}}, "3.1.0"))

    def test_unevaluated_keywords_are_checked(self):
        self.assertEqual(codes_for({"unevaluatedItems": {"type": "string"}}, "3.1.0"), [])
        self.assertEqual(codes_for({"unevaluatedProperties": False}, "3.1.0"), [])
        self.assertIn(
            "schema-type-invalid", codes_for({"unevaluatedProperties": {"type": "bad"}}, "3.1.0")
        )

    def test_combinators(self):
        for keyword in ("allOf", "anyOf", "oneOf"):
            with self.subTest(keyword=keyword):
                self.assertEqual(codes_for({keyword: [{"type": "string"}]}), [])
                self.assertIn("schema-combinator-invalid", codes_for({keyword: []}))
                self.assertIn("schema-combinator-invalid", codes_for({keyword: {}}))
                self.assertIn("schema-type-invalid", codes_for({keyword: [{"type": "bad"}]}))

    def test_not_and_conditionals(self):
        self.assertEqual(codes_for({"not": {"type": "string"}}), [])
        self.assertIn("schema-invalid", codes_for({"not": "string"}))
        self.assertIn("schema-type-invalid", codes_for({"not": {"type": "bad"}}))
        schema = {
            "if": {"type": "string"},
            "then": {"type": "integer"},
            "else": {"type": "boolean"},
        }
        self.assertEqual(codes_for(schema, "3.1.0"), [])
        self.assertIn("schema-keyword-version", codes_for(schema, "3.1.0".replace("3.1", "3.0")))
        self.assertEqual(codes_for({"then": "bad"}), ["schema-keyword-version"])

    def test_dependencies_schema(self):
        self.assertEqual(codes_for({"dependencies": {"a": {"type": "string"}}}), [])
        self.assertIn("schema-type-invalid", codes_for({"dependencies": {"a": {"type": "bad"}}}))
        self.assertEqual(codes_for({"dependencies": {"a": ["b"]}}), [])


class NumberAndCountTests(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(codes_for({"minimum": 1, "maximum": 5}), [])
        self.assertIn("schema-range-invalid", codes_for({"minimum": 5, "maximum": 1}))
        self.assertIn("schema-bounds-invalid", codes_for({"minimum": "1"}))
        self.assertIn("schema-bounds-invalid", codes_for({"maximum": True}))

    def test_exclusive_bounds_in_30(self):
        self.assertEqual(codes_for({"minimum": 0, "exclusiveMinimum": True}), [])
        self.assertEqual(codes_for({"maximum": 10, "exclusiveMaximum": False}), [])
        self.assertIn("schema-exclusive-invalid", codes_for({"exclusiveMinimum": True}))
        self.assertIn("schema-exclusive-invalid", codes_for({"exclusiveMinimum": 3}))
        self.assertIn("schema-exclusive-invalid", codes_for({"exclusiveMaximum": "yes"}))

    def test_exclusive_bounds_in_31(self):
        self.assertEqual(codes_for({"exclusiveMinimum": 0, "exclusiveMaximum": 10}, "3.1.0"), [])
        self.assertIn("schema-exclusive-invalid", codes_for({"exclusiveMinimum": True}, "3.1.0"))
        self.assertIn("schema-exclusive-invalid", codes_for({"exclusiveMaximum": "1"}, "3.1.0"))

    def test_multiple_of(self):
        self.assertEqual(codes_for({"multipleOf": 0.5}), [])
        self.assertIn("schema-multiple-of-invalid", codes_for({"multipleOf": 0}))
        self.assertIn("schema-multiple-of-invalid", codes_for({"multipleOf": -2}))
        self.assertIn("schema-multiple-of-invalid", codes_for({"multipleOf": True}))
        self.assertIn("schema-multiple-of-invalid", codes_for({"multipleOf": "2"}))

    def test_length_counts(self):
        self.assertEqual(codes_for({"minLength": 1, "maxLength": 5}), [])
        self.assertIn("schema-length-invalid", codes_for({"minLength": -1}))
        self.assertIn("schema-length-invalid", codes_for({"maxLength": 1.5}))
        self.assertIn("schema-length-invalid", codes_for({"minLength": True}))
        self.assertIn("schema-length-invalid", codes_for({"minLength": 5, "maxLength": 2}))

    def test_items_and_properties_counts(self):
        self.assertEqual(codes_for({"minItems": 0, "maxItems": 3}), [])
        self.assertIn("schema-items-count-invalid", codes_for({"minItems": -1}))
        self.assertIn("schema-items-count-invalid", codes_for({"minItems": 4, "maxItems": 2}))
        self.assertEqual(codes_for({"minProperties": 1, "maxProperties": 2}), [])
        self.assertIn("schema-properties-count-invalid", codes_for({"maxProperties": "2"}))
        self.assertIn(
            "schema-properties-count-invalid",
            codes_for({"minProperties": 3, "maxProperties": 1}),
        )


class MiscKeywordTests(unittest.TestCase):
    def test_pattern(self):
        self.assertEqual(codes_for({"pattern": "^[a-z]+$"}), [])
        self.assertIn("schema-pattern-invalid", codes_for({"pattern": "["}))
        self.assertIn("schema-pattern-invalid", codes_for({"pattern": 5}))

    def test_string_and_boolean_fields(self):
        self.assertEqual(
            codes_for(
                {
                    "type": "string",
                    "format": "email",
                    "title": "Email",
                    "description": "An email",
                    "deprecated": False,
                    "contentEncoding": "base64",
                    "contentMediaType": "text/plain",
                }
            ),
            [],
        )
        for field in ("format", "title", "description", "contentEncoding", "contentMediaType"):
            with self.subTest(field=field):
                self.assertIn("schema-invalid", codes_for({field: 5}))
        for field in ("uniqueItems", "readOnly", "writeOnly", "deprecated"):
            with self.subTest(field=field):
                self.assertIn("schema-invalid", codes_for({field: "yes"}))

    def test_read_only_and_write_only_both(self):
        result = lint_schema({"type": "string", "readOnly": True, "writeOnly": True})
        self.assertEqual(codes(result), ["schema-read-write-both"])
        self.assertEqual(result.warnings, 1)

    def test_discriminator(self):
        valid = {"discriminator": {"propertyName": "kind", "mapping": {"cat": "#/x"}}}
        self.assertEqual(codes_for(valid), [])
        self.assertIn("schema-discriminator-invalid", codes_for({"discriminator": "kind"}))
        self.assertIn("schema-discriminator-invalid", codes_for({"discriminator": {}}))
        self.assertIn(
            "schema-discriminator-invalid", codes_for({"discriminator": {"propertyName": 1}})
        )
        self.assertIn(
            "schema-discriminator-invalid",
            codes_for({"discriminator": {"propertyName": "k", "mapping": []}}),
        )
        self.assertIn(
            "schema-discriminator-invalid",
            codes_for({"discriminator": {"propertyName": "k", "mapping": {"a": 1}}}),
        )

    def test_31_only_keywords_warn_in_30(self):
        for keyword, value in (
            ("const", "x"),
            ("prefixItems", [{"type": "string"}]),
            ("$defs", {"T": {"type": "string"}}),
            ("patternProperties", {"^a": {"type": "string"}}),
            ("if", {"type": "string"}),
        ):
            with self.subTest(keyword=keyword):
                result = lint_schema({keyword: value}, "3.0.3")
                self.assertIn("schema-keyword-version", codes(result))
                self.assertEqual(codes(lint_schema({keyword: value}, "3.1.0")), [])

    def test_if_alone_warns_in_30_but_not_31(self):
        self.assertIn("schema-keyword-version", codes_for({"if": {"type": "string"}}, "3.0.3"))

    def test_nullable(self):
        self.assertEqual(codes_for({"type": "string", "nullable": True}), [])
        self.assertIn("schema-nullable-invalid", codes_for({"nullable": "yes"}))
        self.assertEqual(
            codes_for({"type": ["string", "null"]}, "3.1.0"),
            [],
        )
        result = lint_schema({"type": "string", "nullable": True}, "3.1.0")
        self.assertEqual(codes(result), ["schema-nullable-removed"])
        self.assertEqual(result.warnings, 1)


if __name__ == "__main__":
    unittest.main()
