"""Core OpenAPI 3.x document linter."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from oaslint.components import (
    check_callback,
    check_components,
    check_example,
    check_header_object,
    check_link,
    register_security_schemes,
)
from oaslint.errors import RefError
from oaslint.loader import detect_family, load_json_file
from oaslint.model import Finding, LintResult, OperationSummary, Stats
from oaslint.pointer import Resolver, merge_pointer
from oaslint.schema import SchemaChecker

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
PATH_ITEM_KEYS = HTTP_METHODS + (
    "$ref",
    "summary",
    "description",
    "servers",
    "parameters",
)
OPERATION_KEYS = (
    "tags",
    "summary",
    "description",
    "externalDocs",
    "operationId",
    "parameters",
    "requestBody",
    "responses",
    "callbacks",
    "deprecated",
    "security",
    "servers",
)
PARAMETER_LOCATIONS = ("query", "header", "path", "cookie")
RESERVED_HEADERS = ("accept", "content-type", "authorization")
TAG_RE = re.compile(r"\{([^{}]*)\}")
STATUS_RE = re.compile(r"^[1-5][0-9][0-9]$")
RANGE_RE = re.compile(r"^[1-5]XX$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
MEDIA_TYPE_RE = re.compile(r"^[^\s/]+/[^\s/]+(\s*;.*)?$")


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


class Linter:
    """Runs all checks against one parsed OpenAPI document."""

    def __init__(self, document: Any, family: str, version: str) -> None:
        self.document = document
        self.family = family
        self.version = version
        self.resolver = Resolver(document)
        self.findings: list[Finding] = []
        self.checked_schemas: set[str] = set()
        self.security_schemes: dict[str, Any] = {}
        self.schema_checker = SchemaChecker(self)
        self.operations: list[OperationSummary] = []
        self.operation_ids: dict[str, str] = {}
        self.tag_usage: set[str] = set()
        self.declared_tags: set[str] = set()

    # -- finding helpers -------------------------------------------------

    def add(self, code: str, severity: str, pointer: str, message: str) -> None:
        finding = Finding(code=code, severity=severity, pointer=pointer, message=message)
        if finding not in self.findings:
            self.findings.append(finding)

    def error(self, code: str, pointer: str, message: str) -> None:
        self.add(code, "error", pointer, message)

    def warning(self, code: str, pointer: str, message: str) -> None:
        self.add(code, "warning", pointer, message)

    # -- reference helpers ----------------------------------------------

    def resolve_node(self, value: Any, pointer: str) -> tuple[Any, str] | None:
        """Follow ``$ref`` chains; report a finding and return None on failure."""

        try:
            node, node_pointer = self.resolver.ref_chain(value, pointer)
        except RefError as exc:
            ref_pointer = merge_pointer(pointer, "$ref")
            self.error(exc.code, ref_pointer, str(exc))
            return None
        if not node_pointer.startswith("#"):
            node_pointer = "#" + node_pointer
        return node, node_pointer

    # -- entry point -----------------------------------------------------

    def run(self) -> LintResult:
        info = self.document.get("info")
        title = ""
        if not isinstance(info, dict):
            self.error("info-missing", "#", "document requires an 'info' object")
        else:
            title = self._check_info(info)
        self._check_servers(self.document.get("servers"), "#/servers")
        register_security_schemes(self)
        self._check_root_security()

        paths = self.document.get("paths")
        path_count = 0
        if paths is None:
            if self.family == "3.1":
                if not any(key in self.document for key in ("webhooks", "components")):
                    self.error(
                        "paths-missing",
                        "#",
                        "OpenAPI 3.1 documents require paths, webhooks or components",
                    )
            else:
                self.error(
                    "paths-missing",
                    "#",
                    "OpenAPI 3.0 documents require a 'paths' object",
                )
        elif not isinstance(paths, dict):
            self.error("paths-invalid", "#/paths", "'paths' must be an object")
        else:
            path_count = self._check_paths(paths)

        if self.family == "3.1" and "webhooks" in self.document:
            self._check_webhooks(self.document["webhooks"])

        check_components(self)
        self._check_unused_tags()
        stats = self._stats(path_count)
        return LintResult(
            openapi_version=self.version,
            title=title,
            stats=stats,
            operations=list(self.operations),
            findings=list(self.findings),
        )

    # -- info, servers, tags, security ----------------------------------

    def _check_info(self, info: dict[str, Any]) -> str:
        title = info.get("title")
        if not isinstance(title, str) or not title.strip():
            self.error("info-title-missing", "#/info/title", "info requires a non-empty title")
            title = ""
        version = info.get("version")
        if not isinstance(version, str) or not version.strip():
            self.error(
                "info-version-missing",
                "#/info/version",
                "info requires a version string",
            )
        for field in ("description", "termsOfService", "summary"):
            if field in info and not isinstance(info[field], str):
                self.error(
                    "info-invalid",
                    merge_pointer("#/info", field),
                    f"{field} must be a string",
                )
        contact = info.get("contact")
        if contact is not None:
            if not isinstance(contact, dict):
                self.error("info-invalid", "#/info/contact", "contact must be an object")
            else:
                for field in ("name", "url", "email"):
                    if field in contact and not isinstance(contact[field], str):
                        self.error(
                            "info-invalid",
                            merge_pointer("#/info/contact", field),
                            f"contact {field} must be a string",
                        )
        license_value = info.get("license")
        if license_value is not None:
            if not isinstance(license_value, dict):
                self.error("info-invalid", "#/info/license", "license must be an object")
            else:
                name = license_value.get("name")
                if not isinstance(name, str) or not name.strip():
                    self.error(
                        "info-license-invalid",
                        "#/info/license/name",
                        "license requires a non-empty name",
                    )
                if "url" in license_value and not isinstance(license_value["url"], str):
                    self.error(
                        "info-license-invalid",
                        "#/info/license/url",
                        "license url must be a string",
                    )
                if "identifier" in license_value:
                    if self.family == "3.0":
                        self.warning(
                            "info-license-version",
                            "#/info/license/identifier",
                            "license identifier requires OpenAPI 3.1",
                        )
                    elif "url" in license_value:
                        self.error(
                            "info-license-invalid",
                            "#/info/license",
                            "license must not set both url and identifier",
                        )
        return title

    def _check_servers(self, servers: Any, pointer: str) -> None:
        if servers is None:
            return
        if not isinstance(servers, list) or not servers:
            self.error("servers-invalid", pointer, "servers must be a non-empty array")
            return
        for index, server in enumerate(servers):
            child = merge_pointer(pointer, str(index))
            if not isinstance(server, dict):
                self.error("server-invalid", child, "server must be an object")
                continue
            url = server.get("url")
            if not isinstance(url, str) or not url:
                self.error("server-url-missing", child, "server requires a non-empty url")
                continue
            variables = server.get("variables")
            names = TAG_RE.findall(url)
            if len(names) != len(set(names)):
                self.warning("server-variable-duplicate", child, "server url repeats a variable")
            if variables is None:
                if names:
                    self.error(
                        "server-variable-missing",
                        child,
                        f"server url uses {{{names[0]}}} but has no variables object",
                    )
                continue
            if not isinstance(variables, dict):
                self.error(
                    "server-variable-invalid",
                    merge_pointer(child, "variables"),
                    "server variables must be an object",
                )
                continue
            for name in sorted(variables):
                var_pointer = merge_pointer(child, "variables", name)
                var = variables[name]
                if name not in names:
                    self.warning(
                        "server-variable-unused",
                        var_pointer,
                        f"variable {name!r} is not used in the url",
                    )
                if not isinstance(var, dict):
                    self.error(
                        "server-variable-invalid",
                        var_pointer,
                        "variable must be an object",
                    )
                    continue
                default = var.get("default")
                if not isinstance(default, str):
                    self.error(
                        "server-variable-invalid",
                        var_pointer,
                        f"variable {name!r} requires a string default",
                    )
                elif "enum" in var:
                    enum = var["enum"]
                    if not isinstance(enum, list) or not enum or not _is_str_list(enum):
                        self.error(
                            "server-variable-invalid",
                            merge_pointer(var_pointer, "enum"),
                            "enum must be a non-empty array of strings",
                        )
                    elif default not in enum:
                        self.error(
                            "server-variable-default-invalid",
                            merge_pointer(var_pointer, "default"),
                            f"default {default!r} is not one of the enum values",
                        )
            for name in sorted(set(names) - set(variables)):
                self.error(
                    "server-variable-missing",
                    child,
                    f"server url uses {{{name}}} but variables has no such entry",
                )

    def _check_tags_root(self) -> None:
        tags = self.document.get("tags")
        if tags is None:
            return
        if not isinstance(tags, list):
            self.error("tags-invalid", "#/tags", "tags must be an array")
            return
        for index, tag in enumerate(tags):
            child = merge_pointer("#/tags", str(index))
            if not isinstance(tag, dict):
                self.error("tag-invalid", child, "tag must be an object")
                continue
            name = tag.get("name")
            if not isinstance(name, str) or not name:
                self.error("tag-invalid", child, "tag requires a non-empty name")
                continue
            if name in self.declared_tags:
                self.error(
                    "tag-duplicate",
                    child,
                    f"tag {name!r} is declared more than once",
                )
                continue
            self.declared_tags.add(name)
            for field in ("description",):
                if field in tag and not isinstance(tag[field], str):
                    self.error("tag-invalid", child, f"tag {field} must be a string")

    def _check_unused_tags(self) -> None:
        for name in sorted(self.declared_tags - self.tag_usage):
            self.warning(
                "tag-unused",
                "#/tags",
                f"tag {name!r} is declared but not used by any operation",
            )

    def _check_external_docs(self, value: Any, pointer: str) -> None:
        if value is None:
            return
        if not isinstance(value, dict):
            self.error("external-docs-invalid", pointer, "externalDocs must be an object")
            return
        url = value.get("url")
        if not isinstance(url, str) or not url:
            self.error("external-docs-invalid", pointer, "externalDocs requires a url")
        if "description" in value and not isinstance(value["description"], str):
            self.error(
                "external-docs-invalid",
                pointer,
                "externalDocs description must be a string",
            )

    def _check_security_list(self, security: Any, pointer: str) -> None:
        if security is None:
            return
        if not isinstance(security, list):
            self.error("security-invalid", pointer, "security must be an array")
            return
        for index, requirement in enumerate(security):
            child = merge_pointer(pointer, str(index))
            if not isinstance(requirement, dict):
                self.error("security-invalid", child, "security requirement must be an object")
                continue
            for name, scopes in requirement.items():
                scheme_pointer = merge_pointer(child, name)
                if name not in self.security_schemes:
                    self.error(
                        "security-unknown",
                        scheme_pointer,
                        f"security scheme {name!r} is not defined in components/securitySchemes",
                    )
                if not isinstance(scopes, list) or not _is_str_list(scopes):
                    self.error(
                        "security-invalid",
                        scheme_pointer,
                        "scopes must be an array of strings",
                    )
                    continue
                scheme = self.security_schemes.get(name)
                if isinstance(scheme, dict):
                    kind = scheme.get("type")
                    if kind != "oauth2" and kind != "openIdConnect" and scopes:
                        self.warning(
                            "security-scopes-ignored",
                            scheme_pointer,
                            f"{kind} security scheme {name!r} must use an empty scope array",
                        )

    def _check_root_security(self) -> None:
        self._check_tags_root()
        self._check_security_list(self.document.get("security"), "#/security")
        self._check_external_docs(self.document.get("externalDocs"), "#/externalDocs")

    # -- paths and webhooks ---------------------------------------------

    def _check_paths(self, paths: dict[str, Any]) -> int:
        count = 0
        templates: dict[str, str] = {}
        for path in sorted(paths):
            if path.startswith("x-"):
                continue
            pointer = merge_pointer("#/paths", path)
            if not path.startswith("/"):
                self.error(
                    "path-invalid",
                    pointer,
                    f"path {path!r} must start with '/'",
                )
            if "?" in path:
                self.error(
                    "path-invalid",
                    pointer,
                    f"path {path!r} must not contain a query string",
                )
            names = self._check_template(path, pointer)
            signature = TAG_RE.sub("{}", path)
            if signature in templates and templates[signature] != path:
                self.warning(
                    "path-duplicate",
                    pointer,
                    f"path {path!r} is equivalent to {templates[signature]!r} after templating",
                )
            else:
                templates.setdefault(signature, path)
            count += 1
            self.check_path_item(path, paths[path], pointer, template=names)
        return count

    def _check_template(self, path: str, pointer: str) -> set[str] | None:
        depth = 0
        for char in path:
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth < 0:
                    break
        if depth != 0:
            self.error("path-template-invalid", pointer, "path template has unbalanced braces")
            return None
        names: list[str] = []
        for match in TAG_RE.finditer(path):
            name = match.group(1)
            if not name:
                self.error(
                    "path-template-invalid",
                    pointer,
                    "path template has an empty parameter",
                )
                continue
            if name in names:
                self.error(
                    "path-template-invalid",
                    pointer,
                    f"path template repeats parameter {{{name}}}",
                )
            names.append(name)
        for segment in path.split("/"):
            if "{" in segment and "}" in segment:
                start, end = segment.find("{"), segment.find("}")
                prefix = segment[:start].strip()
                suffix = segment[end + 1 :].strip()
                if prefix or suffix:
                    self.warning(
                        "path-template-partial",
                        pointer,
                        f"parameter {{{segment[start + 1 : end]}}} shares a path segment with literal text",
                    )
        return set(names)

    def _check_webhooks(self, webhooks: Any) -> None:
        if not isinstance(webhooks, dict):
            self.error("webhooks-invalid", "#/webhooks", "webhooks must be an object")
            return
        for name in sorted(webhooks):
            if name.startswith("x-"):
                continue
            pointer = merge_pointer("#/webhooks", name)
            self.check_path_item(name, webhooks[name], pointer, template=set())

    def check_path_item(
        self,
        path: str,
        value: Any,
        pointer: str,
        template: set[str] | None,
        record: bool = True,
    ) -> None:
        resolved = self.resolve_node(value, pointer)
        if resolved is None:
            return
        item, item_pointer = resolved
        if not isinstance(item, dict):
            self.error("path-item-invalid", item_pointer, "path item must be an object")
            return
        for field in ("summary", "description"):
            if field in item and not isinstance(item[field], str):
                self.error(
                    "path-item-invalid",
                    merge_pointer(item_pointer, field),
                    f"{field} must be a string",
                )
        self._check_servers(item.get("servers"), merge_pointer(item_pointer, "servers"))
        for key in sorted(item):
            if key.startswith("x-") or key in PATH_ITEM_KEYS:
                continue
            self.warning(
                "path-item-key-unknown",
                merge_pointer(item_pointer, key),
                f"unknown path item field {key!r}",
            )
        path_params: list[tuple[str, str, str]] = []
        raw_params = item.get("parameters")
        if raw_params is not None:
            if not isinstance(raw_params, list):
                self.error(
                    "parameters-invalid",
                    merge_pointer(item_pointer, "parameters"),
                    "parameters must be an array",
                )
            else:
                path_params = self._check_parameter_list(
                    raw_params, merge_pointer(item_pointer, "parameters"), template
                )
        for method in HTTP_METHODS:
            if method not in item:
                continue
            op_pointer = merge_pointer(item_pointer, method)
            self._check_operation(
                path, method, item[method], op_pointer, path_params, template, record
            )

    def _check_parameter_list(
        self, params: Sequence[Any], pointer: str, template: set[str] | None
    ) -> list[tuple[str, str, str]]:
        declared: list[tuple[str, str, str]] = []
        seen: set[tuple[str, str]] = set()
        for index, param in enumerate(params):
            child = merge_pointer(pointer, str(index))
            if not isinstance(param, dict):
                self.error("parameter-invalid", child, "parameter must be an object")
                continue
            key = self.check_parameter(param, child, template)
            if key is None:
                continue
            position = (key[0], key[1])
            if position in seen:
                self.error(
                    "parameter-duplicate",
                    child,
                    f"parameter {key[0]!r} in {key[1]} is defined more than once",
                )
                continue
            seen.add(position)
            declared.append(key)
        return declared

    # -- operations ------------------------------------------------------

    def _check_operation(
        self,
        path: str,
        method: str,
        value: Any,
        pointer: str,
        path_params: list[tuple[str, str, str]],
        template: set[str] | None = None,
        record: bool = True,
    ) -> None:
        if not isinstance(value, dict):
            self.error("operation-invalid", pointer, "operation must be an object")
            return
        for field in ("summary", "description"):
            if field in value and not isinstance(value[field], str):
                self.error(
                    "operation-invalid",
                    merge_pointer(pointer, field),
                    f"{field} must be a string",
                )
        if "deprecated" in value and not isinstance(value["deprecated"], bool):
            self.error(
                "operation-invalid",
                merge_pointer(pointer, "deprecated"),
                "deprecated must be a boolean",
            )
        self._check_external_docs(value.get("externalDocs"), merge_pointer(pointer, "externalDocs"))
        self._check_servers(value.get("servers"), merge_pointer(pointer, "servers"))
        self._check_security_list(value.get("security"), merge_pointer(pointer, "security"))
        for key in sorted(value):
            if key.startswith("x-") or key in OPERATION_KEYS:
                continue
            self.warning(
                "operation-key-unknown",
                merge_pointer(pointer, key),
                f"unknown operation field {key!r}",
            )

        op_id = value.get("operationId")
        if op_id is not None:
            if not isinstance(op_id, str) or not op_id.strip():
                self.error(
                    "operation-id-invalid",
                    merge_pointer(pointer, "operationId"),
                    "operationId must be a non-empty string",
                )
                op_id = None
            elif record:
                if op_id in self.operation_ids:
                    self.error(
                        "operation-id-duplicate",
                        merge_pointer(pointer, "operationId"),
                        f"operationId {op_id!r} is already used at {self.operation_ids[op_id]}",
                    )
                else:
                    self.operation_ids[op_id] = pointer
        elif record and method not in ("options", "head", "trace"):
            self.warning(
                "operation-id-missing",
                pointer,
                f"operation {method.upper()} {path} has no operationId",
            )

        tags = value.get("tags")
        if tags is not None:
            tags_pointer = merge_pointer(pointer, "tags")
            if not isinstance(tags, list) or not _is_str_list(tags):
                self.error(
                    "operation-invalid",
                    tags_pointer,
                    "tags must be an array of strings",
                )
                tags = []
            else:
                seen_tags: set[str] = set()
                for index, tag in enumerate(tags):
                    if tag in seen_tags:
                        self.warning(
                            "tag-repeated",
                            merge_pointer(tags_pointer, str(index)),
                            f"tag {tag!r} is listed more than once",
                        )
                    seen_tags.add(tag)
                    if not record:
                        continue
                    self.tag_usage.add(tag)
                    if tag not in self.declared_tags and self.document.get("tags") is not None:
                        self.warning(
                            "tag-undeclared",
                            merge_pointer(tags_pointer, str(index)),
                            f"tag {tag!r} is not declared in the root tags array",
                        )
        else:
            tags = []

        declared = list(path_params)
        raw_params = value.get("parameters")
        if raw_params is not None:
            params_pointer = merge_pointer(pointer, "parameters")
            if not isinstance(raw_params, list):
                self.error("parameters-invalid", params_pointer, "parameters must be an array")
            else:
                declared.extend(self._check_parameter_list(raw_params, params_pointer, template))
        self._check_path_parameters(path, method, pointer, declared, template)

        responses = value.get("responses")
        responses_pointer = merge_pointer(pointer, "responses")
        response_count = 0
        if responses is None:
            self.error(
                "responses-missing",
                pointer,
                f"operation {method.upper()} {path} requires a responses object",
            )
        elif not isinstance(responses, dict):
            self.error("responses-invalid", responses_pointer, "responses must be an object")
        else:
            response_count = self._check_responses(responses, responses_pointer)

        if "requestBody" in value:
            self.check_request_body(value["requestBody"], merge_pointer(pointer, "requestBody"))
        if "callbacks" in value:
            callbacks = value["callbacks"]
            callbacks_pointer = merge_pointer(pointer, "callbacks")
            if not isinstance(callbacks, dict):
                self.error(
                    "callbacks-invalid",
                    callbacks_pointer,
                    "callbacks must be an object",
                )
            else:
                for name in sorted(callbacks):
                    check_callback(self, callbacks[name], merge_pointer(callbacks_pointer, name))

        if record:
            self.operations.append(
                OperationSummary(
                    path=path,
                    method=method,
                    operation_id=op_id if isinstance(op_id, str) else "",
                    parameters=len(declared),
                    responses=response_count,
                    tags=list(tags),
                )
            )

    def _check_path_parameters(
        self,
        path: str,
        method: str,
        pointer: str,
        declared: list[tuple[str, str, str]],
        template: set[str] | None,
    ) -> None:
        if template is None:
            return
        names: set[str] = set()
        for name, location, param_pointer in declared:
            if location != "path":
                continue
            if name not in template:
                self.error(
                    "path-parameter-undeclared",
                    param_pointer,
                    f"path parameter {name!r} is not in the path template {path!r}",
                )
            else:
                names.add(name)
        for missing in sorted(template - names):
            self.error(
                "path-parameter-missing",
                pointer,
                f"path template parameter {{{missing}}} is not declared for {method.upper()} {path}",
            )

    # -- parameters, request bodies, responses, headers ------------------

    def check_parameter(
        self, value: Any, pointer: str, template: set[str] | None
    ) -> tuple[str, str, str] | None:
        resolved = self.resolve_node(value, pointer)
        if resolved is None:
            return None
        node, node_pointer = resolved
        if not isinstance(node, dict):
            self.error("parameter-invalid", node_pointer, "parameter must be an object")
            return None
        name = node.get("name")
        if not isinstance(name, str) or not name:
            self.error("parameter-invalid", node_pointer, "parameter requires a non-empty name")
            name = ""
        location = node.get("in")
        if location not in PARAMETER_LOCATIONS:
            self.error(
                "parameter-invalid",
                node_pointer,
                "parameter 'in' must be one of query, header, path or cookie",
            )
            location = ""
        required = node.get("required")
        if location == "path":
            if required is not True:
                self.error(
                    "path-parameter-required",
                    node_pointer,
                    f"path parameter {name!r} must set required: true",
                )
            if isinstance(required, bool) is False and required is not None:
                self.error(
                    "parameter-invalid",
                    merge_pointer(node_pointer, "required"),
                    "required must be a boolean",
                )
        elif "required" in node and not isinstance(required, bool):
            self.error(
                "parameter-invalid",
                merge_pointer(node_pointer, "required"),
                "required must be a boolean",
            )
        if location == "header" and name.lower() in RESERVED_HEADERS:
            self.warning(
                "parameter-header-reserved",
                node_pointer,
                f"header parameter {name!r} is reserved and ignored by OpenAPI tools",
            )
        for field in ("deprecated", "allowEmptyValue", "explode", "allowReserved"):
            if field in node and not isinstance(node[field], bool):
                self.error(
                    "parameter-invalid",
                    merge_pointer(node_pointer, field),
                    f"{field} must be a boolean",
                )
        style = node.get("style")
        if style is not None and not isinstance(style, str):
            self.error(
                "parameter-invalid",
                merge_pointer(node_pointer, "style"),
                "style must be a string",
            )
        has_schema = "schema" in node
        has_content = "content" in node
        if has_schema and has_content:
            self.error(
                "parameter-content-both",
                node_pointer,
                "parameter must not set both schema and content",
            )
        elif not has_schema and not has_content:
            self.error(
                "parameter-content-missing",
                node_pointer,
                "parameter must set either schema or content",
            )
        if has_schema:
            self.schema_checker.check(node["schema"], merge_pointer(node_pointer, "schema"))
        if has_content:
            self._check_content(node["content"], merge_pointer(node_pointer, "content"))
        if "example" in node and "examples" in node:
            self.warning(
                "parameter-example-both",
                node_pointer,
                "parameter sets both example and examples; example is ignored",
            )
        if "examples" in node:
            self._check_examples(node["examples"], merge_pointer(node_pointer, "examples"))
        return name, location, node_pointer

    def _check_examples(self, examples: Any, pointer: str) -> None:
        if not isinstance(examples, dict):
            self.error("examples-invalid", pointer, "examples must be an object")
            return
        for name in sorted(examples):
            child = merge_pointer(pointer, name)
            resolved = self.resolve_node(examples[name], child)
            if resolved is None:
                continue
            node, node_pointer = resolved
            check_example(self, node, node_pointer)

    def _check_content(self, content: Any, pointer: str) -> int:
        if not isinstance(content, dict) or not content:
            self.error("content-invalid", pointer, "content must be a non-empty object")
            return 0
        count = 0
        for media_type in sorted(content):
            child = merge_pointer(pointer, media_type)
            if media_type.lower() != "default" and not MEDIA_TYPE_RE.match(media_type):
                self.warning(
                    "content-media-type-invalid",
                    child,
                    f"media type {media_type!r} does not look like type/subtype",
                )
            count += 1
            item = content[media_type]
            if not isinstance(item, dict):
                self.error("content-invalid", child, "media type mapping must be an object")
                continue
            if "schema" in item:
                self.schema_checker.check(item["schema"], merge_pointer(child, "schema"))
            if "example" in item and "examples" in item:
                self.warning(
                    "content-example-both",
                    child,
                    "media type sets both example and examples; example is ignored",
                )
            if "examples" in item:
                self._check_examples(item["examples"], merge_pointer(child, "examples"))
            if "encoding" in item and not isinstance(item["encoding"], dict):
                self.error(
                    "content-invalid",
                    merge_pointer(child, "encoding"),
                    "encoding must be an object",
                )
        return count

    def check_request_body(self, value: Any, pointer: str) -> None:
        resolved = self.resolve_node(value, pointer)
        if resolved is None:
            return
        node, node_pointer = resolved
        if not isinstance(node, dict):
            self.error("request-body-invalid", node_pointer, "requestBody must be an object")
            return
        if "content" not in node:
            self.error("request-body-invalid", node_pointer, "requestBody requires content")
        else:
            self._check_content(node["content"], merge_pointer(node_pointer, "content"))
        if "required" in node and not isinstance(node["required"], bool):
            self.error(
                "request-body-invalid",
                merge_pointer(node_pointer, "required"),
                "required must be a boolean",
            )
        if "description" in node and not isinstance(node["description"], str):
            self.error(
                "request-body-invalid",
                merge_pointer(node_pointer, "description"),
                "description must be a string",
            )

    def _check_responses(self, responses: dict[str, Any], pointer: str) -> int:
        count = 0
        if not responses:
            self.error(
                "responses-missing",
                pointer,
                "responses must contain at least one response",
            )
            return 0
        has_success = False
        for code in sorted(responses):
            if code.startswith("x-"):
                continue
            child = merge_pointer(pointer, code)
            valid = code == "default" or STATUS_RE.match(code) is not None
            ranged = RANGE_RE.match(code) is not None
            if ranged and self.family == "3.1":
                valid = True
            if not valid:
                if ranged:
                    self.error(
                        "response-status-version",
                        child,
                        f"status range {code!r} requires OpenAPI 3.1",
                    )
                else:
                    self.error(
                        "response-status-invalid",
                        child,
                        f"response key {code!r} must be 'default' or a three-digit HTTP status code",
                    )
            if valid and code.startswith(("2", "2XX")):
                has_success = True
            count += 1
            self.check_response(responses[code], child)
        if not has_success:
            self.warning(
                "responses-no-success",
                pointer,
                "responses define no success (2xx) status",
            )
        return count

    def check_response(self, value: Any, pointer: str) -> None:
        resolved = self.resolve_node(value, pointer)
        if resolved is None:
            return
        node, node_pointer = resolved
        if not isinstance(node, dict):
            self.error("response-invalid", node_pointer, "response must be an object")
            return
        if "description" not in node:
            self.error(
                "response-description-missing",
                node_pointer,
                "response requires a description (use an empty string)",
            )
        elif not isinstance(node["description"], str):
            self.error(
                "response-invalid",
                merge_pointer(node_pointer, "description"),
                "response description must be a string",
            )
        if "content" in node:
            self._check_content(node["content"], merge_pointer(node_pointer, "content"))
        if "headers" in node:
            headers = node["headers"]
            headers_pointer = merge_pointer(node_pointer, "headers")
            if not isinstance(headers, dict):
                self.error("headers-invalid", headers_pointer, "headers must be an object")
            else:
                for name in sorted(headers):
                    self.check_header(headers[name], merge_pointer(headers_pointer, name))
        if "links" in node:
            links = node["links"]
            links_pointer = merge_pointer(node_pointer, "links")
            if not isinstance(links, dict):
                self.error("links-invalid", links_pointer, "links must be an object")
            else:
                for name in sorted(links):
                    check_link(self, links[name], merge_pointer(links_pointer, name))

    def check_header(self, value: Any, pointer: str) -> None:
        resolved = self.resolve_node(value, pointer)
        if resolved is None:
            return
        node, node_pointer = resolved
        check_header_object(self, node, node_pointer)

    # -- stats -----------------------------------------------------------

    def _stats(self, path_count: int) -> Stats:
        components = self.document.get("components")
        component_count = 0
        schema_count = 0
        if isinstance(components, dict):
            for section, entries in components.items():
                if section.startswith("x-") or not isinstance(entries, dict):
                    continue
                component_count += len(entries)
                if section == "schemas":
                    schema_count = len(entries)
        return Stats(
            paths=path_count,
            operations=len(self.operations),
            components=component_count,
            schemas=schema_count,
        )


def lint_document(document: Any) -> LintResult:
    """Lint an already parsed OpenAPI document."""

    version, family = detect_family(document)
    return Linter(document, family, version).run()


def lint_text(text: str) -> LintResult:
    """Parse JSON text and lint the resulting document."""

    from oaslint.loader import parse_document

    return lint_document(parse_document(text))


def lint_file(path: Path) -> LintResult:
    """Read a JSON file and lint the resulting document."""

    return lint_document(load_json_file(path))
