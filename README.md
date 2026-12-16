# oaslint

[![CI](https://github.com/davidpluharik-wq/oaslint/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/davidpluharik-wq/oaslint/actions/workflows/ci.yml)

Offline OpenAPI 3.x JSON linter. It reads a single OpenAPI 3.0.x or 3.1.x JSON
document, resolves local `$ref` pointers and reports structural problems with
precise JSON Pointer locations. No network access, no dependencies, Python 3.9+.

## What it does

- Resolves local JSON Pointer references (`#/components/...`) and reports
  missing targets, malformed pointers, unsupported external refs and loops.
- Checks document structure: `info`, `servers`, `tags`, `security`, `paths`,
  `webhooks` (3.1), `components` and operation objects.
- Validates operations: requires `responses`, flags duplicate or missing
  `operationId` values, unknown operation fields, undeclared tags and invalid
  response status keys.
- Validates parameters, request bodies, responses, headers, examples, links and
  callbacks, including path-template parameter matching (`{petId}` must be
  declared with `in: path` and `required: true`).
- Checks OpenAPI 3.0 and 3.1 Schema Objects: types, `enum`, `required`,
  `properties`, items, combinators, numeric bounds, string/array/object counts,
  patterns, discriminators and version-specific keywords such as `nullable`,
  boolean schemas, type arrays and `prefixItems`.
- Reports unused components (transitively, including `securitySchemes` used by
  name in security requirements).

## Quick start

```console
$ oaslint lint examples/valid.json
Petstore Lite (OpenAPI 3.0.3)
2 paths, 4 operations, 5 components, 3 schemas
no findings
```

A document with problems exits 1 and lists every finding:

```console
$ oaslint lint examples/issues.json
Petstore Issues (OpenAPI 3.0.3)
3 paths, 4 operations, 3 components, 3 schemas
warning [operation-id-missing] #/paths/~1health/get: operation GET /health has no operationId
error [response-status-invalid] #/paths/~1health/get/responses/6xx: response key '6xx' must be 'default' or a three-digit HTTP status code
error [schema-range-invalid] #/components/schemas/LegacyPet/properties/count: minimum 10 is greater than maximum 2
error [operation-id-duplicate] #/paths/~1pets/post/operationId: operationId 'listPets' is already used at #/paths/~1pets/get
warning [schema-required-undefined] #/components/schemas/NewPet/required/1: required property 'species' is not declared in properties
error [path-parameter-undeclared] #/paths/~1pets~1{petId}/get/parameters/0: path parameter 'id' is not in the path template '/pets/{petId}'
error [path-parameter-missing] #/paths/~1pets~1{petId}/get: path template parameter {petId} is not declared for GET /pets/{petId}
warning [component-unused] #/components/schemas/Orphan: component schemas 'Orphan' is defined but never referenced
warning [tag-unused] #/tags: tag 'store' is declared but not used by any operation
9 findings: 5 errors, 4 warnings
```

## Install

From a checkout:

```sh
$ python -m pip install .
```

Or install in editable mode for development:

```sh
$ python -m pip install -e .
```

Requires Python 3.9 or newer and has zero runtime dependencies.

## Commands

```text
oaslint [--json] lint FILE
oaslint --version
```

- `oaslint lint FILE` reads an OpenAPI JSON document and prints a summary, one
  line per finding and a count line (`no findings` when clean).
- `--json` switches output to a JSON object. It is accepted before or after
  the `lint` subcommand.
- `--version` prints `oaslint 0.1.0`.

## JSON output

```json
{
  "ok": true,
  "openapi": "3.0.3",
  "title": "Petstore Lite",
  "errors": 0,
  "warnings": 0,
  "stats": {
    "paths": 2,
    "operations": 4,
    "components": 5,
    "schemas": 3
  },
  "operations": [
    {
      "method": "get",
      "path": "/pets",
      "operation_id": "listPets",
      "parameters": 1,
      "responses": 2,
      "tags": [
        "pets"
      ]
    },
    {
      "method": "post",
      "path": "/pets",
      "operation_id": "createPet",
      "parameters": 0,
      "responses": 2,
      "tags": [
        "pets"
      ]
    },
    {
      "method": "get",
      "path": "/pets/{petId}",
      "operation_id": "getPet",
      "parameters": 1,
      "responses": 2,
      "tags": [
        "pets"
      ]
    },
    {
      "method": "delete",
      "path": "/pets/{petId}",
      "operation_id": "deletePet",
      "parameters": 1,
      "responses": 2,
      "tags": [
        "pets"
      ]
    }
  ],
  "findings": []
}
```

Each finding has `code`, `severity` (`error` or `warning`), `pointer` (a JSON
Pointer into the document) and `message`. `operations` lists every operation
found under `paths` and `webhooks`.

## Finding codes

The most common codes:

| Code | Severity | Meaning |
| --- | --- | --- |
| `paths-missing`, `paths-invalid` | error | root `paths` is missing or not an object |
| `path-invalid`, `path-template-invalid`, `path-duplicate` | error/warning | bad path key, unbalanced `{}` or equivalent templated path |
| `operation-id-duplicate`, `operation-id-missing` | error/warning | repeated or absent `operationId` |
| `responses-missing`, `response-status-invalid` | error | missing responses or bad status key |
| `response-description-missing` | error | response has no `description` |
| `path-parameter-missing`, `path-parameter-undeclared` | error | path template and `in: path` parameters disagree |
| `path-parameter-required` | error | path parameter does not set `required: true` |
| `parameter-duplicate`, `parameter-content-missing`, `parameter-content-both` | error | parameter shape problems |
| `ref-unresolved`, `ref-external`, `ref-cycle`, `ref-invalid` | error | local `$ref` problems |
| `component-unused` | warning | component is never referenced |
| `component-key-invalid`, `component-section-invalid` | error | bad component name or section |
| `security-unknown`, `security-scheme-invalid`, `security-flow-invalid` | error | security requirement or scheme problems |
| `schema-type-invalid`, `schema-invalid`, `schema-range-invalid` | error | malformed or contradictory schema |
| `schema-required-undefined`, `schema-enum-duplicate` | warning | schema soft problems |
| `schema-keyword-version`, `schema-nullable-removed` | warning/error | keyword used with the wrong OpenAPI version |
| `tag-unused`, `tag-undeclared`, `tag-repeated` | warning | tag bookkeeping |
| `operation-key-unknown`, `path-item-key-unknown` | warning | unknown non-`x-` fields |

Unknown `x-` extension fields are ignored everywhere.

## Exit codes and errors

| Exit code | Meaning |
| --- | --- |
| 0 | document linted with no findings |
| 1 | findings were reported (errors or warnings) |
| 2 | usage, I/O, JSON or unsupported OpenAPI version error |

Input problems are printed to stderr as `oaslint: <message>` without a
traceback. Results go to stdout.

## Scope and versions

- Supports OpenAPI 3.0.x and 3.1.x JSON documents only; YAML is not parsed.
- Only local same-document `$ref` pointers are supported. External file or URL
  refs are reported as `ref-external`.
- OpenAPI 3.1 differences are honoured: optional `paths`, `webhooks`,
  `pathItems` components, `mutualTLS`, response status ranges like `2XX`, JSON
  Schema type arrays, boolean schemas and `prefixItems`.
- The linter never fetches URLs, validates example payloads against schemas or
  checks whether the API behaves as documented.

## Development

Run the test suite and checks with Python 3.9+:

```sh
$ python -m unittest discover -s tests -t .
$ python tools/make_demo.py --check
$ python scripts/check_readme.py
```

## Limitations

- It is a structural linter, not a full OpenAPI validator: it does not enforce
  every prose rule in the specification (for example header name casing or
  every `style`/`explode` combination).
- JSON parsing uses the standard library: duplicate JSON object keys silently
  keep the last value, so they cannot be reported.
- YAML documents, external refs and `$id`/anchors are out of scope.

## License

MIT. See [LICENSE](LICENSE).
