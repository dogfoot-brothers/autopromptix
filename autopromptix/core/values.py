"""Small helpers for checking and serializing values."""

import json
import math
from dataclasses import fields, is_dataclass
from typing import Any, Callable, Iterable, Optional


def to_json(
    value: Any, indent: Optional[int] = None, default: Callable[[Any], Any] = str
) -> str:
    """JSON with readable non-ASCII text. Values JSON does not know become strings."""
    return json.dumps(value, default=default, ensure_ascii=False, indent=indent)


def is_json(value: Any) -> bool:
    """Whether ``value`` comes back from JSON as it was, apart from tuples, which become lists."""
    try:
        return _is_json(value)
    except RecursionError:  # Nested too deeply to tell.
        return False


def _is_json(value: Any) -> bool:
    if value is None or isinstance(value, (str, int)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(isinstance(k, str) and _is_json(v) for k, v in value.items())
    # A named tuple loses its names.
    if isinstance(value, (list, tuple)) and not hasattr(value, "_fields"):
        return all(map(_is_json, value))
    return False


def to_plain(value: Any) -> Any:
    """A copy made only of values that JSON can store, whatever ``value`` holds."""
    try:
        return _plain(value)
    except RecursionError:  # It contains itself.
        return _describe(value)


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, str):
        # Half of a surrogate pair cannot be written as UTF-8.
        return value.encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, dict):
        return {_plain(k if isinstance(k, str) else _describe(k)): _plain(v)
                for k, v in value.items()}  # fmt: skip
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name, None)) for f in fields(value)}
    return _describe(value)


def _describe(value: Any) -> str:
    try:
        return _plain(str(value))
    except Exception:
        return f"<{type(value).__name__}>"


def to_text(value: Any) -> Optional[str]:
    """Text form of an input or output: strings as they are, the rest as JSON."""
    return value if value is None or isinstance(value, str) else to_json(value)


def is_number(value: Any) -> bool:
    """Whether ``value`` is a number. Python counts True and False as numbers; this does not."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_known(names: Iterable[Any], known: Iterable[str], what: str):
    """Raise ValueError if ``names`` holds anything that is not in ``known``."""
    unknown = set(names) - set(known)
    if unknown:
        raise ValueError(f"Unknown {what}: {', '.join(sorted(map(str, unknown)))}")
