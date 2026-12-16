"""Tests for the document, path, operation and response checks."""

from __future__ import annotations

import unittest
from typing import Any, Dict

from oaslint.model import LintResult
from tests.support import codes, findings, lint, minimal_document


def with_paths(paths: Any, version: str = "3.0.3", **extra: Any) -> LintResult:
    document = minimal_document(version, **extra)
    document["paths"] = paths
    return lint(document)


def ok_response(**fields: Any) -> Dict[str, Any]:
    response: Dict[str, Any] = {"description": "ok"}
    response.update(fields)
    return response


def op(**fields: Any) -> Dict[str, Any]:
    operation: Dict[str, Any] = {"operationId": "op", "responses": {"200": ok_response()}}
    operation.update(fields)
    return operation


class InfoTests(unittest.TestCase):
    def test_valid_minimal_document(self):
        result = lint(minimal_document())
        self.assertTrue(result.ok)
        self.assertEqual(result.title, "Sample")
        self.assertEqual(result.openapi_version, "3.0.3")

    def test_missing_or_invalid_info(self):
        document = minimal_document()
        del document["info"]
        self.assertIn("info-missing", codes(lint(document)))
        document["info"] = []
        self.assertIn("info-missing", codes(lint(document)))

    def test_info_requires_title_and_version(self):
        for info, expected in (
            ({"version": "1.0"}, "info-title-missing"),
            ({"title": "  ", "version": "1.0"}, "info-title-missing"),
            ({"title": 5, "version": "1.0"}, "info-title-missing"),
            ({"title": "T"}, "info-version-missing"),
            ({"title": "T", "version": 2}, "info-version-missing"),
        ):
            with self.subTest(info=info):
                document = minimal_document()
                document["info"] = info
                self.assertIn(expected, codes(lint(document)))

    def test_info_string_fields(self):
        for field in ("description", "termsOfService", "summary"):
            with self.subTest(field=field):
                document = minimal_document()
                document["info"][field] = 5
                self.assertIn("info-invalid", codes(lint(document)))

    def test_contact_validation(self):
        document = minimal_document()
        document["info"]["contact"] = "me"
        self.assertIn("info-invalid", codes(lint(document)))
        document["info"]["contact"] = {"name": "David", "url": 5, "email": "a@example.test"}
        result = lint(document)
        self.assertEqual(codes(result), ["info-invalid"])
        self.assertIn("contact/url", result.findings[0].pointer)

    def test_license_validation(self):
        document = minimal_document()
        document["info"]["license"] = {"name": "MIT"}
        self.assertEqual(lint(document).findings, [])
        document["info"]["license"] = "MIT"
        self.assertIn("info-invalid", codes(lint(document)))
        document["info"]["license"] = {"url": "https://example.test"}
        self.assertIn("info-license-invalid", codes(lint(document)))
        document["info"]["license"] = {"name": "MIT", "url": 5}
        self.assertIn("info-license-invalid", codes(lint(document)))

    def test_license_identifier_requires_31(self):
        document = minimal_document()
        document["info"]["license"] = {"name": "MIT", "identifier": "MIT"}
        self.assertEqual(codes(lint(document)), ["info-license-version"])
        document["openapi"] = "3.1.0"
        self.assertEqual(lint(document).findings, [])
        document["info"]["license"]["url"] = "https://example.test"
        self.assertIn("info-license-invalid", codes(lint(document)))


