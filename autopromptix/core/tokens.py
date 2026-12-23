"""Adding up tokens and working out what they cost.

A *row* describes one or more LLM calls: ``model``, ``purpose``, ``status`` and the
numbers in COUNTED. Rows of the same kind can be added. Whatever a provider did
not say is marked as unknown and never taken for 0.
"""

import math
import threading
from typing import Any, Iterable, Optional

from .values import is_number

Row = dict[str, Any]

# What can be added up. ``calls`` counts requests, of which one can have several rows when more
# than one model worked on it. ``unknown`` counts rows whose tokens the provider did not report,
# ``timed`` the calls in ``duration`` (seconds).
COUNTED = (
    "calls", "unknown", "timed", "duration",
    # All of the input, also what the provider had in its prompt cache or wrote to it.
    "input_tokens", "output_tokens", "cached_tokens", "cache_write_tokens",
)  # fmt: skip

# The reply came from AutoPromptix's own cache: these tokens were saved, not spent.
CACHED = "cached"
FAILED = "error"

# US dollars for a million tokens.
PRICES = ("input_price", "output_price", "cached_input_price", "cache_write_price")
_PER = 1_000_000


def check_price(values: dict[str, Any]) -> dict[str, Optional[float]]:
    """The prices of a model from user input. Raises ValueError."""
    price: dict[str, Optional[float]] = {}
    for name in PRICES:
        value = values.get(name)
        if value is None and name not in ("input_price", "output_price"):
            price[name] = None
            continue
        if not is_number(value) or not math.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be a number of at least 0, for a million tokens")
        price[name] = float(value)
    return price


def cost_of(row: Row, price: Optional[Row]) -> Optional[float]:
    """US dollars for the tokens of ``row``, or None when that cannot be known."""
    if price is None:
        return None if row["input_tokens"] or row["output_tokens"] else 0.0
    cached, written = row["cached_tokens"], row["cache_write_tokens"]
    if written and price["cache_write_price"] is None:
        return None  # It costs more than other input. The normal price would be too low.
    # Without a price of its own, cached input counts in full: too much rather than too little.
    cached_price = price["cached_input_price"]
    cached_price = price["input_price"] if cached_price is None else cached_price
    return (
        max(row["input_tokens"] - cached - written, 0) * price["input_price"]
        + cached * cached_price
        + written * (price["cache_write_price"] or 0)
        + row["output_tokens"] * price["output_price"]
    ) / _PER


def add_costs(rows: Iterable[Row], prices: dict[str, Row]) -> tuple[Optional[float], bool]:
    """What is known of the cost of ``rows``, and whether that is all of it.

    None: there is something to pay, but not a single amount is known.
    """
    total, missing = 0.0, False
    for row in rows:
        price = prices.get(row["model"])
        cost = cost_of(row, price)
        free = price is not None and not price["input_price"] and not price["output_price"]
        if cost is None or (row["unknown"] and not free):
            missing = True
        total += cost or 0
    return (None if missing and not total else total), not missing


def _known(rows: list[Row], name: str) -> Optional[int]:
    total = sum(row[name] for row in rows)
    return None if not total and any(row["unknown"] for row in rows) else total


def summarize(rows: Iterable[Row], prices: dict[str, Row]) -> dict[str, Any]:
    """The totals of ``rows`` as reports and the API show them.

    Tokens are None if no call told them. ``cost`` is None if it is unknown and too low
    if ``cost_complete`` is False.
    """
    rows = list(rows)
    spent = [row for row in rows if row["status"] != CACHED]
    saved = [row for row in rows if row["status"] == CACHED]
    timed = sum(row["timed"] for row in spent)
    cost, complete = add_costs(spent, prices)
    tokens = {name: _known(spent, name) for name in ("input_tokens", "output_tokens")}
    return {
        "calls": sum(row["calls"] for row in spent),
        "failed_calls": sum(row["calls"] for row in spent if row["status"] == FAILED),
        "unknown_calls": sum(row["unknown"] for row in spent),
        **tokens,
        "tokens": None
        if None in tokens.values() and not any(tokens.values())
        else sum(value or 0 for value in tokens.values()),
        "cost": cost,
        "cost_complete": complete,
        "average_seconds": sum(row["duration"] for row in spent) / timed if timed else None,
        "saved_calls": sum(row["calls"] for row in saved),
        "saved_tokens": sum(row["input_tokens"] + row["output_tokens"] for row in saved),
        "saved_cost": add_costs(saved, prices)[0],
    }


def group(rows: Iterable[Row], name: str, prices: dict[str, Row]) -> list[dict[str, Any]]:
    """A summary for every value that the rows have for ``name``, the most tokens first."""
    groups: dict[Any, list[Row]] = {}
    for row in rows:
        groups.setdefault(row[name], []).append(row)
    found = [{name: value, **summarize(some, prices)} for value, some in groups.items()]
    return sorted(found, key=lambda entry: (-(entry["tokens"] or 0), str(entry[name])))


class Ledger:
    """What one piece of work has used so far. Several threads may write to it."""

    def __init__(self, id: str = "", limits: Iterable[Row] = ()):
        self.id = id
        # Budgets that hold for this work only, besides those in the database.
        self.limits = list(limits)
        # Alerts that were sent about it.
        self.announced: set[tuple] = set()
        # Whether the mock provider answered, which uses no tokens.
        self.mocked = False
        # Whether the function tells its usage itself, with report_usage(), and its last model.
        self.self_reported = False
        self.reported_model: Optional[str] = None
        self._rows: dict[tuple, Row] = {}
        self._lock = threading.Lock()

    def add(self, row: Row):
        key = (row["model"], row["purpose"], row["status"])
        with self._lock:
            total = self._rows.setdefault(
                key, {**dict(zip(("model", "purpose", "status"), key)), **dict.fromkeys(COUNTED, 0)}
            )
            for name in COUNTED:
                total[name] += row[name] or 0

    def rows(self) -> list[Row]:
        with self._lock:
            return [dict(row) for row in self._rows.values()]

    def announce(self, *alert: Any) -> bool:
        """Whether ``alert`` is new. It is not the next time."""
        with self._lock:
            new = alert not in self.announced
            self.announced.add(alert)
            return new

    def needed(self, prices: dict[str, Row]) -> dict[str, Any]:
        """Tokens and cost of the work as if nothing came from the cache.

        That makes versions comparable. None where it is unknown, also without any call.
        """
        rows = self.rows()
        if not rows or any(row["unknown"] for row in rows):
            return {"input_tokens": None, "output_tokens": None, "cost": None}
        cost, complete = add_costs(rows, prices)
        return {
            "input_tokens": sum(row["input_tokens"] for row in rows),
            "output_tokens": sum(row["output_tokens"] for row in rows),
            "cost": cost if complete else None,
        }

    def summary(self, prices: dict[str, Row]) -> dict[str, Any]:
        rows = self.rows()
        return {
            **summarize(rows, prices),
            "by_purpose": group(rows, "purpose", prices),
            "by_model": group(rows, "model", prices),
        }


# For people -----------------------------------------------------------------


def format_money(amount: float) -> str:
    if 0 < amount < 0.0001:
        return "<$0.0001"
    return f"${amount:,.4f}" if 0 < amount < 0.1 else f"${amount:,.2f}"


def format_cost(summary: dict[str, Any]) -> str:
    if summary["cost"] is None:
        return "cost unknown"
    return ("" if summary["cost_complete"] else "at least ") + format_money(summary["cost"])


def format_tokens(tokens: Optional[int]) -> str:
    return "unknown" if tokens is None else f"{tokens:,}"
