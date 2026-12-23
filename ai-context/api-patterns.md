# API Patterns: AutoPromptix Web Interface

The endpoints, fields and events are described in [docs/API.md](../docs/API.md).

## Conventions
- URLs use kebab-case and plural nouns: `/api/test-pools`, `/api/functions/{function_id}`.
- Responses are plain JSON objects without a wrapper. Errors are `{"error": "explanation"}` with a
  matching status code.
- Invalid input raises `ValueError` in the core. The API turns it into a 400 with the same message,
  so write these messages for the user. Unexpected errors become a 500 without details.
- Only `GET /api/results` has pages: `?page=1&limit=20`, answered with `pagination`.
- `POST` accepts only `application/json`. A foreign website cannot send that without the browser's
  CORS check.
- Long work is either a request that waits (running a test) or a Socket.IO stream (optimizing).

## Versions
- `/api/v1` is fixed. `/api` is the same as the current version.
- An incompatible change needs `/api/v2`. The version before it stays for at least one more.
- `@deprecated(since, successor)` in `api/common.py` announces the end of an endpoint in the headers.

## Adding an endpoint
- Register it on the blueprint `api`. By default reading takes a viewer and everything else a member;
  `@needs("admin")` or `@needs("anyone")` changes that.
- Describe its body in `BODIES` and its query parameters in `QUERIES` of `api/openapi.py`. A test
  fails if one is missing.
- `record()` what a team wants to see in the activity log.