class ServerTests(unittest.TestCase):
    def test_valid_servers(self):
        document = minimal_document()
        document["servers"] = [
            {},
        ]
        document["servers"] = [
            {
                "url": "https://{host}/v1",
                "description": "Main",
                "variables": {
                    "host": {"default": "api.example.test", "enum": ["api.example.test"]}
                },
            }
        ]
        self.assertEqual(lint(document).findings, [])

    def test_invalid_servers_list(self):
        for value in ([], {}, "url"):
            with self.subTest(value=value):
                document = minimal_document(servers=value)
                self.assertIn("servers-invalid", codes(lint(document)))

    def test_server_object_validation(self):
        document = minimal_document(servers=["bad"])
        self.assertIn("server-invalid", codes(lint(document)))
        document = minimal_document(servers=[{"description": "no url"}])
        self.assertIn("server-url-missing", codes(lint(document)))
        document = minimal_document(servers=[{"url": 5}])
        self.assertIn("server-url-missing", codes(lint(document)))

    def test_server_variables(self):
        document = minimal_document(servers=[{"url": "https://{host}"}])
        self.assertIn("server-variable-missing", codes(lint(document)))
        document = minimal_document(servers=[{"url": "https://example.test", "variables": []}])
        self.assertIn("server-variable-invalid", codes(lint(document)))
        document = minimal_document(
            servers=[{"url": "https://{host}", "variables": {"host": "api.example.test"}}]
        )
        self.assertIn("server-variable-invalid", codes(lint(document)))
        document = minimal_document(
            servers=[{"url": "https://{host}", "variables": {"host": {"enum": ["a"]}}}]
        )
        self.assertIn("server-variable-invalid", codes(lint(document)))

    def test_server_variable_enum_and_default(self):
        document = minimal_document(
            servers=[
                {
                    "url": "https://{host}/{unused}/{host}",
                    "variables": {
                        "host": {"default": "api.example.test", "enum": ["other.test"]},
                        "unused": {"default": "x", "enum": ["x", "y"]},
                        "spare": {"default": "z"},
                    },
                }
            ]
        )
        result = lint(document)
        self.assertIn("server-variable-default-invalid", codes(result))
        self.assertIn("server-variable-unused", codes(result))
        self.assertIn("server-variable-duplicate", codes(result))
        document = minimal_document(
            servers=[
                {
                    "url": "https://{host}",
                    "variables": {"host": {"default": "a", "enum": []}},
                }
            ]
        )
        self.assertIn("server-variable-invalid", codes(lint(document)))

    def test_servers_on_path_item_and_operation(self):
        document = minimal_document()
        document["paths"]["/ping"]["get"]["servers"] = [{}]
        document["paths"]["/ping"]["servers"] = [{}]
        result = lint(document)
        self.assertEqual(codes(result).count("server-url-missing"), 2)


class TagTests(unittest.TestCase):
    def test_tag_validation(self):
        document = minimal_document(tags="pets")
        self.assertIn("tags-invalid", codes(lint(document)))
        document = minimal_document(tags=["pets"])
        self.assertIn("tag-invalid", codes(lint(document)))
        document = minimal_document(tags=[{"description": "no name"}])
        self.assertIn("tag-invalid", codes(lint(document)))
        document = minimal_document(tags=[{"name": 5}])
        self.assertIn("tag-invalid", codes(lint(document)))
        document = minimal_document(tags=[{"name": "pets", "description": 5}])
        self.assertIn("tag-invalid", codes(lint(document)))

    def test_duplicate_and_unused_and_undeclared_tags(self):
        document = minimal_document(tags=[{"name": "pets"}, {"name": "pets"}, {"name": "store"}])
        result = lint(document)
        self.assertEqual(codes(result).count("tag-duplicate"), 1)
        self.assertIn("tag-unused", codes(result))
        document["paths"]["/ping"]["get"]["tags"] = ["pets", "pets", "other"]
        result = lint(document)
        self.assertIn("tag-repeated", codes(result))
        self.assertIn("tag-undeclared", codes(result))
        self.assertEqual(findings(result, "tag-unused")[0].message.count("store"), 1)

    def test_operation_tags_without_root_tags(self):
        document = minimal_document()
        document["paths"]["/ping"]["get"]["tags"] = ["anything"]
        self.assertEqual(lint(document).findings, [])

    def test_operation_tags_must_be_strings(self):
        document = minimal_document()
        document["paths"]["/ping"]["get"]["tags"] = "pets"
        self.assertIn("operation-invalid", codes(lint(document)))
        document["paths"]["/ping"]["get"]["tags"] = [5]
        self.assertIn("operation-invalid", codes(lint(document)))


