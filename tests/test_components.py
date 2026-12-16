"""Tests for components, security schemes, examples, links, callbacks and headers."""

from __future__ import annotations

import unittest
from typing import Any

from oaslint.model import LintResult
from tests.support import codes, lint, minimal_document


def lint_components(components: Any, version: str = "3.0.3", **extra: Any) -> LintResult:
    document = minimal_document(version, **extra)
    document["components"] = components
    return lint(document)


def lint_scheme(scheme: Any, version: str = "3.1.0") -> LintResult:
    return lint_components({"securitySchemes": {"sc": scheme}}, version, security=[{"sc": []}])


class ComponentsShapesTests(unittest.TestCase):
    def test_non_object_components(self):
        self.assertIn("components-invalid", codes(lint_components([])))

    def test_non_object_section(self):
        self.assertIn("component-section-invalid", codes(lint_components({"schemas": []})))

    def test_unknown_section_is_warning(self):
        result = lint_components({"mystery": {"A": {}}})
        self.assertEqual(codes(result), ["component-section-unknown"])
        self.assertEqual(result.warnings, 1)

    def test_extension_sections_are_ignored(self):
        self.assertEqual(codes(lint_components({"x-internal": {"anything": True}})), [])

    def test_path_items_section_requires_31(self):
        item = {
            "/ping": {"get": {"operationId": "p2", "responses": {"200": {"description": "ok"}}}}
        }
        result = lint_components({"pathItems": {"Item": item}}, "3.0.3")
        self.assertIn("component-section-version", codes(result))
        self.assertNotIn("component-unused", codes(result))

    def test_path_items_component_in_31_can_be_referenced(self):
        document = minimal_document("3.1.0")
        document["components"] = {
            "pathItems": {
                "Health": {
                    "get": {"operationId": "health", "responses": {"200": {"description": "ok"}}}
                }
            }
        }
        document["paths"]["/health"] = {"$ref": "#/components/pathItems/Health"}
        result = lint(document)
        self.assertEqual(result.findings, [])
        self.assertEqual([op.operation_id for op in result.operations], ["health", "ping"])

    def test_component_names(self):
        result = lint_components(
            {
                "schemas": {
                    "Bad Name": {"type": "string"},
                    "bad/name": {"type": "string"},
                    "": {"type": "string"},
                    "Good.name_1-2": {"type": "string"},
                }
            }
        )
        self.assertEqual(codes(result).count("component-key-invalid"), 3)
        bad_pointers = [
            finding.pointer
            for finding in result.findings
            if finding.code == "component-key-invalid"
        ]
        self.assertIn("#/components/schemas/bad~1name", bad_pointers)
        self.assertNotIn("#/components/schemas/Good.name_1-2", bad_pointers)

    def test_duplicate_component_across_sections_is_allowed(self):
        document = minimal_document("3.0.3")
        document["components"] = {
            "schemas": {"Thing": {"type": "string"}},
            "parameters": {"Thing": {"name": "thing", "in": "query", "schema": {"type": "string"}}},
        }
        result = lint(document)
        self.assertNotIn("component-key-invalid", codes(result))


class UnusedComponentTests(unittest.TestCase):
    def test_unused_schema(self):
        result = lint_components({"schemas": {"Orphan": {"type": "string"}}})
        self.assertEqual(codes(result), ["component-unused"])
        self.assertIn("'Orphan'", result.findings[0].message)

    def test_used_schema_via_response(self):
        document = minimal_document("3.0.3")
        document["components"] = {"schemas": {"Used": {"type": "string"}}}
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {"schema": {"$ref": "#/components/schemas/Used"}}
        }
        self.assertEqual(lint(document).findings, [])

    def test_transitive_usage(self):
        document = minimal_document("3.0.3")
        document["components"] = {
            "schemas": {
                "Outer": {
                    "type": "object",
                    "properties": {"inner": {"$ref": "#/components/schemas/Inner"}},
                },
                "Inner": {"type": "string"},
            }
        }
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {"schema": {"$ref": "#/components/schemas/Outer"}}
        }
        self.assertEqual(lint(document).findings, [])

    def test_cycle_of_unused_components_still_warns(self):
        result = lint_components(
            {
                "schemas": {
                    "A": {"$ref": "#/components/schemas/B"},
                    "B": {"$ref": "#/components/schemas/A"},
                }
            }
        )
        self.assertEqual(codes(result).count("component-unused"), 2)

    def test_security_scheme_used_by_name(self):
        result = lint_scheme({"type": "apiKey", "name": "X-Key", "in": "header"})
        self.assertEqual(result.findings, [])

    def test_unused_security_scheme(self):
        result = lint_components({"securitySchemes": {"Idle": {"type": "http", "scheme": "basic"}}})
        self.assertEqual(codes(result), ["component-unused"])

    def test_parameter_component_usage(self):
        document = minimal_document("3.0.3")
        document["components"] = {
            "parameters": {"Limit": {"name": "limit", "in": "query", "schema": {"type": "integer"}}}
        }
        document["paths"]["/ping"]["get"]["parameters"] = [
            {"$ref": "#/components/parameters/Limit"}
        ]
        self.assertEqual(lint(document).findings, [])


