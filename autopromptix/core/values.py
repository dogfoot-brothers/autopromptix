"""Small helpers for checking and serializing values."""

import json
from typing import Any, Iterable, Optional


def to_json(value: Any, indent: Optional[int] = None) -> str:
    """JSON with readable non-ASCII text. Values JSON does not know become strings."""
    return json.dumps(value, default=str, ensure_ascii=False, indent=indent)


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