class SecurityTests(unittest.TestCase):
    def test_valid_security_requirement(self):
        document = minimal_document(
            components={
                "securitySchemes": {"key": {"type": "apiKey", "name": "X-Key", "in": "header"}}
            },
            security=[{"key": []}],
        )
        self.assertEqual(lint(document).findings, [])

    def test_unknown_scheme_and_shapes(self):
        self.assertIn("security-unknown", codes(lint(minimal_document(security=[{"nope": []}]))))
        self.assertIn("security-invalid", codes(lint(minimal_document(security={}))))
        self.assertIn("security-invalid", codes(lint(minimal_document(security=["nope"]))))
        self.assertIn("security-invalid", codes(lint(minimal_document(security=[{"key": "read"}]))))
        self.assertIn(
            "security-invalid",
            codes(lint(minimal_document(security=[{"key": [1]}]))),
        )

    def test_scopes_on_non_oauth2_scheme_warn(self):
        document = minimal_document(
            components={"securitySchemes": {"key": {"type": "apiKey", "name": "k", "in": "query"}}},
            security=[{"key": ["read"]}],
        )
        result = lint(document)
        self.assertEqual(codes(result), ["security-scopes-ignored"])
        self.assertEqual(result.warnings, 1)

    def test_operation_security_is_checked(self):
        document = minimal_document()
        document["paths"]["/ping"]["get"]["security"] = [{"missing": []}]
        self.assertIn("security-unknown", codes(lint(document)))
        document["paths"]["/ping"]["get"]["security"] = []
        self.assertEqual(lint(document).findings, [])


class ExternalDocsTests(unittest.TestCase):
    def test_external_docs_root_and_operation(self):
        document = minimal_document(externalDocs={"url": "https://example.test/docs"})
        document["paths"]["/ping"]["get"]["externalDocs"] = {
            "description": "More",
            "url": "https://example.test/more",
        }
        self.assertEqual(lint(document).findings, [])
        document["externalDocs"] = {"description": "missing url"}
        self.assertIn("external-docs-invalid", codes(lint(document)))
        document["externalDocs"] = "https://example.test"
        self.assertIn("external-docs-invalid", codes(lint(document)))
        document["paths"]["/ping"]["get"]["externalDocs"] = {"url": 5}
        self.assertIn("external-docs-invalid", codes(lint(document)))


class PathsTests(unittest.TestCase):
    def test_paths_validation(self):
        self.assertIn("paths-invalid", codes(with_paths([])))
        document = minimal_document()
        del document["paths"]
        self.assertIn("paths-missing", codes(lint(document)))
        document["openapi"] = "3.1.0"
        self.assertIn("paths-missing", codes(lint(document)))
        document["components"] = {"schemas": {"A": {"type": "string"}}}
        self.assertEqual(codes(lint(document)), ["component-unused"])

    def test_path_key_validation(self):
        self.assertIn("path-invalid", codes(with_paths({"pets": {"get": op()}})))
        self.assertIn("path-invalid", codes(with_paths({"/pets?limit=1": {"get": op()}})))

    def test_template_validation(self):
        self.assertIn("path-template-invalid", codes(with_paths({"/pets/{id": {"get": op()}})))
        self.assertIn("path-template-invalid", codes(with_paths({"/pets/id}": {"get": op()}})))
        self.assertIn(
            "path-template-invalid",
            codes(with_paths({"/pets/{}": {"get": op()}})),
        )
        self.assertIn(
            "path-template-invalid",
            codes(
                with_paths(
                    {
                        "/pets/{id}/{id}": {
                            "get": op(parameters=[{"name": "id", "in": "path", "required": True}])
                        }
                    }
                )
            ),
        )

    def test_equivalent_paths_warn(self):
        paths = {"/pets/{id}": {"get": op()}, "/pets/{petId}": {"get": op(operationId="op2")}}
        result = with_paths(paths)
        self.assertIn("path-duplicate", codes(result))
        self.assertEqual(codes(result).count("path-duplicate"), 1)

    def test_partial_segment_template_warns(self):
        result = with_paths({"/pets/{id}.json": {"get": op()}})
        self.assertIn("path-template-partial", codes(result))

    def test_extension_path_keys_are_skipped(self):
        result = with_paths({"x-note": {"anything": True}, "/ping": {"get": op()}})
        self.assertEqual(result.findings, [])
        self.assertEqual(result.stats.paths, 1)

    def test_path_item_shape(self):
        result = with_paths({"/pets": "not an item"})
        self.assertIn("path-item-invalid", codes(result))
        result = with_paths({"/pets": {"summary": 5, "description": 6, "get": op()}})
        self.assertEqual(codes(result).count("path-item-invalid"), 2)
        result = with_paths({"/pets": {"bogus": 1, "x-ok": 1, "get": op()}})
        self.assertEqual(codes(result), ["path-item-key-unknown"])

    def test_path_item_reference(self):
        document = minimal_document()
        document["components"] = {
            "pathItems": {
                "Ping": {
                    "get": {"operationId": "aliasPing", "responses": {"200": {"description": "ok"}}}
                }
            }
        }
        document["openapi"] = "3.1.0"
        document["paths"]["/alias"] = {"$ref": "#/components/pathItems/Ping"}
        result = lint(document)
        self.assertEqual(result.findings, [])
        document["paths"]["/alias"] = {"$ref": "#/components/pathItems/Missing"}
        self.assertIn("ref-unresolved", codes(lint(document)))


