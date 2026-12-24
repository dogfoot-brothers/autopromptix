"""Login, users, API tokens, comments and the activity log."""

import threading
import time

from flask import abort, g, jsonify, request

from ..core import accounts, storage, webhooks
from ..core.accounts import SESSION_LIFETIME
from .common import (
    SESSION_COOKIE,
    api,
    body,
    integer,
    needs,
    record,
    request_token,
    username,
)

MAX_COMMENT_LENGTH = 10_000


class _Attempts:
    """Slows down guessing: a few logins per name and address in some minutes."""

    LIMIT, SECONDS = 10, 15 * 60

    def __init__(self):
        self._times: dict[tuple, list[float]] = {}
        self._lock = threading.Lock()

    def add(self, key: tuple) -> bool:
        """Count an attempt. False: there were too many."""
        now = time.monotonic()
        with self._lock:
            recent = {
                k: [t for t in times if t > now - self.SECONDS] for k, times in self._times.items()
            }
            self._times = {k: times for k, times in recent.items() if times}
            times = self._times.setdefault(key, [])
            if len(times) >= self.LIMIT:
                return False
            times.append(now)
            return True

    def clear(self, key: tuple):
        with self._lock:
            self._times.pop(key, None)


attempts = _Attempts()


# Login ----------------------------------------------------------------------


@api.get("/auth/me")
@needs("anyone")
def who_am_i():
    return jsonify({"login_required": accounts.login_required(), "user": g.user})


@api.post("/auth/login")
@needs("anyone")
def login():
    data = body()
    name, password = data.get("username"), data.get("password")
    key = (request.remote_addr, str(name))
    if not attempts.add(key):
        abort(429, "Too many attempts. Try again in 15 minutes.")
    if not accounts.check_password(name, password):
        abort(401, "The user name or the password is wrong")
    attempts.clear(key)
    token = accounts.create_session(name)
    response = jsonify({"login_required": True, "user": accounts.authenticate(token)})
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_LIFETIME,
        httponly=True,
        samesite="Strict",
        # Behind a proxy that ends TLS, only its header tells.
        secure=request.is_secure or request.headers.get("X-Forwarded-Proto") == "https",
    )
    return response


@api.post("/auth/logout")
@needs("anyone")
def logout():
    body(required=False)
    token = request_token()
    if token:
        accounts.end_session(token)
    response = jsonify({"message": "Logged out"})
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="Strict")
    return response


def _require_user() -> str:
    """The caller's name, for endpoints that make no sense without login."""
    name = username()
    if name is None:
        abort(
            403,
            "This server has no login yet. Add the first user on the server with: "
            "autopromptix user add NAME --role admin",
        )
    return name


@api.post("/auth/password")
@needs("viewer")
def change_password():
    name, data = _require_user(), body()
    if not accounts.check_password(name, data.get("current_password")):
        abort(403, "The current password is wrong")
    accounts.set_password(name, data.get("new_password"))
    return jsonify({"message": "Password changed. Log in again."})


@api.get("/auth/tokens")
def list_tokens():
    return jsonify({"tokens": accounts.list_api_tokens(_require_user())})


@api.post("/auth/tokens")
@needs("viewer")
def create_token():
    name = _require_user()
    token = accounts.create_api_token(name, body().get("name"))
    # The newest one is first.
    return jsonify({**accounts.list_api_tokens(name)[0], "token": token}), 201


@api.delete("/auth/tokens/<int:token_id>")
@needs("viewer")
def delete_token(token_id):
    if not accounts.delete_api_token(_require_user(), token_id):
        abort(404, "Token not found")
    return jsonify({"message": "Token deleted"})


# Users ----------------------------------------------------------------------


@api.get("/users")
@needs("admin")
def list_users():
    _require_user()
    return jsonify({"users": accounts.list_users()})


@api.post("/users")
@needs("admin")
def add_user():
    _require_user()
    data = body()
    user = accounts.add_user(
        data.get("username"), data.get("password"), data.get("role") or "member"
    )
    record("user.added", user["username"], user["role"])
    return jsonify(user), 201


@api.patch("/users/<name>")
@needs("admin")
def change_user(name):
    _require_user()
    data = body()
    unknown = set(data) - {"role", "password"}
    if unknown:
        abort(400, f"Unknown setting: {', '.join(sorted(unknown))}")
    if "role" in data:
        accounts.set_role(name, data["role"])
        record("user.changed", name, data["role"])
    if "password" in data:
        accounts.set_password(name, data["password"])
        record("user.changed", name, "password")
    return jsonify({"message": "User changed"})


@api.delete("/users/<name>")
@needs("admin")
def remove_user(name):
    _require_user()
    accounts.remove_user(name)
    record("user.removed", name)
    return jsonify({"message": "User removed"})


# Working together -----------------------------------------------------------


@api.get("/runs/<run_id>/comments")
def list_comments(run_id):
    return jsonify({"comments": storage.get_comments(run_id)})


@api.post("/runs/<run_id>/comments")
def add_comment(run_id):
    if storage.get_run(run_id) is None:
        abort(404, "Test run not found")
    text = body().get("text")
    if not isinstance(text, str) or not text.strip():
        abort(400, "text is required")
    if len(text) > MAX_COMMENT_LENGTH:
        abort(400, f"A comment may have at most {MAX_COMMENT_LENGTH} characters")
    storage.add_comment(run_id, username(), text.strip())
    record("comment.added", run_id)
    author = username() or "Somebody"
    webhooks.send("comment.added", f"{author} commented on a test run", {"run_id": run_id})
    return jsonify({"comments": storage.get_comments(run_id)}), 201


@api.get("/activity")
def list_activity():
    return jsonify({"activity": storage.get_activity(integer("limit", 50, 500))})
