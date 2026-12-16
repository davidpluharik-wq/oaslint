"""JSON Pointer helpers and local ``$ref`` reference resolution."""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from oaslint.errors import RefError


def escape_token(token: str) -> str:
    """Escape one JSON Pointer reference token (RFC 6901)."""

    return token.replace("~", "~0").replace("/", "~1")


def unescape_token(token: str) -> str:
    """Unescape one JSON Pointer reference token."""

    out: list[str] = []
    index = 0
    while index < len(token):
        char = token[index]
        if char == "~":
            if index + 1 >= len(token):
                raise RefError(f"invalid escape in JSON Pointer token {token!r}")
            nxt = token[index + 1]
            if nxt == "0":
                out.append("~")
            elif nxt == "1":
                out.append("/")
            else:
                raise RefError(f"invalid escape '~{nxt}' in JSON Pointer token")
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def parse_pointer(pointer: str) -> list[str]:
    """Split a JSON Pointer string into unescaped tokens."""

    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise RefError(f"JSON Pointer {pointer!r} must be empty or start with '/'")
    return [unescape_token(token) for token in pointer[1:].split("/")]


def format_pointer(tokens: list[str]) -> str:
    """Build a JSON Pointer string from raw tokens."""

    if not tokens:
        return ""
    return "/" + "/".join(escape_token(token) for token in tokens)


def merge_pointer(base: str, *tokens: str) -> str:
    """Append raw tokens to a pointer string."""

    return base + format_pointer(list(tokens))


def lookup(document: Any, tokens: list[str]) -> Any:
    """Walk ``document`` by pointer tokens; raise RefError when a step is missing."""

    current = document
    for token in tokens:
        if isinstance(current, dict):
            if token not in current:
                raise RefError(
                    f"pointer token {token!r} does not exist",
                    code="ref-unresolved",
                )
            current = current[token]
        elif isinstance(current, list):
            if not token.isdigit() or (len(token) > 1 and token[0] == "0"):
                raise RefError(f"list index {token!r} is not valid", code="ref-unresolved")
            index = int(token)
            if index >= len(current):
                raise RefError(f"list index {index} is out of range", code="ref-unresolved")
            current = current[index]
        else:
            raise RefError(
                f"cannot descend into a scalar at {token!r}",
                code="ref-unresolved",
            )
    return current


class Resolver:
    """Resolves local ``$ref`` values against one document and tracks usage."""

    def __init__(self, document: Any) -> None:
        self.document = document
        self.used: set = set()

    def resolve(self, ref: Any, base_pointer: str = "") -> tuple[Any, str]:
        """Resolve ``ref`` to ``(value, pointer)``.

        ``base_pointer`` is accepted for readability at call sites; only local
        same-document references (starting with ``#``) are supported.
        """

        del base_pointer
        if not isinstance(ref, str):
            raise RefError("$ref must be a string", code="ref-type")
        if not ref:
            raise RefError("$ref must not be empty", code="ref-invalid")
        if not ref.startswith("#"):
            raise RefError(
                f"only local $ref values starting with '#' are supported (found {ref!r})",
                code="ref-external",
            )
        fragment = ref[1:]
        if fragment.startswith("/") is False and fragment != "":
            raise RefError(
                f"only JSON Pointer $ref fragments are supported (found {ref!r})",
                code="ref-invalid",
            )
        decoded = unquote(fragment)
        tokens = parse_pointer(decoded)
        pointer = format_pointer(tokens)
        value = lookup(self.document, tokens)
        self._mark_used(pointer)
        return value, pointer

    def _mark_used(self, pointer: str) -> None:
        tokens = parse_pointer(pointer)
        if len(tokens) >= 3 and tokens[0] == "components" and tokens[1] != "schemas":
            self.used.add((tokens[1], tokens[2]))
        elif len(tokens) >= 3 and tokens[0] == "components" and tokens[1] == "schemas":
            self.used.add(("schemas", tokens[2]))

    def ref_chain(self, value: Any, pointer: str) -> tuple[Any, str]:
        """Follow a chain of ``$ref`` objects to a final value."""

        seen = {pointer}
        current = value
        current_pointer = pointer
        while isinstance(current, dict) and "$ref" in current:
            current, current_pointer = self.resolve(current["$ref"], current_pointer)
            if current_pointer in seen:
                raise RefError("$ref chain forms a loop", code="ref-cycle")
            seen.add(current_pointer)
        return current, current_pointer

    def component_name(self, pointer: str) -> tuple[str, str] | None:
        """Return ``(section, name)`` when pointer targets a component entry."""

        tokens = parse_pointer(pointer)
        if len(tokens) < 3 or tokens[0] != "components":
            return None
        return tokens[1], tokens[2]

    def describe_used(self) -> list[tuple[str, str]]:
        return sorted(self.used)