class OperationTests(unittest.TestCase):
    def test_operation_shape(self):
        result = with_paths({"/pets": {"get": "bad"}})
        self.assertIn("operation-invalid", codes(result))
        result = with_paths(
            {"/pets": {"get": op(summary=5, description=6, deprecated="yes", bogus=1)}}
        )
        self.assertEqual(codes(result).count("operation-invalid"), 3)
        self.assertIn("operation-key-unknown", codes(result))
        result = with_paths({"/pets": {"get": op(**{"x-ok": True})}})
        self.assertEqual(result.findings, [])

    def test_operation_ids(self):
        result = with_paths({"/pets": {"get": op(operationId="")}})
        self.assertIn("operation-id-invalid", codes(result))
        result = with_paths({"/pets": {"get": op(operationId=5)}})
        self.assertIn("operation-id-invalid", codes(result))
        result = with_paths({"/pets": {"get": {"responses": {"200": ok_response()}}}})
        self.assertEqual(codes(result), ["operation-id-missing"])
        for method in ("options", "head", "trace"):
            with self.subTest(method=method):
                result = with_paths({"/pets": {method: {"responses": {"200": ok_response()}}}})
                self.assertEqual(result.findings, [])

    def test_duplicate_operation_ids_across_paths_and_webhooks(self):
        document = minimal_document("3.1.0")
        document["paths"]["/other"] = {"post": op(operationId="ping")}
        self.assertIn("operation-id-duplicate", codes(lint(document)))
        document = minimal_document("3.1.0")
        document["webhooks"] = {"onPing": {"post": op(operationId="ping")}}
        result = lint(document)
        self.assertIn("operation-id-duplicate", codes(result))

    def test_responses_required(self):
        result = with_paths({"/pets": {"get": {"operationId": "a"}}})
        self.assertIn("responses-missing", codes(result))
        result = with_paths({"/pets": {"get": {"operationId": "a", "responses": []}}})
        self.assertIn("responses-invalid", codes(result))
        result = with_paths({"/pets": {"get": {"operationId": "a", "responses": {}}}})
        self.assertIn("responses-missing", codes(result))

    def test_empty_responses_object_is_error_in_31(self):
        result = with_paths(
            {"/pets": {"get": {"operationId": "a", "responses": {}}}}, version="3.1.0"
        )
        self.assertEqual(codes(result), ["responses-missing"])

    def test_response_status_keys(self):
        result = with_paths(
            {
                "/pets": {
                    "get": op(
                        responses={
                            "200": ok_response(),
                            "default": ok_response(),
                            "6xx": ok_response(),
                            "ok": ok_response(),
                            "20": ok_response(),
                        }
                    )
                }
            }
        )
        self.assertEqual(codes(result).count("response-status-invalid"), 3)
        invalid = findings(result, "response-status-invalid")
        self.assertEqual(len({finding.pointer for finding in invalid}), 3)

    def test_status_ranges_require_31(self):
        result = with_paths({"/pets": {"get": op(responses={"2XX": ok_response()})}})
        self.assertIn("response-status-version", codes(result))
        result = with_paths(
            {"/pets": {"get": op(responses={"2XX": ok_response()})}}, version="3.1.0"
        )
        self.assertEqual(result.findings, [])

    def test_no_success_response_warns(self):
        result = with_paths(
            {"/pets": {"get": op(responses={"404": ok_response(), "default": ok_response()})}}
        )
        self.assertEqual(codes(result), ["responses-no-success"])
        result = with_paths(
            {"/pets": {"get": op(responses={"x-note": ok_response(), "404": ok_response()})}}
        )
        self.assertEqual(codes(result), ["responses-no-success"])
        self.assertEqual(result.operations[0].responses, 1)

    def test_response_validation(self):
        result = with_paths({"/pets": {"get": op(responses={"200": {"content": {}}})}})
        self.assertIn("response-description-missing", codes(result))
        result = with_paths({"/pets": {"get": op(responses={"200": {"description": 5}})}})
        self.assertIn("response-invalid", codes(result))
        result = with_paths({"/pets": {"get": op(responses={"200": "ok"})}})
        self.assertIn("response-invalid", codes(result))
        result = with_paths(
            {
                "/pets": {
                    "get": op(responses={"200": ok_response(content={"application/json": "bad"})})
                }
            }
        )
        self.assertIn("content-invalid", codes(result))
        result = with_paths({"/pets": {"get": op(responses={"200": ok_response(content=[])})}})
        self.assertIn("content-invalid", codes(result))

    def test_response_reference(self):
        document = minimal_document()
        document["components"] = {
            "responses": {
                "Ok": {
                    "description": "ok",
                    "content": {"application/json": {"schema": {"type": "object"}}},
                }
            }
        }
        document["paths"]["/ping"]["get"]["responses"]["200"] = {
            "$ref": "#/components/responses/Ok"
        }
        self.assertEqual(lint(document).findings, [])


