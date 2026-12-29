"""Records the tokens of every LLM call: who asked which model, for what and how long it took.

:func:`ask_llm` measures its calls by itself. Providers tell the tokens with
:func:`report_usage`. A function that uses an SDK directly can call it too.
"""

import logging
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any, Awaitable, Callable, Iterator, Optional

from .budgets import DEFAULT_WARN_AT, ORDINARY, BudgetExceeded, Budgets, new_budget
from .storage import StorageManager, timestamp
from .tokens import CACHED, COUNTED, FAILED, Ledger, check_price, group, summarize

logger = logging.getLogger(__name__)

# What calls are for: an ordinary call, the function under test, the judge or another scorer,
# writing better prompts for a function, optimizing a single prompt, writing or sorting cases, and
# explaining failed cases.
PURPOSES = (ORDINARY, "function", "judge", "improver", "optimizer", "test_data", "analysis")

# How many LLM calls are read at most to list the calls that made them.
MAX_REQUESTS = 5000

_TOKENS = ("input_tokens", "output_tokens", "cached_tokens", "cache_write_tokens")


@dataclass(frozen=True)
class Scope:
    """On whose behalf LLM calls are made right now."""

    purpose: str = ORDINARY
    function_id: Optional[str] = None
    run_id: Optional[str] = None
    prompt_version: Optional[str] = None
    test_name: Optional[str] = None
    # The call of a function that is running, or the scoring of its answer.
    call_id: Optional[str] = None
    # Count along with the storage. The first is the run's.
    ledgers: tuple[Ledger, ...] = ()
    # Where to record. None: in the shared storage.
    usage: Optional["Usage"] = None
    # Why budgets refused calls. The function under test may have swallowed the error.
    refusals: list[str] = field(default_factory=list)


_scope: ContextVar[Optional[Scope]] = ContextVar("autopromptix_usage_scope", default=None)
# What the provider reported about the call of ask_llm() that is running.
_reported: ContextVar[Optional[list[dict[str, Any]]]] = ContextVar(
    "autopromptix_reported_usage", default=None
)


def current_scope() -> Scope:
    return _scope.get() or Scope()


@contextmanager
def working(scope: Scope):
    """Make LLM calls inside the ``with`` block on behalf of ``scope``."""
    token = _scope.set(scope)
    try:
        yield scope
    finally:
        _scope.reset(token)


def working_as(purpose: str, function_id: Optional[str] = None):
    """The same work as now with another purpose, for example of the judge in a test run."""
    scope = current_scope()
    function_id = scope.function_id or function_id
    call_id = scope.call_id if purpose == scope.purpose else None
    return working(replace(scope, purpose=purpose, function_id=function_id, call_id=call_id))


def calling(function_id: str, call_id: str):
    """An ordinary call of a decorated function. One that another one makes belongs to that."""
    scope = current_scope()
    if scope.function_id:
        return working(scope)
    return working(replace(scope, function_id=function_id, call_id=call_id))


def active_usage() -> "Usage":
    """Where calls are recorded right now."""
    from . import usage

    return current_scope().usage or usage


def _count(value: Any) -> Optional[int]:
    """A number of tokens as it is, anything else as unknown."""
    valid = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return value if valid else None


def report_usage(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    *,
    model: Optional[str] = None,
    provider: Optional[str] = None,
    cached_tokens: Optional[int] = None,
    cache_write_tokens: Optional[int] = None,
    duration: Optional[float] = None,
):
    """Tell how many tokens an LLM call used. None means unknown.

    A provider calls it in ``ask()``, more than once if several models worked on the
    request; the last one gave the answer. A function that uses an SDK without
    ask_llm() calls it after each request, with the ``model``.

    Args:
        input_tokens: All of the input, including the next two.
        cached_tokens: Input that the provider read from its prompt cache.
        cache_write_tokens: Input that the provider wrote to its prompt cache.
        duration: Seconds. ask_llm() measures it.
    """
    used = {
        "model": model,
        "provider": provider,
        "input_tokens": _count(input_tokens),
        "output_tokens": _count(output_tokens),
        "cached_tokens": _count(cached_tokens),
        "cache_write_tokens": _count(cache_write_tokens),
    }
    reported = _reported.get()
    if reported is not None:
        reported.append(used)
        return
    for ledger in current_scope().ledgers:
        ledger.self_reported, ledger.reported_model = True, model
    active_usage().record([used], duration=duration)


