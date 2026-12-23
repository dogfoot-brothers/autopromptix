"""Optional cache of LLM replies, in memory or in Redis.

It is off by default: a cached reply hides that a model answers the same
question differently each time. It saves money when the same tests run often.
"""

import hashlib
import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Optional

from .. import config
from .values import to_json

logger = logging.getLogger(__name__)


class MemoryCache:
    """Keeps the most recently used replies of this process."""

    def __init__(self, max_entries: int = 1000):
        self._entries: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._max_entries = max_entries
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[str]:
        with self._lock:
            expires, value = self._entries.get(key, (0.0, None))
            if value is None or expires < time.monotonic():
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return value

    def set(self, key: str, value: str, seconds: int):
        with self._lock:
            self._entries[key] = (time.monotonic() + seconds, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)


class RedisCache:
    """Shares replies between processes. A Redis failure only costs the saving."""

    def __init__(self, url: str):
        try:
            import redis
        except ImportError as error:
            raise ImportError("The Redis cache needs: pip install redis") from error
        self._errors = redis.RedisError
        self._client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2)

    def get(self, key: str) -> Optional[str]:
        try:
            return self._client.get(f"autopromptix:{key}")
        except self._errors as error:
            logger.warning("The cache cannot be read: %s", error)
            return None

    def set(self, key: str, value: str, seconds: int):
        try:
            self._client.set(f"autopromptix:{key}", value, ex=seconds)
        except self._errors as error:
            logger.warning("The cache cannot be written: %s", error)


_caches: dict[str, Any] = {}


def get_cache() -> Any:
    """The configured cache, or None when caching is off."""
    url = config.cache_url()
    if not url:
        return None
    if url not in _caches:
        if url == "memory":
            _caches[url] = MemoryCache()
        elif url.startswith(("redis://", "rediss://")):
            _caches[url] = RedisCache(url)
        else:
            raise ValueError("AUTOPROMPTIX_CACHE must be 'memory' or a redis:// address")
    return _caches[url]


def reset_cache():
    """Forget the caches of this process. Replies in Redis stay there."""
    _caches.clear()


def cache_key(*parts: Any) -> str:
    return hashlib.sha256(to_json(parts).encode("utf-8", "replace")).hexdigest()
