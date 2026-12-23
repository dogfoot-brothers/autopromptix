"""Environment-based configuration.

Every value is read when it is needed, so tests and applications can change the
environment after import.
"""

import os

from dotenv import find_dotenv, load_dotenv

# Look for .env from the directory the user runs in, not from the install path.
load_dotenv(find_dotenv(usecwd=True))


def storage_dir() -> str:
    return os.getenv("AUTOPROMPTIX_STORAGE_DIR") or "autopromptix_data"


def database_url() -> str:
    """``postgresql://`` or ``mongodb://`` address. Empty: SQLite in the storage folder."""
    return os.getenv("AUTOPROMPTIX_DATABASE_URL") or ""


def auth_required() -> bool:
    """Whether to refuse everybody as long as there are no users."""
    return os.getenv("AUTOPROMPTIX_AUTH") == "required"


def pools_dir() -> str:
    return os.getenv("AUTOPROMPTIX_POOLS_DIR") or "test_data_pools"


def host() -> str:
    return os.getenv("AUTOPROMPTIX_HOST") or "127.0.0.1"


def api_port() -> int:
    return int(os.getenv("AUTOPROMPTIX_API_PORT") or 8000)


def dashboard_port() -> int:
    return int(os.getenv("AUTOPROMPTIX_DASHBOARD_PORT") or 8001)


def _names(variable: str) -> list[str]:
    return [name.strip() for name in (os.getenv(variable) or "").split(",") if name.strip()]


def plugins() -> list[str]:
    """Plugins to load besides the installed ones, as ``module:function``."""
    return _names("AUTOPROMPTIX_PLUGINS")


def cache_url() -> str:
    """Where LLM replies are cached: ``memory``, ``redis://...`` or nowhere."""
    return os.getenv("AUTOPROMPTIX_CACHE") or ""


def cache_seconds() -> int:
    return int(os.getenv("AUTOPROMPTIX_CACHE_SECONDS") or 24 * 60 * 60)


def monitor_seconds() -> float:
    """How often a server looks for new calls of decorated functions. 0: never."""
    raw = os.getenv("AUTOPROMPTIX_MONITOR_SECONDS")
    return max(0.0, float(raw)) if raw else 2.0


def allowed_hosts() -> list[str]:
    """Names, besides localhost and IP addresses, under which the server may be reached."""
    return [name.lower() for name in _names("AUTOPROMPTIX_ALLOWED_HOSTS")]


def cors_origins() -> list[str]:
    """Origins besides the server's own that may call the API from a browser."""
    raw = os.getenv("AUTOPROMPTIX_CORS_ORIGINS")
    if raw is None:
        # The Vite development server.
        return ["http://localhost:3000", "http://127.0.0.1:3000"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]