async def measure(
    provider: Any, ask: Callable[[], Awaitable[str]]
) -> tuple[str, list[dict[str, Any]]]:
    """Get a provider's answer and record what it used. Returns both.

    Raises BudgetExceeded instead if a budget does not allow the call.
    """
    scope = current_scope()
    usage = active_usage()
    model = getattr(provider, "model", None)
    if provider.is_mock:
        for ledger in scope.ledgers:
            ledger.mocked = True
        return await ask(), []
    usage.check(model)

    reported: list[dict[str, Any]] = []
    token = _reported.set(reported)
    started = time.perf_counter()
    status = FAILED
    try:
        reply = await ask()
        status = "ok"
    finally:
        _reported.reset(token)
        used = [
            {**attempt, "model": attempt["model"] or model, "provider": provider.name}
            for attempt in reported or [_unreported(model)]
        ]
        usage.record(used, status, time.perf_counter() - started)
    return reply, used


def record_saved(provider: Any, used: list[dict[str, Any]]):
    """Record that a reply came from the cache. ``used`` is what it had used before."""
    if provider.is_mock:
        return
    used = used or [{**_unreported(getattr(provider, "model", None)), "provider": provider.name}]
    active_usage().record(used, CACHED)


def _unreported(model: Optional[str]) -> dict[str, Any]:
    return {**dict.fromkeys(_TOKENS), "model": model}


