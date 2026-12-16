"""Tests for JSON Pointer helpers and local $ref resolution."""

from __future__ import annotations

import unittest

from oaslint.errors import RefError
from oaslint.pointer import (
    Resolver,
    escape_token,
    format_pointer,
    lookup,
    merge_pointer,
    parse_pointer,
    unescape_token,
)


class TokenTests(unittest.TestCase):
    def test_escape_and_unescape_round_trip(self):
        for token in ("plain", "a/b", "a~b", "~0", "~1", "/~", ""):
            self.assertEqual(unescape_token(escape_token(token)), token)

    def test_escape_token_replaces_tilde_before_slash(self):
        self.assertEqual(escape_token("a~1/b"), "a~01~1b")

    def test_unescape_handles_both_escapes(self):
        self.assertEqual(unescape_token("~1~0~1"), "/~/")


class ParseTests(unittest.TestCase):
    def test_empty_pointer_is_root(self):
        self.assertEqual(parse_pointer(""), [])

    def test_pointer_tokens(self):
        self.assertEqual(parse_pointer("/a/b~1c/d~0e"), ["a", "b/c", "d~e"])

    def test_slash_alone_is_one_empty_token(self):
        self.assertEqual(parse_pointer("/"), [""])

    def test_pointer_must_start_with_slash(self):
        with self.assertRaises(RefError) as caught:
            parse_pointer("a/b")
        self.assertEqual(caught.exception.code, "ref-invalid")

    def test_invalid_escape_raises(self):
        with self.assertRaises(RefError) as caught:
            parse_pointer("/bad~2token")
        self.assertEqual(caught.exception.code, "ref-invalid")

    def test_trailing_tilde_raises(self):
        with self.assertRaises(RefError):
            unescape_token("abc~")

    def test_unescape_keeps_other_characters(self):
        self.assertEqual(unescape_token("hello~0world"), "hello~world")


