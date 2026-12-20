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

## 🔮 Future API Evolution

### Versioning Strategy
- URL path versioning: `/api/v2/`
- Backward compatibility for at least 2 versions
- Deprecation notices in response headers
- Migration guides for breaking changes

### Planned Enhancements
- **GraphQL Endpoint**: Flexible data querying
- **Batch Operations**: Multiple operations in single request
- **Webhooks**: Event notifications to external systems
- **OpenAPI Specification**: Machine-readable API description
