"""For other programs: webhooks, several operations in one request, GraphQL and OpenAPI."""

from flask import abort, current_app, jsonify, request
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Response

from ..core import storage, webhooks
from ..core.webhooks import EVENTS
from .common import API_VERSION, api, body, needs, record

MAX_OPERATIONS = 50


# Webhooks -------------------------------------------------------------------


@api.get("/webhooks")
@needs("admin")
def list_webhooks():
    hooks = [{k: v for k, v in hook.items() if k != "secret"} for hook in storage.get_webhooks()]
    return jsonify({"webhooks": hooks, "events": EVENTS})


@api.post("/webhooks")
@needs("admin")
def add_webhook():
    """Register a receiver. The answer holds the secret that signs the requests, only this once."""
    data = body()
    hook = webhooks.add(data.get("url"), data.get("events"))
    record("webhook.added", str(hook["id"]))
    return jsonify(hook), 201


@api.post("/webhooks/<int:webhook_id>/test")
@needs("admin")
def test_webhook(webhook_id):
    """Send a ping now and report what the receiver answered."""
    body(required=False)
    hook = next((hook for hook in storage.get_webhooks() if hook["id"] == webhook_id), None)
    if hook is None:
        abort(404, "Webhook not found")
    return jsonify({"status": webhooks.ping(hook)})


@api.delete("/webhooks/<int:webhook_id>")
@needs("admin")
def delete_webhook(webhook_id):
    if not storage.delete_webhook(webhook_id):
        abort(404, "Webhook not found")
    record("webhook.deleted", str(webhook_id))
    return jsonify({"message": "Webhook deleted"})


# Batch ----------------------------------------------------------------------


@api.post("/batch")
@needs("viewer")
def batch():
    """Run several API operations in order.

    Each has the rights of the caller and its own status. One that fails does not
    stop the others, and nothing is undone.
    """
    operations = body().get("operations")
    if not isinstance(operations, list) or not 1 <= len(operations) <= MAX_OPERATIONS:
        abort(400, f"operations must be a list of 1 to {MAX_OPERATIONS} operations")
    for number, operation in enumerate(operations, 1):
        path = operation.get("path") if isinstance(operation, dict) else None
        if not isinstance(path, str) or not path.startswith("/"):
            abort(400, f"Operation {number} needs a path such as /functions")
        if _real_path(path).startswith(("/batch", "/auth/")):
            abort(400, f"Operation {number}: {path} cannot be part of a batch")
        if operation.get("method", "GET") not in ("GET", "POST", "PATCH", "DELETE"):
            abort(400, f"Operation {number}: method must be GET, POST, PATCH or DELETE")
    return jsonify({"results": [_perform(operation) for operation in operations]})


def _real_path(path: str) -> str:
    """The path as the routes see it, so that /%62atch is recognized as /batch."""
    builder = EnvironBuilder(f"/api/v{API_VERSION}{path}")
    try:
        return builder.get_environ()["PATH_INFO"].removeprefix(f"/api/v{API_VERSION}")
    finally:
        builder.close()


def _perform(operation: dict) -> dict:
    """Send an operation through the whole application, as if it came on its own."""
    headers = {
        name: request.headers[name]
        for name in ("Host", "Authorization", "Cookie")
        if name in request.headers
    }
    method = operation.get("method", "GET")
    builder = EnvironBuilder(
        f"/api/v{API_VERSION}{operation['path']}",
        method=method,
        headers=headers,
        json=operation.get("body", {}) if method in ("POST", "PATCH") else None,
        environ_base={"REMOTE_ADDR": request.remote_addr},
    )
    try:
        response = Response.from_app(current_app.wsgi_app, builder.get_environ(), buffered=True)
    finally:
        builder.close()
    content = response.get_json() if response.is_json else response.get_data(as_text=True)
    return {"status": response.status_code, "body": content}


# GraphQL and OpenAPI --------------------------------------------------------


@api.post("/graphql")
@needs("viewer")
def graphql():
    """Read any selection of the data with one GraphQL query. It cannot change anything."""
    try:
        from .graphql_schema import execute
    except ImportError:
        abort(501, 'GraphQL needs: pip install "autopromptix[graphql]"')
    data = body()
    query, variables = data.get("query"), data.get("variables")
    if not isinstance(query, str):
        abort(400, "query is required")
    if variables is not None and not isinstance(variables, dict):
        abort(400, "variables must be an object")
    result = execute(query, variables, data.get("operationName"))
    return jsonify(result), 200 if "data" in result else 400


@api.get("/openapi.json")
@needs("anyone")
def openapi():
    """This description."""
    from .openapi import describe

    return jsonify(describe(current_app))
