# Changelog

## 0.1.0

First release.

- `oaslint lint FILE [--json]`: lints one OpenAPI 3.0.x or 3.1.x JSON document
  and reports findings with JSON Pointer locations.
- Local `$ref` resolution: JSON Pointer escaping/unescaping, component usage
  tracking, `ref-unresolved`, `ref-external`, `ref-cycle` and `ref-invalid`.
- Paths, path templates and operations: `path-parameter-missing`,
  `path-parameter-undeclared`, `path-parameter-required`,
  `operation-id-duplicate`, `operation-id-missing` and `path-duplicate`.
- Parameters, request bodies, responses, headers, examples, links, callbacks
  and webhooks, including media type and status code checks.
- OpenAPI 3.0 and 3.1 Schema Object checks: type arrays, boolean schemas,
  `nullable`, combinators, bounds, `required`, `enum`, patterns and
  discriminators.
- Components and security: `component-unused`, `security-unknown`,
  `security-scheme-invalid` and `security-flow-invalid`.
- Exit codes: 0 clean, 1 findings, 2 input or usage errors; errors printed to
  stderr without a traceback.
- Python 3.9+, zero runtime dependencies, 246 unit tests; MIT licensed.