class ContentTests(unittest.TestCase):
    def test_media_type_checks(self):
        document = minimal_document()
        content = document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {
                "schema": {"type": "object"},
                "example": {"a": 1},
            },
            "text/plain; charset=utf-8": {"schema": {"type": "string"}},
            "default": {"schema": {"type": "string"}},
            "json": {"example": {"a": 1}, "examples": {"a": {"value": 1}}},
            "bad": "not an object",
        }
        result = lint(document)
        self.assertEqual(codes(result).count("content-media-type-invalid"), 2)
        self.assertEqual(codes(result).count("content-example-both"), 1)
        self.assertEqual(codes(result).count("content-invalid"), 1)
        self.assertIn("application/json", content)

    def test_encoding_must_be_object(self):
        document = minimal_document()
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {"schema": {"type": "object"}, "encoding": []}
        }
        self.assertIn("content-invalid", codes(lint(document)))

    def test_examples_shape_and_references(self):
        document = minimal_document()
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"] = {
            "application/json": {
                "schema": {"type": "string"},
                "examples": {"pong": {"$ref": "#/components/examples/Pong"}},
            }
        }
        document["components"] = {"examples": {"Pong": {"value": "pong"}}}
        self.assertEqual(lint(document).findings, [])
        document["paths"]["/ping"]["get"]["responses"]["200"]["content"]["application/json"][
            "examples"
        ] = []
        self.assertIn("examples-invalid", codes(lint(document)))


