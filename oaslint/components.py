"""Checks for ``components`` entries and component usage tracking."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote

from oaslint.errors import RefError
from oaslint.pointer import merge_pointer, parse_pointer

SECTIONS_30 = (
    "schemas",
    "responses",
    "parameters",
    "examples",
    "requestBodies",
    "headers",
    "securitySchemes",
    "links",
    "callbacks",
)
SECTIONS_31 = SECTIONS_30 + ("pathItems",)
NAME_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
FLOW_NAMES = ("implicit", "password", "clientCredentials", "authorizationCode")
FLOW_AUTH_REQUIRED = ("implicit", "authorizationCode")
FLOW_TOKEN_REQUIRED = ("password", "clientCredentials", "authorizationCode")


def component_from_ref(ref: Any) -> Any:
    """Return ``(section, name)`` for a local component ``$ref``, else ``None``."""

    if not isinstance(ref, str) or not ref.startswith("#"):
        return None
    fragment = ref[1:]
    if not fragment.startswith("/"):
        return None
    try:
        tokens = parse_pointer(unquote(fragment))
    except RefError:
        return None
    if len(tokens) < 3 or tokens[0] != "components":
        return None
    return (tokens[1], tokens[2])


def used_components(document: dict[str, Any]) -> set[tuple[str, str]]:
    """Find components reachable from references outside ``components``."""

    used: set[tuple[str, str]] = set()
    components = document.get("components")
    roots: dict[str, Any] = {key: value for key, value in document.items() if key != "components"}
    stack: Any = [roots]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            mark = component_from_ref(node.get("$ref"))
            if mark is not None and mark not in used:
                used.add(mark)
                if isinstance(components, dict):
                    section = components.get(mark[0])
                    if isinstance(section, dict) and mark[1] in section:
                        stack.append(section[mark[1]])
            security = node.get("security")
            if isinstance(security, list):
                for requirement in security:
                    if isinstance(requirement, dict):
                        for name in requirement:
                            used.add(("securitySchemes", name))
            for value in node.values():
                stack.append(value)
        elif isinstance(node, list):
            stack.extend(node)
    return used


def register_security_schemes(linter: Any) -> None:
    """Record security scheme definitions before operations are checked."""

    components = linter.document.get("components")
    if not isinstance(components, dict):
        return
    schemes = components.get("securitySchemes")
    if not isinstance(schemes, dict):
        return
    for name, value in schemes.items():
        linter.security_schemes[name] = value


def check_components(linter: Any) -> None:
    document = linter.document
    components = document.get("components")
    if components is None:
        return
    pointer = "#/components"
    if not isinstance(components, dict):
        linter.add("components-invalid", "error", pointer, "components must be an object")
        return
    allowed = SECTIONS_31 if linter.family == "3.1" else SECTIONS_30
    for section in sorted(components):
        if section.startswith("x-"):
            continue
        section_pointer = merge_pointer(pointer, section)
        if section not in allowed:
            if section in SECTIONS_31:
                linter.add(
                    "component-section-version",
                    "error",
                    section_pointer,
                    f"components/{section} requires OpenAPI 3.1",
                )
            else:
                linter.add(
                    "component-section-unknown",
                    "warning",
                    section_pointer,
                    f"unknown components section {section!r}",
                )
            continue
        entries = components[section]
        if not isinstance(entries, dict):
            linter.add(
                "component-section-invalid",
                "error",
                section_pointer,
                f"components/{section} must be an object",
            )
            continue
        for name in sorted(entries):
            child = merge_pointer(section_pointer, name)
            if not name or not NAME_RE.match(name):
                linter.add(
                    "component-key-invalid",
                    "error",
                    child,
                    f"component name {name!r} must match [a-zA-Z0-9._-]+",
                )
            _check_entry(linter, section, name, entries[name], child)

    used = used_components(document)
    for section in sorted(components):
        entries = components[section]
        if section not in allowed or not isinstance(entries, dict):
            continue
        for name in sorted(entries):
            if (section, name) in used:
                continue
            linter.add(
                "component-unused",
                "warning",
                merge_pointer(pointer, section, name),
                f"component {section} {name!r} is defined but never referenced",
            )


def _check_entry(linter: Any, section: str, name: str, value: Any, pointer: str) -> None:
    if section == "schemas":
        linter.schema_checker.check(value, pointer)
    elif section == "responses":
        linter.check_response(value, pointer)
    elif section == "parameters":
        linter.check_parameter(value, pointer, template=None)
    elif section == "requestBodies":
        linter.check_request_body(value, pointer)
    elif section == "headers":
        linter.check_header(value, pointer)
    elif section == "securitySchemes":
        check_security_scheme(linter, value, pointer)
    elif section == "examples":
        check_example(linter, value, pointer)
    elif section == "links":
        check_link(linter, value, pointer)
    elif section == "callbacks":
        check_callback(linter, value, pointer)
    elif section == "pathItems":
        linter.check_path_item(name, value, pointer, template=None, record=False)


def check_header_object(linter: Any, node: Any, pointer: str) -> None:
    """Validate a resolved Header Object (a Parameter Object without name/in)."""

    if not isinstance(node, dict):
        linter.add("header-invalid", "error", pointer, "header must be an object")
        return
    has_schema = "schema" in node
    has_content = "content" in node
    if has_schema and has_content:
        linter.add(
            "header-content-both",
            "error",
            pointer,
            "header must not set both schema and content",
        )
    elif not has_schema and not has_content:
        linter.add(
            "header-content-missing",
            "error",
            pointer,
            "header must set either schema or content",
        )
    if has_schema:
        linter.schema_checker.check(node["schema"], merge_pointer(pointer, "schema"))
    if has_content:
        linter._check_content(node["content"], merge_pointer(pointer, "content"))
    for field in ("required", "deprecated", "explode"):
        if field in node and not isinstance(node[field], bool):
            linter.add(
                "header-invalid",
                "error",
                merge_pointer(pointer, field),
                f"{field} must be a boolean",
            )
    if "description" in node and not isinstance(node["description"], str):
        linter.add(
            "header-invalid",
            "error",
            merge_pointer(pointer, "description"),
            "description must be a string",
        )


def check_example(linter: Any, value: Any, pointer: str) -> None:
    resolved = linter.resolve_node(value, pointer)
    if resolved is None:
        return
    node, node_pointer = resolved
    if not isinstance(node, dict):
        linter.add("example-invalid", "error", node_pointer, "example must be an object")
        return
    has_value = "value" in node
    has_external = "externalValue" in node
    if has_value and has_external:
        linter.add(
            "example-both",
            "warning",
            node_pointer,
            "example has both value and externalValue; value is ignored",
        )
    if not has_value and not has_external:
        linter.add(
            "example-empty",
            "warning",
            node_pointer,
            "example has neither value nor externalValue",
        )
    if has_external and not isinstance(node["externalValue"], str):
        linter.add(
            "example-invalid",
            "error",
            merge_pointer(node_pointer, "externalValue"),
            "externalValue must be a string",
        )
    for field in ("summary", "description"):
        if field in node and not isinstance(node[field], str):
            linter.add(
                "example-invalid",
                "error",
                merge_pointer(node_pointer, field),
                f"{field} must be a string",
            )


def check_link(linter: Any, value: Any, pointer: str) -> None:
    resolved = linter.resolve_node(value, pointer)
    if resolved is None:
        return
    node, node_pointer = resolved
    if not isinstance(node, dict):
        linter.add("link-invalid", "error", node_pointer, "link must be an object")
        return
    has_ref = "operationRef" in node
    has_id = "operationId" in node
    if has_ref and has_id:
        linter.add(
            "link-both",
            "error",
            node_pointer,
            "link must not set both operationRef and operationId",
        )
    if not has_ref and not has_id:
        linter.add(
            "link-empty",
            "warning",
            node_pointer,
            "link has neither operationRef nor operationId",
        )
    if has_id and not isinstance(node["operationId"], str):
        linter.add(
            "link-invalid",
            "error",
            merge_pointer(node_pointer, "operationId"),
            "operationId must be a string",
        )


def check_callback(linter: Any, value: Any, pointer: str) -> None:
    resolved = linter.resolve_node(value, pointer)
    if resolved is None:
        return
    node, node_pointer = resolved
    if not isinstance(node, dict):
        linter.add("callback-invalid", "error", node_pointer, "callback must be an object")
        return
    for expression in sorted(node):
        if expression.startswith("x-"):
            continue
        child = merge_pointer(node_pointer, expression)
        linter.check_path_item(expression, node[expression], child, template=None)


def check_security_scheme(linter: Any, value: Any, pointer: str) -> None:
    resolved = linter.resolve_node(value, pointer)
    if resolved is None:
        return
    node, pointer = resolved
    if not isinstance(node, dict):
        linter.add(
            "security-scheme-invalid",
            "error",
            pointer,
            "security scheme must be an object",
        )
        return
    kind = node.get("type")
    if not isinstance(kind, str) or not kind:
        linter.add(
            "security-scheme-type",
            "error",
            pointer,
            "security scheme requires a type (apiKey, http, oauth2, openIdConnect, mutualTLS)",
        )
        return
    if kind == "apiKey":
        if not isinstance(node.get("name"), str) or not node.get("name"):
            linter.add(
                "security-scheme-invalid",
                "error",
                pointer,
                "apiKey security scheme requires a non-empty name",
            )
        where = node.get("in")
        if where not in ("query", "header", "cookie"):
            linter.add(
                "security-scheme-invalid",
                "error",
                merge_pointer(pointer, "in"),
                "apiKey 'in' must be query, header or cookie",
            )
    elif kind == "http":
        scheme = node.get("scheme")
        if not isinstance(scheme, str) or not scheme:
            linter.add(
                "security-scheme-invalid",
                "error",
                pointer,
                "http security scheme requires a non-empty scheme",
            )
        if "bearerFormat" in node and not isinstance(node["bearerFormat"], str):
            linter.add(
                "security-scheme-invalid",
                "error",
                merge_pointer(pointer, "bearerFormat"),
                "bearerFormat must be a string",
            )
    elif kind == "oauth2":
        _check_oauth2(linter, node, pointer)
    elif kind == "openIdConnect":
        url = node.get("openIdConnectUrl")
        if not isinstance(url, str) or not url:
            linter.add(
                "security-scheme-invalid",
                "error",
                pointer,
                "openIdConnect security scheme requires openIdConnectUrl",
            )
    elif kind == "mutualTLS":
        if linter.family != "3.1":
            linter.add(
                "security-scheme-version",
                "error",
                pointer,
                "mutualTLS security schemes require OpenAPI 3.1",
            )
    else:
        linter.add(
            "security-scheme-type",
            "error",
            pointer,
            f"unknown security scheme type {kind!r}",
        )


def _check_oauth2(linter: Any, node: dict[str, Any], pointer: str) -> None:
    flows = node.get("flows")
    flows_pointer = merge_pointer(pointer, "flows")
    if not isinstance(flows, dict) or not flows:
        linter.add(
            "security-flows-invalid",
            "error",
            flows_pointer,
            "oauth2 security scheme requires a non-empty flows object",
        )
        return
    for name in sorted(flows):
        child = merge_pointer(flows_pointer, name)
        flow = flows[name]
        if name not in FLOW_NAMES:
            linter.add(
                "security-flow-invalid",
                "error",
                child,
                f"unknown OAuth2 flow {name!r}",
            )
            continue
        if not isinstance(flow, dict):
            linter.add("security-flow-invalid", "error", child, "flow must be an object")
            continue
        for field, required in (
            ("authorizationUrl", name in FLOW_AUTH_REQUIRED),
            ("tokenUrl", name in FLOW_TOKEN_REQUIRED),
            ("refreshUrl", False),
        ):
            if field not in flow:
                if required:
                    linter.add(
                        "security-flow-invalid",
                        "error",
                        child,
                        f"{name} flow requires {field}",
                    )
                continue
            if not isinstance(flow[field], str) or not flow[field]:
                linter.add(
                    "security-flow-invalid",
                    "error",
                    merge_pointer(child, field),
                    f"{field} must be a non-empty string",
                )
        scopes = flow.get("scopes")
        if not isinstance(scopes, dict):
            linter.add(
                "security-flow-invalid",
                "error",
                merge_pointer(child, "scopes"),
                "flow requires a scopes object",
            )
        else:
            for scope, description in scopes.items():
                if not isinstance(description, str):
                    linter.add(
                        "security-flow-invalid",
                        "error",
                        merge_pointer(child, "scopes", scope),
                        "scope description must be a string",
                    )