class Usage:
    """The recorded usage, the prices of the models and the budgets."""

    def __init__(self, storage: StorageManager):
        self._storage = storage
        self.budgets = Budgets(storage)

    # Recording -------------------------------------------------------------

    def record(
        self, attempts: list[dict[str, Any]], status: str = "ok", duration: Optional[float] = None
    ):
        """Record one call, of which each model that worked on it has an entry in ``attempts``.

        A storage problem must not break the function that made the call.
        """
        scope = current_scope()
        call_id = scope.call_id or uuid.uuid4().hex
        for number, attempt in enumerate(attempts, 1):
            last = number == len(attempts)
            missing = attempt["input_tokens"] is None or attempt["output_tokens"] is None
            row = {
                "run_id": scope.run_id,
                "function_id": scope.function_id,
                "prompt_version": scope.prompt_version,
                "test_name": scope.test_name,
                "call_id": call_id,
                "purpose": scope.purpose,
                "provider": attempt["provider"],
                "model": attempt["model"],
                "status": status,
                "calls": int(last),
                # Providers do not charge for a request that failed without an answer.
                "unknown": int(missing and status != FAILED),
                "timed": int(last and duration is not None and status == "ok"),
                "duration": duration if last and status == "ok" else None,
                **{name: attempt[name] for name in _TOKENS},
            }
            for ledger in scope.ledgers:
                ledger.add(row)
            try:
                self._storage.add_usage(row)
            except Exception as error:
                logger.warning("The tokens of a call could not be recorded: %s", error)
        if status != CACHED and scope.purpose != ORDINARY:
            self.budgets.spent_more(scope.function_id, scope.ledgers)

    def check(self, model: Optional[str]):
        """Raise BudgetExceeded if a budget does not allow another call of ``model`` now."""
        scope = current_scope()
        if scope.purpose == ORDINARY:
            return
        try:
            self.budgets.check(scope.function_id, scope.ledgers, model)
        except BudgetExceeded as error:
            scope.refusals.append(str(error))
            raise

    @contextmanager
    def limit(
        self, max_tokens: Optional[int] = None, max_cost: Optional[float] = None
    ) -> Iterator[Ledger]:
        """A budget for everything that is tested inside the ``with`` block, together.

        ``max_cost`` is in US dollars. The result counts what is used.
        """
        limits = [
            {**new_budget(amount, unit, warn_at=DEFAULT_WARN_AT), "period": "limit"}
            for unit, amount in (("tokens", max_tokens), ("cost", max_cost))
            if amount is not None
        ]
        ledger = Ledger(limits=limits)
        scope = current_scope()
        with working(replace(scope, ledgers=(*scope.ledgers, ledger))):
            yield ledger

    # Prices ----------------------------------------------------------------

    def prices(self) -> dict[str, dict[str, Any]]:
        return self._storage.get_prices()

    def set_price(
        self,
        model: Any,
        input_price: Any,
        output_price: Any,
        cached_input_price: Any = None,
        cache_write_price: Any = None,
    ) -> dict[str, Any]:
        """Set what a model costs, in US dollars for a million tokens.

        It also applies to usage from before.
        """
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model is required")
        price = check_price(
            {
                "input_price": input_price,
                "output_price": output_price,
                "cached_input_price": cached_input_price,
                "cache_write_price": cache_write_price,
            }
        )
        self._storage.set_price(model.strip(), price)
        return self.prices()[model.strip()]

    def remove_price(self, model: str) -> bool:
        return bool(self._storage.delete_price(model))

    # Statistics ------------------------------------------------------------

    def statistics(self, days: int = 30, function_id: Optional[str] = None) -> dict[str, Any]:
        """Tokens and cost of the last ``days`` days, today included, in UTC.

        ``by_day`` leaves out days without calls.
        """
        since, until = _period(days)
        names = ("day", "model", "function_id", "purpose")
        rows = self._storage.get_usage((*names, "status"), f"{since} 00:00:00", function_id)
        prices = self.prices()
        found = {
            "since": since,
            "until": until,
            "function_id": function_id or None,
            "totals": summarize(rows, prices),
            **{f"by_{name.removesuffix('_id')}": group(rows, name, prices) for name in names},
            # Used, but without a price, so that the cost is not complete.
            "models_without_price": sorted(
                {row["model"] for row in rows if row["model"] and row["model"] not in prices}
            ),
        }
        found["by_day"].sort(key=lambda entry: entry["day"])
        return found

    def calls(
        self, days: int = 30, function_id: Optional[str] = None, limit: int = 100
    ) -> dict[str, Any]:
        """The newest ``calls`` of the last ``days`` days, each with its tokens and cost.

        All that a function asked in one call is one entry, also in a test run, where scoring its
        answer is another one. Other work, such as improving prompts, has an entry for each LLM
        call. ``more``: there are others.
        """
        since, _ = _period(days)
        rows = self._storage.get_requests(function_id, MAX_REQUESTS)
        by_call: dict[Any, list[dict[str, Any]]] = {}
        for row in rows:
            by_call.setdefault(row["call_id"] or row["id"], []).append(row)
        more = len(rows) == MAX_REQUESTS
        if more:  # The rest of this one may be missing.
            del by_call[rows[-1]["call_id"] or rows[-1]["id"]]
        # The time of the newest request is about when the call ended.
        found = [some for some in by_call.values() if some[0]["timestamp"] >= f"{since} 00:00:00"]
        prices = self.prices()
        return {
            "calls": [_call(some, prices) for some in found[:limit]],
            "more": len(found) > limit or (more and len(found) == len(by_call)),
        }


def _period(days: int) -> tuple[str, str]:
    """The first and the last of ``days`` days, today included, in UTC."""
    today = date.fromisoformat(timestamp()[:10])
    return (today - timedelta(days=days - 1)).isoformat(), today.isoformat()


def _call(rows: list[dict[str, Any]], prices: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One entry of :meth:`Usage.calls`. ``rows`` come newest first."""
    numbers = [{**row, **{name: row[name] or 0 for name in COUNTED}} for row in rows]
    asked = [row for row in numbers if row["status"] != CACHED]
    # Failed requests and those of report_usage() have no time, so the sum would be too low.
    timed = sum(row["timed"] for row in asked) == sum(row["calls"] for row in asked)
    return {
        "id": str(rows[0]["call_id"] or rows[0]["id"]),
        **{name: rows[0][name] for name in ("timestamp", "function_id", "purpose", "run_id")},
        "models": sorted({row["model"] for row in rows if row["model"]}),
        **summarize(numbers, prices),
        "seconds": sum(row["duration"] for row in asked) if asked and timed else None,
    }