class FormatTests(unittest.TestCase):
    def test_format_empty_tokens(self):
        self.assertEqual(format_pointer([]), "")

    def test_format_escapes_tokens(self):
        self.assertEqual(format_pointer(["paths", "/pets/{id}", "a~b"]), "/paths/~1pets~1{id}/a~0b")

    def test_merge_pointer(self):
        self.assertEqual(merge_pointer("#/paths", "/pets", "get"), "#/paths/~1pets/get")
        self.assertEqual(merge_pointer("#"), "#")
        self.assertEqual(merge_pointer("#", "a/b"), "#/a~1b")


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "paths": {"/pets": {"get": {"responses": {"200": {"description": "ok"}}}}},
            "items": [{"id": 1}, {"id": 2}],
            "scalar": 5,
        }

    def test_dict_lookup(self):
        self.assertEqual(
            lookup(self.doc, ["paths", "/pets", "get"])["responses"]["200"]["description"], "ok"
        )

    def test_list_lookup(self):
        self.assertEqual(lookup(self.doc, ["items", "1", "id"]), 2)

    def test_missing_dict_key(self):
        with self.assertRaises(RefError) as caught:
            lookup(self.doc, ["paths", "/missing"])
        self.assertEqual(caught.exception.code, "ref-unresolved")

    def test_list_index_out_of_range(self):
        with self.assertRaises(RefError) as caught:
            lookup(self.doc, ["items", "9"])
        self.assertIn("out of range", str(caught.exception))
        self.assertEqual(caught.exception.code, "ref-unresolved")

    def test_list_index_leading_zero(self):
        with self.assertRaises(RefError):
            lookup(self.doc, ["items", "01"])

    def test_list_index_non_numeric(self):
        with self.assertRaises(RefError):
            lookup(self.doc, ["items", "first"])

    def test_negative_index_is_rejected(self):
        with self.assertRaises(RefError):
            lookup(self.doc, ["items", "-1"])

    def test_descend_into_scalar(self):
        with self.assertRaises(RefError) as caught:
            lookup(self.doc, ["scalar", "x"])
        self.assertEqual(caught.exception.code, "ref-unresolved")

    def test_empty_tokens_return_root(self):
        self.assertIs(lookup(self.doc, []), self.doc)


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "paths": {
                "/pets": {"get": {"responses": {"200": {"$ref": "#/components/responses/Ok"}}}}
            },
            "components": {
                "schemas": {
                    "Pet": {"type": "object"},
                    "Alias": {"$ref": "#/components/schemas/Pet"},
                    "Loop": {"$ref": "#/components/schemas/Loop"},
                    "A": {"$ref": "#/components/schemas/B"},
                    "B": {"$ref": "#/components/schemas/A"},
                },
                "responses": {"Ok": {"description": "ok"}},
                "parameters": {
                    "Limit": {"name": "limit", "in": "query", "schema": {"type": "integer"}}
                },
                "securitySchemes": {"Key": {"type": "apiKey", "name": "k", "in": "header"}},
            },
        }
        self.resolver = Resolver(self.doc)

    def test_resolve_returns_value_and_pointer(self):
        value, pointer = self.resolver.resolve("#/components/schemas/Pet")
        self.assertEqual(value, {"type": "object"})
        self.assertEqual(pointer, "/components/schemas/Pet")

    def test_resolve_decodes_percent_encoding(self):
        doc = {"paths": {"/pets/{id}": {"get": {}}}}
        resolver = Resolver(doc)
        value, pointer = resolver.resolve("#/paths/~1pets~1%7Bid%7D/get")
        self.assertEqual(value, {})
        self.assertEqual(pointer, "/paths/~1pets~1{id}/get")

    def test_resolve_root_reference(self):
        value, pointer = self.resolver.resolve("#")
        self.assertIs(value, self.doc)
        self.assertEqual(pointer, "")

    def test_resolve_marks_used_components(self):
        self.resolver.resolve("#/components/schemas/Pet")
        self.resolver.resolve("#/components/parameters/Limit")
        self.resolver.resolve("#/components/responses/Ok")
        self.assertEqual(
            self.resolver.describe_used(),
            [("parameters", "Limit"), ("responses", "Ok"), ("schemas", "Pet")],
        )

    def test_resolve_rejects_non_strings(self):
        with self.assertRaises(RefError) as caught:
            self.resolver.resolve(12)
        self.assertEqual(caught.exception.code, "ref-type")

    def test_resolve_rejects_empty_ref(self):
        with self.assertRaises(RefError) as caught:
            self.resolver.resolve("")
        self.assertEqual(caught.exception.code, "ref-invalid")

    def test_resolve_rejects_external_refs(self):
        for ref in ("other.json#/Pet", "https://example.test/schema.json", "./local.json"):
            with self.subTest(ref=ref):
                with self.assertRaises(RefError) as caught:
                    self.resolver.resolve(ref)
                self.assertEqual(caught.exception.code, "ref-external")

    def test_resolve_rejects_plain_name_fragments(self):
        with self.assertRaises(RefError) as caught:
            self.resolver.resolve("#Pet")
        self.assertEqual(caught.exception.code, "ref-invalid")

    def test_resolve_missing_target(self):
        with self.assertRaises(RefError) as caught:
            self.resolver.resolve("#/components/schemas/Nope")
        self.assertEqual(caught.exception.code, "ref-unresolved")

    def test_ref_chain_follows_indirection(self):
        value, pointer = self.resolver.ref_chain(
            self.doc["components"]["schemas"]["Alias"], "#/alias"
        )
        self.assertEqual(value, {"type": "object"})
        self.assertEqual(pointer, "/components/schemas/Pet")

    def test_ref_chain_on_plain_value(self):
        value, pointer = self.resolver.ref_chain({"type": "string"}, "#/x")
        self.assertEqual(value, {"type": "string"})
        self.assertEqual(pointer, "#/x")

    def test_ref_chain_detects_direct_self_loop(self):
        with self.assertRaises(RefError) as caught:
            self.resolver.ref_chain(self.doc["components"]["schemas"]["Loop"], "#/loop")
        self.assertEqual(caught.exception.code, "ref-cycle")

    def test_ref_chain_detects_mutual_loop(self):
        with self.assertRaises(RefError) as caught:
            self.resolver.ref_chain(self.doc["components"]["schemas"]["A"], "#/a")
        self.assertEqual(caught.exception.code, "ref-cycle")

    def test_component_name(self):
        self.assertEqual(
            self.resolver.component_name("/components/schemas/Pet"), ("schemas", "Pet")
        )
        self.assertEqual(
            self.resolver.component_name("/components/securitySchemes/Key"),
            ("securitySchemes", "Key"),
        )
        self.assertIsNone(self.resolver.component_name("/paths/~1pets/get"))
        self.assertIsNone(self.resolver.component_name("/components/schemas"))
        self.assertIsNone(self.resolver.component_name(""))


if __name__ == "__main__":
    unittest.main()