class SecuritySchemeTests(unittest.TestCase):
    def test_missing_type(self):
        self.assertIn("security-scheme-type", codes(lint_scheme({"name": "k"})))

    def test_unknown_type(self):
        self.assertIn("security-scheme-type", codes(lint_scheme({"type": "magic"})))

    def test_api_key(self):
        self.assertEqual(
            lint_scheme({"type": "apiKey", "name": "X-Key", "in": "query"}).findings, []
        )
        self.assertIn(
            "security-scheme-invalid", codes(lint_scheme({"type": "apiKey", "in": "header"}))
        )
        self.assertIn(
            "security-scheme-invalid",
            codes(lint_scheme({"type": "apiKey", "name": "k", "in": "body"})),
        )

    def test_http(self):
        self.assertEqual(lint_scheme({"type": "http", "scheme": "bearer"}).findings, [])
        self.assertEqual(
            lint_scheme({"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}).findings,
            [],
        )
        self.assertIn("security-scheme-invalid", codes(lint_scheme({"type": "http"})))
        self.assertIn(
            "security-scheme-invalid",
            codes(lint_scheme({"type": "http", "scheme": "bearer", "bearerFormat": 5})),
        )

    def test_open_id_connect(self):
        self.assertEqual(
            lint_scheme(
                {"type": "openIdConnect", "openIdConnectUrl": "https://example.test/.well-known"}
            ).findings,
            [],
        )
        self.assertIn("security-scheme-invalid", codes(lint_scheme({"type": "openIdConnect"})))

    def test_mutual_tls(self):
        self.assertEqual(lint_scheme({"type": "mutualTLS"}).findings, [])
        self.assertIn("security-scheme-version", codes(lint_scheme({"type": "mutualTLS"}, "3.0.3")))


class OAuth2FlowTests(unittest.TestCase):
    def oauth2(self, flows: Any) -> LintResult:
        return lint_scheme({"type": "oauth2", "flows": flows})

    def test_valid_flows(self):
        flows = {
            "implicit": {
                "authorizationUrl": "https://example.test/auth",
                "scopes": {"read": "Read"},
            },
            "password": {"tokenUrl": "https://example.test/token", "scopes": {}},
            "clientCredentials": {"tokenUrl": "https://example.test/token", "scopes": {}},
            "authorizationCode": {
                "authorizationUrl": "https://example.test/auth",
                "tokenUrl": "https://example.test/token",
                "refreshUrl": "https://example.test/refresh",
                "scopes": {"read": "Read"},
            },
        }
        self.assertEqual(self.oauth2(flows).findings, [])

    def test_missing_flows(self):
        self.assertIn("security-flows-invalid", codes(lint_scheme({"type": "oauth2", "flows": {}})))
        self.assertIn("security-flows-invalid", codes(lint_scheme({"type": "oauth2"})))

    def test_unknown_flow_name(self):
        result = self.oauth2({"implicit2": {}})
        self.assertIn("security-flow-invalid", codes(result))

    def test_flow_must_be_object(self):
        self.assertIn("security-flow-invalid", codes(self.oauth2({"implicit": []})))

    def test_required_urls(self):
        result = self.oauth2({"implicit": {"scopes": {}}})
        self.assertIn("security-flow-invalid", codes(result))
        result = self.oauth2({"password": {"scopes": {}}})
        self.assertIn("security-flow-invalid", codes(result))
        result = self.oauth2({"clientCredentials": {"tokenUrl": 5, "scopes": {}}})
        self.assertIn("security-flow-invalid", codes(result))
        result = self.oauth2(
            {"password": {"tokenUrl": "https://example.test/t", "scopes": {}, "refreshUrl": 5}}
        )
        self.assertIn("security-flow-invalid", codes(result))

    def test_scopes_validation(self):
        base = {"authorizationUrl": "https://example.test/auth"}
        self.assertIn("security-flow-invalid", codes(self.oauth2({"implicit": base})))
        result = self.oauth2({"implicit": dict(base, scopes={"read": 5})})
        self.assertEqual(codes(result), ["security-flow-invalid"])
        self.assertIn("scopes/read", result.findings[0].pointer)


class ExampleLinkCallbackTests(unittest.TestCase):
    def test_example_checks(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {
                "schema": {"type": "string"},
                "examples": {
                    "ok": {"value": "pong"},
                    "external": {"externalValue": "https://example.test/pong"},
                    "remote": {"summary": "Remote", "externalValue": "https://example.test/x"},
                    "both": {"value": 1, "externalValue": "https://example.test/both"},
                    "empty": {"summary": "nothing"},
                    "badSummary": {"summary": 5, "value": 1},
                    "badExternal": {"externalValue": 5},
                    "notObject": "pong",
                },
            }
        }
        result = lint(document)
        self.assertEqual(codes(result).count("example-both"), 1)
        self.assertEqual(codes(result).count("example-empty"), 1)
        self.assertEqual(codes(result).count("example-invalid"), 3)

    def test_example_reference_to_component(self):
        document = minimal_document("3.0.3")
        document["components"] = {"examples": {"Pong": {"value": "pong"}}}
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {
                "schema": {"type": "string"},
                "examples": {"pong": {"$ref": "#/components/examples/Pong"}},
            }
        }
        self.assertEqual(lint(document).findings, [])

    def test_link_checks(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["responses"]["200"]["links"] = {
            "good": {"operationId": "ping"},
            "both": {"operationId": "ping", "operationRef": "#/x"},
            "neither": {"description": "no target"},
            "badId": {"operationId": 5},
            "notObject": "ping",
        }
        result = lint(document)
        self.assertEqual(codes(result).count("link-both"), 1)
        self.assertEqual(codes(result).count("link-empty"), 1)
        self.assertEqual(codes(result).count("link-invalid"), 2)

    def test_callback_checks(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["callbacks"] = {
            "onEvent": {
                "{$request.body#/url}": {"post": {"responses": {"200": {"description": "ok"}}}}
            },
            "broken": {"{$request.body#/url}": "not a path item"},
            "bad": [],
        }
        result = lint(document)
        self.assertEqual(codes(result).count("callback-invalid"), 1)
        self.assertIn("path-item-invalid", codes(result))
        self.assertIn("operation-id-missing", codes(result))


class HeaderTests(unittest.TestCase):
    def test_headers_in_responses(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["responses"]["200"]["headers"] = {
            "X-Rate-Limit": {
                "description": "Calls left",
                "schema": {"type": "integer"},
            },
            "X-Trace": {"content": {"text/plain": {"schema": {"type": "string"}}}},
            "NoSchema": {"description": "missing"},
            "Both": {"schema": {"type": "string"}, "content": {"text/plain": {}}},
            "Bad": {"schema": {"type": "string"}, "required": "yes"},
            "NotObject": "header",
        }
        result = lint(document)
        self.assertEqual(codes(result).count("header-content-missing"), 1)
        self.assertEqual(codes(result).count("header-content-both"), 1)
        self.assertEqual(codes(result).count("header-invalid"), 2)

    def test_headers_in_components(self):
        document = minimal_document("3.0.3")
        document["components"] = {"headers": {"RateLimit": {"schema": {"type": "integer"}}}}
        document["paths"]["/ping"]["get"]["responses"]["200"]["headers"] = {
            "X-Rate-Limit": {"$ref": "#/components/headers/RateLimit"}
        }
        self.assertEqual(lint(document).findings, [])

    def test_response_headers_must_be_object(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["responses"]["200"]["headers"] = []
        self.assertIn("headers-invalid", codes(lint(document)))

    def test_response_links_must_be_object(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["responses"]["200"]["links"] = []
        self.assertIn("links-invalid", codes(lint(document)))

    def test_callbacks_must_be_object(self):
        document = minimal_document("3.0.3")
        document["paths"]["/ping"]["get"]["callbacks"] = []
        self.assertIn("callbacks-invalid", codes(lint(document)))


if __name__ == "__main__":
    unittest.main()