class ParameterTests(unittest.TestCase):
    def lint_params(self, parameters: Any, template_path: str = "/pets") -> LintResult:
        return with_paths({template_path: {"get": op(parameters=parameters)}})

    def test_valid_parameters(self):
        result = self.lint_params(
            [
                {"name": "limit", "in": "query", "schema": {"type": "integer"}, "required": False},
                {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}},
                {
                    "name": "session",
                    "in": "cookie",
                    "content": {"application/json": {"schema": {"type": "string"}}},
                    "deprecated": True,
                    "explode": False,
                    "style": "form",
                },
            ],
            "/pets/{id}",
        )
        self.assertEqual(result.findings, [])

    def test_path_parameter_required(self):
        result = self.lint_params(
            [{"name": "id", "in": "path", "schema": {"type": "string"}}], "/pets/{id}"
        )
        self.assertIn("path-parameter-required", codes(result))
        result = self.lint_params(
            [{"name": "id", "in": "path", "required": "yes", "schema": {"type": "string"}}],
            "/pets/{id}",
        )
        self.assertIn("path-parameter-required", codes(result))
        self.assertIn("parameter-invalid", codes(result))

    def test_parameter_shape_errors(self):
        cases = [
            ({"in": "query", "schema": {}}, "parameter-invalid"),
            ({"name": "a", "schema": {}}, "parameter-invalid"),
            ({"name": "a", "in": "body", "schema": {}}, "parameter-invalid"),
            ({"name": "a", "in": "query"}, "parameter-content-missing"),
            ({"name": "a", "in": "query", "schema": {}, "content": {}}, "parameter-content-both"),
            ({"name": "a", "in": "query", "schema": {}, "required": "yes"}, "parameter-invalid"),
            ({"name": "a", "in": "query", "schema": {}, "deprecated": 1}, "parameter-invalid"),
            ({"name": "a", "in": "query", "schema": {}, "style": 1}, "parameter-invalid"),
            ("not-object", "parameter-invalid"),
        ]
        for parameter, expected in cases:
            with self.subTest(parameter=parameter):
                result = self.lint_params([parameter])
                self.assertIn(expected, codes(result))

    def test_content_in_parameter_is_checked(self):
        result = self.lint_params(
            [{"name": "a", "in": "query", "content": {"json": {"schema": {"type": "bad"}}}}]
        )
        self.assertIn("content-media-type-invalid", codes(result))
        self.assertIn("schema-type-invalid", codes(result))

    def test_reserved_header_warning(self):
        result = self.lint_params(
            [{"name": "Authorization", "in": "header", "schema": {"type": "string"}}]
        )
        self.assertEqual(codes(result), ["parameter-header-reserved"])
        self.assertEqual(result.warnings, 1)

    def test_duplicate_parameters(self):
        param = {"name": "limit", "in": "query", "schema": {"type": "integer"}}
        result = self.lint_params([param, dict(param)])
        self.assertEqual(codes(result), ["parameter-duplicate"])

    def test_operation_overrides_path_level_parameter(self):
        document = minimal_document()
        document["paths"]["/ping"]["parameters"] = [{"$ref": "#/components/parameters/Limit"}]
        document["paths"]["/ping"]["get"]["parameters"] = [
            {"name": "limit", "in": "query", "schema": {"type": "string"}}
        ]
        document["components"] = {
            "parameters": {"Limit": {"name": "limit", "in": "query", "schema": {"type": "integer"}}}
        }
        self.assertEqual(lint(document).findings, [])

    def test_path_parameters_must_match_template(self):
        result = self.lint_params(
            [{"name": "other", "in": "path", "required": True, "schema": {"type": "string"}}],
            "/pets/{id}",
        )
        self.assertIn("path-parameter-undeclared", codes(result))
        self.assertIn("path-parameter-missing", codes(result))
        result = self.lint_params([], "/pets/{id}")
        self.assertEqual(codes(result), ["path-parameter-missing"])

    def test_path_level_parameters_count_for_template(self):
        document = minimal_document()
        document["paths"]["/pets/{id}"] = {
            "parameters": [
                {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}
            ],
            "get": op(),
            "delete": op(operationId="deletePet"),
        }
        result = lint(document)
        self.assertEqual(result.findings, [])
        self.assertEqual(
            [
                (entry.method, entry.parameters)
                for entry in result.operations
                if entry.path == "/pets/{id}"
            ],
            [("get", 1), ("delete", 1)],
        )

    def test_parameters_must_be_array(self):
        document = minimal_document()
        document["paths"]["/ping"]["parameters"] = {}
        self.assertIn("parameters-invalid", codes(lint(document)))
        document["paths"]["/ping"]["get"]["parameters"] = {}
        result = lint(document)
        self.assertEqual(codes(result).count("parameters-invalid"), 2)

    def test_parameter_example_both_warns(self):
        result = self.lint_params(
            [
                {
                    "name": "limit",
                    "in": "query",
                    "schema": {"type": "integer"},
                    "example": 5,
                    "examples": {"five": {"value": 5}},
                }
            ]
        )
        self.assertEqual(codes(result), ["parameter-example-both"])

    def test_parameter_reference(self):
        document = minimal_document()
        document["components"] = {
            "parameters": {"Limit": {"name": "limit", "in": "query", "schema": {"type": "integer"}}}
        }
        document["paths"]["/ping"]["get"]["parameters"] = [
            {"$ref": "#/components/parameters/Limit"}
        ]
        self.assertEqual(lint(document).findings, [])
        document["paths"]["/ping"]["get"]["parameters"] = [
            {"$ref": "#/components/parameters/Missing"}
        ]
        self.assertIn("ref-unresolved", codes(lint(document)))


