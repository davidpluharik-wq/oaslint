#!/usr/bin/env bash
# Publish oaslint 0.1.0 to github.com/davidpluharik-wq/oaslint.
#
# Safe to run twice: each step checks whether it already happened. It never
# force-pushes and never touches any other repository.

set -euo pipefail

cd "$(dirname "$0")"

REPO="davidpluharik-wq/oaslint"
DESCRIPTION="Offline OpenAPI 3.x JSON linter: resolves local \$refs and validates paths, operations, parameters, responses, components and schemas."
TOPICS='{"names":["api","cli","json","lint","oas","openapi","schema","validator"]}'
TAG="v0.1.0"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()  { printf '  ok  %s\n' "$*"; }
skip() { printf '  --  %s\n' "$*"; }

say "Checking local repository"
if [ "$(git branch --show-current)" != "main" ] || [ -n "$(git status --porcelain)" ]; then
  echo "  Publish requires main with all changes committed." >&2
  exit 1
fi
EXPECTED_REMOTE="https://github.com/$REPO.git"
if [ "$(git remote get-url --push origin)" != "$EXPECTED_REMOTE" ]; then
  echo "  Expected origin push URL: $EXPECTED_REMOTE" >&2
  exit 1
fi
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
  if [ "$(git rev-parse "$TAG^{commit}")" != "$(git rev-parse HEAD)" ]; then
    echo "  $TAG points to a different commit; review the release version before publishing." >&2
    exit 1
  fi
fi

say "Checking authentication"
LOGIN=$(gh api user --jq .login)
if [ "$LOGIN" != "davidpluharik-wq" ]; then
  echo "  Logged in as $LOGIN, expected davidpluharik-wq." >&2
  echo "  Run: gh auth login -h github.com" >&2
  exit 1
fi
ok "authenticated as $LOGIN"

say "Checking the repository exists"
if gh repo view "$REPO" >/dev/null 2>&1; then
  ok "repository exists"
else
  gh repo create "$REPO" --public --description "$DESCRIPTION"
  ok "created public repository $REPO"
fi

say "Pushing main"
git push -u origin main
ok "main pushed"

say "Setting repository metadata"
DESCRIPTION_JSON=${DESCRIPTION//\\/\\\\}
gh api -X PATCH "repos/$REPO" -f description="$DESCRIPTION_JSON" >/dev/null
ok "description set"
gh api -X PUT "repos/$REPO/topics" --input - <<<"$TOPICS" >/dev/null
ok "8 topics set"

say "Tagging $TAG"
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
  skip "tag $TAG already exists locally"
else
  git tag -a "$TAG" -m "oaslint 0.1.0"
  ok "tagged $TAG"
fi
git push origin "$TAG"
ok "tag pushed"

say "Creating the release"
if gh release view "$TAG" -R "$REPO" >/dev/null 2>&1; then
  skip "release $TAG already exists"
else
  gh release create "$TAG" --verify-tag -R "$REPO" --title "oaslint 0.1.0" --notes-file - <<'NOTES'
First release. Offline OpenAPI 3.x JSON linter that resolves local $refs and
validates paths, operations, parameters, responses, components and schemas.

### What it does

- `oaslint lint FILE [--json]`: lints one OpenAPI 3.0.x or 3.1.x JSON document
  and reports findings with JSON Pointer locations. Exits 1 when any finding is
  reported, 2 on usage, I/O, JSON or version errors.
- Resolves local JSON Pointer `$ref` values and reports missing targets,
  malformed pointers, external refs and reference cycles.
- Checks paths, path templates and operations: `operation-id-duplicate`,
  `operation-id-missing`, `path-parameter-missing`, `path-parameter-undeclared`,
  `path-parameter-required`, status keys and response descriptions.
- Checks parameters, request bodies, responses, headers, examples, links,
  callbacks, webhooks, security schemes and root metadata.
- Validates OpenAPI 3.0 and 3.1 Schema Objects: type arrays, boolean schemas,
  `nullable`, combinators, bounds, `required`, `enum`, patterns and
  discriminators.
- Reports unused components (transitively) and unused or undeclared tags.

### Notes

- Python 3.9+, zero runtime dependencies, 246 unit tests, MIT licensed.
- `oaslint` is an offline structural linter: it supports JSON only (not YAML
  or external refs) and does not prove that an API conforms in every detail.
  Limitations are documented in the README.
NOTES
  ok "release published"
fi

say "Done"
printf '  repo     https://github.com/%s\n' "$REPO"
printf '  release  https://github.com/%s/releases/tag/%s\n' "$REPO" "$TAG"
printf '  actions  https://github.com/%s/actions\n' "$REPO"
cat <<'NEXT'

Next: wait for CI to finish on Python 3.9, 3.11, 3.13 and 3.14. Once it is green,
add this line under the first heading in README.md and commit:

  [![CI](https://github.com/davidpluharik-wq/oaslint/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/davidpluharik-wq/oaslint/actions/workflows/ci.yml)

Only add the badge if the run passed; a red badge is worse than no badge.
NEXT
