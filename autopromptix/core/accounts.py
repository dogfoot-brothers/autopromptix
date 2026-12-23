"""Users, roles, sessions and API tokens.

Login is off until the first user exists, so a local installation needs none.
``AUTOPROMPTIX_AUTH=required`` keeps a server closed even before that.
"""

import hashlib
import re
import secrets
import threading
from datetime import timedelta
from functools import cache
from typing import Any, Optional

from werkzeug.security import check_password_hash, generate_password_hash

from .. import config
from .backends import DuplicateError
from .storage import StorageManager, timestamp

# From the least to the most powerful. Each can do what the ones before it can.
ROLES = ("viewer", "member", "admin")
SESSION_LIFETIME = timedelta(days=30)
MIN_PASSWORD_LENGTH = 10


@cache
def _nobody() -> str:
    """Compared with when a user does not exist, so that the answer takes as long."""
    return generate_password_hash(secrets.token_hex())


def _hash(token: str) -> str:
    # Tokens are long and random, so unlike passwords they need no slow hash.
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def _hash_password(password: Any) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must have at least {MIN_PASSWORD_LENGTH} characters")
    return generate_password_hash(password)


def _check_role(role: Any):
    if role not in ROLES:
        raise ValueError(f"role must be one of: {', '.join(ROLES)}")


def _public(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "username": user["username"], "role": user["role"], "created": user["timestamp"],
    }  # fmt: skip


class UnknownUserError(ValueError):
    """There is no user with this name."""


class Accounts:
    """Everything about who may use this installation."""

    def __init__(self, storage: StorageManager):
        self._storage = storage
        # Keeps two requests from removing the last two administrators together.
        self._lock = threading.Lock()

    def login_required(self) -> bool:
        """Whether requests need a login: once there is a user, or if it is configured."""
        return config.auth_required() or self._storage.backend.count("users") > 0

    # Users -----------------------------------------------------------------

    def list_users(self) -> list[dict[str, Any]]:
        """All users by name, with their role and since when they exist."""
        return sorted(map(_public, self._storage.get_users()), key=lambda u: u["username"])

    def add_user(self, username: Any, password: Any, role: Any = "member") -> dict[str, Any]:
        """Add a user. The first one has to be an admin and turns the login on."""
        if not isinstance(username, str) or not re.fullmatch(r"[\w.@+-]{1,64}", username):
            raise ValueError("The user name may have up to 64 letters, digits and . _ @ + -")
        _check_role(role)
        with self._lock:
            if role != "admin" and not self._storage.get_users():
                raise ValueError("The first user must be an admin")
            try:
                self._storage.add_user(username, _hash_password(password), role)
            except DuplicateError as error:
                raise DuplicateError(f"The user {username} already exists") from error
        return _public(self._storage.get_user(username))

    def _require(self, username: str) -> dict[str, Any]:
        user = self._storage.get_user(username)
        if user is None:
            raise UnknownUserError(f"No such user: {username}")
        return user

    def _keep_an_admin(self, user: dict[str, Any]):
        admins = [u for u in self._storage.get_users() if u["role"] == "admin"]
        if user["role"] == "admin" and len(admins) == 1:
            # Without users, login would turn itself off.
            raise ValueError("The last admin must stay an admin")

    def set_role(self, username: str, role: Any):
        """Change what a user may do. The last admin has to stay one."""
        _check_role(role)
        with self._lock:
            user = self._require(username)
            if role != "admin":
                self._keep_an_admin(user)
            self._storage.update_user(username, role=role)

    def set_password(self, username: str, password: Any):
        """Change the password and end the user's sessions. API tokens stay valid."""
        self._require(username)
        self._storage.update_user(username, password_hash=_hash_password(password))
        self._storage.delete_tokens(username=username, kind="session")

    def remove_user(self, username: str):
        """Delete a user with all sessions and tokens. The last admin has to stay."""
        with self._lock:
            self._keep_an_admin(self._require(username))
            self._storage.delete_user(username)

    # Sessions and tokens ---------------------------------------------------

    def check_password(self, username: Any, password: Any) -> bool:
        """Whether the name and the password belong together."""
        if not isinstance(username, str) or not isinstance(password, str):
            return False
        user = self._storage.get_user(username)
        return check_password_hash(user["password_hash"] if user else _nobody(), password)

    def create_session(self, username: str) -> str:
        """The secret of a new session, which ends after SESSION_LIFETIME."""
        for row in self._storage.get_tokens(username=username, kind="session"):
            if self._expired(row):
                self._storage.delete_tokens(id=row["id"])
        return self._create_token(username, "session", "")

    def create_api_token(self, username: str, name: Any) -> str:
        """The secret of a new token for scripts. It is not stored and cannot be shown again."""
        self._require(username)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("The token needs a name")
        return self._create_token(username, "api", name.strip())

    def _create_token(self, username: str, kind: str, name: str) -> str:
        token = f"apx_{secrets.token_urlsafe(32)}"
        self._storage.add_token(_hash(token), username, kind, name)
        return token

    def list_api_tokens(self, username: str) -> list[dict[str, Any]]:
        """The user's API tokens, without their secrets."""
        rows = self._storage.get_tokens(username=username, kind="api")
        return [{"id": r["id"], "name": r["name"], "created": r["timestamp"]} for r in rows]

    def delete_api_token(self, username: str, token_id: int) -> bool:
        """Delete one of the user's API tokens. Returns False if there is none with this id."""
        return bool(self._storage.delete_tokens(username=username, kind="api", id=token_id))

    def end_session(self, token: str):
        """Log out: the session's secret is worth nothing afterwards."""
        self._storage.delete_tokens(token_hash=_hash(token), kind="session")

    def authenticate(self, token: Optional[str]) -> Optional[dict[str, Any]]:
        """The user that a session or an API token belongs to."""
        if not token:
            return None
        rows = self._storage.get_tokens(token_hash=_hash(token))
        if not rows or self._expired(rows[0]):
            return None
        user = self._storage.get_user(rows[0]["username"])
        return _public(user) if user else None

    @staticmethod
    def _expired(row: dict[str, Any]) -> bool:
        return row["kind"] == "session" and row["timestamp"] < timestamp(SESSION_LIFETIME)


def allows(role: str, needed: str) -> bool:
    """Whether a user with ``role`` may do what takes ``needed``."""
    return ROLES.index(role) >= ROLES.index(needed)