class RequestBodyTests(unittest.TestCase):
    def lint_body(self, body: Any) -> LintResult:
        document = minimal_document()
        document["paths"]["/ping"]["get"]["requestBody"] = body
        return lint(document)

    def test_valid_body(self):
        result = self.lint_body(
            {
                "description": "Payload",
                "required": True,
                "content": {"application/json": {"schema": {"type": "object"}}},
            }
        )
        self.assertEqual(result.findings, [])

    def test_body_validation(self):
        self.assertIn("request-body-invalid", codes(self.lint_body("body")))
        self.assertIn("request-body-invalid", codes(self.lint_body({})))
        self.assertIn(
            "request-body-invalid", codes(self.lint_body({"content": {}, "required": "yes"}))
        )
        self.assertIn(
            "request-body-invalid",
            codes(self.lint_body({"content": {"application/json": {}}, "description": 5})),
        )

    def test_body_reference(self):
        document = minimal_document()
        document["components"] = {
            "requestBodies": {
                "Payload": {"content": {"application/json": {"schema": {"type": "object"}}}}
            }
        }
        document["paths"]["/ping"]["get"]["requestBody"] = {
            "$ref": "#/components/requestBodies/Payload"
        }
        self.assertEqual(lint(document).findings, [])


class WebhookTests(unittest.TestCase):
    def test_webhooks_in_31(self):
        document = minimal_document("3.1.0")
        document["webhooks"] = {
            "newPet": {
                "post": {
                    "operationId": "onNewPet",
                    "requestBody": {
                        "content": {"application/json": {"schema": {"type": "object"}}}
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            }
        }
        result = lint(document)
        self.assertEqual(result.findings, [])
        self.assertEqual([entry.path for entry in result.operations], ["/ping", "newPet"])

    def test_webhooks_validation(self):
        result = with_paths({"/ping": {"get": op()}}, version="3.1.0", webhooks=[])
        self.assertIn("webhooks-invalid", codes(result))
        result = with_paths(
            {"/ping": {"get": op()}},
            version="3.1.0",
            webhooks={"newPet": {"post": {"responses": {}}}},
        )
        self.assertIn("responses-missing", codes(result))
        self.assertIn("operation-id-missing", codes(result))

    def test_webhooks_ignored_in_30(self):
        result = with_paths({"/ping": {"get": op()}}, webhooks="anything")
        self.assertEqual(result.findings, [])


class StatsAndModelTests(unittest.TestCase):
    def test_stats_and_operations(self):
        document = minimal_document()
        document["paths"]["/items/{id}"] = {
            "parameters": [
                {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}
            ],
            "get": op(
                operationId="getItem",
                tags=["items"],
                responses={
                    "200": ok_response(
                        content={
                            "application/json": {"schema": {"$ref": "#/components/schemas/Item"}}
                        }
                    ),
                    "404": {"$ref": "#/components/responses/Problem"},
                },
            ),
        }
        document["components"] = {
            "schemas": {
                "Item": {
                    "type": "object",
                    "properties": {"error": {"$ref": "#/components/schemas/Error"}},
                },
                "Error": {"type": "object"},
            },
            "responses": {
                "Problem": {
                    "description": "problem",
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/Error"}}
                    },
                }
            },
        }
        document["tags"] = [{"name": "items"}]
        result = lint(document)
        self.assertEqual(
            result.findings,
            [],
        )
        self.assertEqual(
            result.stats.to_dict(), {"paths": 2, "operations": 2, "components": 3, "schemas": 2}
        )
        summary = [
            entry.to_dict() for entry in result.operations if entry.operation_id == "getItem"
        ][0]
        self.assertEqual(
            summary,
            {
                "method": "get",
                "path": "/items/{id}",
                "operation_id": "getItem",
                "parameters": 1,
                "responses": 2,
                "tags": ["items"],
            },
        )

    def test_result_serialization(self):
        result = lint(minimal_document())
        data = result.to_dict()
        self.assertEqual(
            set(data),
            {"ok", "openapi", "title", "errors", "warnings", "stats", "operations", "findings"},
        )
        self.assertTrue(data["ok"])
        self.assertEqual(data["errors"], 0)
        self.assertEqual(data["warnings"], 0)
        self.assertEqual(data["findings"], [])

    def test_findings_are_deduplicated(self):
        document = minimal_document("3.0.3")
        document["components"] = {
            "parameters": {"Bad": {"name": "a", "in": "query"}},
        }
        document["paths"]["/a"] = {
            "get": op(operationId="a", parameters=[{"$ref": "#/components/parameters/Bad"}])
        }
        document["paths"]["/b"] = {
            "get": op(operationId="b", parameters=[{"$ref": "#/components/parameters/Bad"}])
        }
        result = lint(document)
        self.assertEqual(codes(result).count("parameter-content-missing"), 1)


if __name__ == "__main__":
    unittest.main()
