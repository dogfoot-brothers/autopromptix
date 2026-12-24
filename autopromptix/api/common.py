"""What all API endpoints share: the blueprint, reading requests, access control."""

import json
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Optional

from flask import Blueprint, abort, current_app, g, make_response, request

from ..core import accounts, get_provider, storage
from ..core.accounts import allows

API_VERSION = 1
SESSION_COOKIE = "autopromptix_session"

api = Blueprint("api", __name__)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def describe_provider() -> dict[str, Any]:
    provider = get_provider()
    return {"provider": provider.name, "is_mock": provider.is_mock}


def plain(value: Any) -> Any:
    """Make metadata and outputs safe for JSON."""
    return json.loads(json.dumps(value, default=lambda v: getattr(v, "__name__", str(v))))


def body(required: bool = True) -> dict[str, Any]:
    """The JSON body.

    Only ``application/json`` is accepted. A foreign website cannot send that
    without the browser asking this server first, which it refuses.
    """
    if not request.is_json:
        abort(415, "Send the request with Content-Type: application/json")
    data = request.get_json()
    if not isinstance(data, dict) or (required and not data):
        abort(400, "The request body must be a JSON object")
    return data


def integer(name: str, default: int, maximum: int) -> int:
    raw = request.args.get(name, default)
    try:
        value = int(raw)
    except ValueError:
        abort(400, f"{name} must be a whole number")
    if not 1 <= value <= maximum:
        abort(400, f"{name} must be between 1 and {maximum}")
    return value


# Access ---------------------------------------------------------------------


def request_token() -> Optional[str]:
    """The API token or the browser's session, whichever came with the request."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer":
        return token.strip()
    return request.cookies.get(SESSION_COOKIE)


def needs(role: str):
    """Set who may call an endpoint: a role, or ``anyone`` even without login.

    Without it, reading takes a viewer and everything else a member.
    """

    def mark(view):
        view.needed_role = role
        return view

    return mark


def needed_role(view, method: str) -> str:
    reading = method in ("GET", "HEAD", "OPTIONS")
    return getattr(view, "needed_role", None) or ("viewer" if reading else "member")


def username() -> Optional[str]:
    """Who sent the request. None without login."""
    return g.user["username"] if g.get("user") else None


@api.before_request
def _check_access():
    g.user = accounts.authenticate(request_token())
    # A browser asks with OPTIONS, without the login, whether it may send the request.
    if request.method == "OPTIONS" or not accounts.login_required():
        return
    needed = needed_role(current_app.view_functions[request.endpoint], request.method)
    if needed == "anyone":
        return
    if g.user is None:
        abort(401, "Log in, or send an API token as 'Authorization: Bearer <token>'")
    if not allows(g.user["role"], needed):
        abort(403, f"This needs the role {needed}. You are a {g.user['role']}.")


def record(action: str, target: str, detail: str = ""):
    """Add a line to the activity log of the team."""
    storage.log_activity(username(), action, target, detail)


# Versions -------------------------------------------------------------------


@api.after_request
def _add_version(response):
    response.headers["API-Version"] = str(API_VERSION)
    return response


def deprecated(since: datetime, successor: str):
    """Announce in the response headers (RFC 9745) that an endpoint has a successor.

    ``successor`` is its path below the API's address, with the same parameters.
    """

    def decorate(view):
        @wraps(view)
        def wrapper(**arguments):
            response = make_response(view(**arguments))
            response.headers["Deprecation"] = f"@{int(since.timestamp())}"
            link = f"/api/v{API_VERSION}{successor.format(**arguments)}"
            response.headers["Link"] = f'<{link}>; rel="successor-version"'
            return response

        wrapper.deprecated = True
        return wrapper

    return decorate
