"""Limits for the tokens or the money that testing may use, and that calls should use.

A budget holds for one run, a day or a month (UTC), for everything or one function.
It is checked before every LLM call that AutoPromptix makes for a test, a judge, an
improvement or an optimization. Ordinary calls of decorated functions are neither
counted nor stopped: a budget for testing must not break an application.

A budget that covers ``calls`` is for those. It only sends alerts, from the server
that watches the calls, and never stops anything.
"""

import logging
import math
from typing import Any, Callable, Iterable, Optional

from .storage import StorageManager, timestamp
from .tokens import CACHED, Ledger, Row, add_costs, format_money
from .values import is_number

logger = logging.getLogger(__name__)

PERIODS = ("run", "day", "month")
UNITS = ("tokens", "cost")
# What to do when the use of tokens or their price is unknown.
UNKNOWN = ("stop", "allow")
DEFAULT_WARN_AT = 0.8
# What a budget is for: testing, or the ordinary calls of an application.
TESTS, CALLS = COVERS = ("tests", "calls")

# Purpose of calls that have nothing to do with testing.
ORDINARY = "call"

Alert = Callable[[str, str, dict[str, Any]], None]


class BudgetExceeded(RuntimeError):
    """A budget does not allow another LLM call."""


def new_budget(
    amount: Any,
    unit: Any = "tokens",
    period: Any = "run",
    function_id: Any = "",
    warn_at: Any = DEFAULT_WARN_AT,
    unknown_usage: Any = "stop",
    covers: Any = TESTS,
) -> dict[str, Any]:
    """The columns of a budget from user input. Raises ValueError."""
    for name, value, known in (
        ("unit", unit, UNITS),
        ("period", period, PERIODS),
        ("unknown_usage", unknown_usage, UNKNOWN),
        ("covers", covers, COVERS),
    ):
        if value not in known:
            raise ValueError(f"{name} must be one of: {', '.join(known)}")
    if not is_number(amount) or not math.isfinite(amount) or amount <= 0:
        raise ValueError("amount must be a number greater than 0")
    if not is_number(warn_at) or not 0 < warn_at <= 1:
        raise ValueError("warn_at must be greater than 0 and at most 1")
    if function_id is not None and not isinstance(function_id, str):
        raise ValueError("function_id must be a string")
    if covers == CALLS and period == "run":
        raise ValueError("A budget for ordinary calls holds for a day or a month, not for a run")
    return {
        "amount": float(amount),
        "unit": unit,
        "period": period,
        "function_id": function_id or "",
        "warn_at": float(warn_at),
        # Nothing is stopped for ordinary calls, so it does not matter there.
        "unknown_usage": "allow" if covers == CALLS else unknown_usage,
        "covers": covers,
    }


def is_for_calls(budget: Row) -> bool:
    # Budgets from before there was a choice have no value. They are for testing.
    return budget.get("covers") == CALLS


def format_amount(amount: float, unit: str) -> str:
    return format_money(amount) if unit == "cost" else f"{amount:,.0f} tokens"


def describe(budget: Row) -> str:
    """For example "$5.00 per month for all functions"."""
    if budget["period"] == "limit":  # See Usage.limit.
        return f"{format_amount(budget['amount'], budget['unit'])} set for this work"
    whom = budget["function_id"] or "all functions"
    if is_for_calls(budget):
        whom = f"ordinary calls of {whom}"
    return f"{format_amount(budget['amount'], budget['unit'])} per {budget['period']} for {whom}"


def _period_start(period: str) -> str:
    """The first moment of the current day or month, as timestamps are stored."""
    today = timestamp()[:10]
    return f"{today if period == 'day' else today[:7] + '-01'} 00:00:00"


class Budgets:
    """Manages the budgets in the storage and checks work against them."""

    def __init__(self, storage: StorageManager):
        self._storage = storage
        self._callbacks: list[Alert] = []

    def add_alert_callback(self, callback: Alert):
        """Call ``callback(event, text, data)`` when a budget is nearly or completely used up.

        The events are ``budget.warning`` and ``budget.exceeded``. Each comes once per
        budget and period.
        """
        self._callbacks.append(callback)

    # Managing --------------------------------------------------------------

    def add(self, amount: Any, **settings: Any) -> dict[str, Any]:
        """Add a budget, see :func:`new_budget` for the settings."""
        return self._storage.add_budget(**new_budget(amount, **settings))

    def get(self, budget_id: int) -> Optional[dict[str, Any]]:
        return next((b for b in self._storage.get_budgets() if b["id"] == budget_id), None)

    def change(self, budget_id: int, **changes: Any) -> Optional[dict[str, Any]]:
        """Change the amount, ``warn_at`` or ``unknown_usage``. Alerts can then come again."""
        budget = self.get(budget_id)
        if budget is None:
            return None
        names = ("amount", "unit", "period", "function_id", "warn_at", "unknown_usage")
        old = {**{name: budget[name] for name in names}, "covers": budget.get("covers") or TESTS}
        values = new_budget(**{**old, **changes})
        alerts = {"warned_for": "", "exceeded_for": ""}
        self._storage.update_budget(budget_id, {}, {**values, **alerts})
        return self.get(budget_id)

    def remove(self, budget_id: int) -> bool:
        return bool(self._storage.delete_budget(budget_id))

    def status(self) -> list[dict[str, Any]]:
        """All budgets, oldest first, with what has been used of them in the current period.

        Budgets per run have no ``spent``: every run starts anew.
        """
        prices = self._storage.get_prices()
        found = []
        for budget in reversed(self._storage.get_budgets()):
            entry = {k: v for k, v in budget.items() if k not in ("warned_for", "exceeded_for")}
            entry["covers"] = CALLS if is_for_calls(budget) else TESTS
            entry.update(description=describe(budget), spent=None, unknown=False, state="ok")
            if budget["period"] != "run":
                spent, unknown = self._spent(budget, self._recorded(budget), prices)
                entry.update(spent=spent, unknown=unknown)
                if spent >= budget["amount"]:
                    entry["state"] = "exceeded"
                elif unknown and budget["unknown_usage"] == "stop":
                    entry["state"] = "unknown"
                elif spent >= budget["amount"] * budget["warn_at"]:
                    entry["state"] = "warning"
            found.append(entry)
        return found

    def status_of_calls(self, function_id: Optional[str] = None) -> list[dict[str, Any]]:
        """The status of the budgets for ordinary calls, of one function or of all."""
        return [
            b for b in self.status()
            if is_for_calls(b) and (not function_id or b["function_id"] in ("", function_id))
        ]  # fmt: skip

    # Checking --------------------------------------------------------------

    def _recorded(self, budget: Row) -> list[Row]:
        """The usage in the budget's day or month, by everybody who shares the database."""
        return self._storage.get_usage(
            ("model", "purpose", "status"), _period_start(budget["period"]), budget["function_id"]
        )

    @staticmethod
    def _spent(budget: Row, rows: Iterable[Row], prices: dict[str, Row]) -> tuple[float, bool]:
        """How much of the budget is used, and whether there is more that cannot be counted."""
        for_calls = is_for_calls(budget)
        rows = [
            r for r in rows
            if r["status"] != CACHED and (r["purpose"] == ORDINARY) == for_calls
        ]  # fmt: skip
        if budget["unit"] == "cost":
            cost, complete = add_costs(rows, prices)
            return cost or 0.0, not complete
        spent = sum(row["input_tokens"] + row["output_tokens"] for row in rows)
        return spent, any(row["unknown"] for row in rows)

    def _applicable(self, function_id: Optional[str], ledgers: Iterable[Ledger]):
        """Every budget that holds for some work, with its usage. ``ledgers`` start with the run's.

        The ledger is None if the usage comes from the database.
        """
        ledgers = list(ledgers)
        for ledger in ledgers:
            for limit in ledger.limits:
                yield limit, ledger.rows(), ledger
        for budget in self._storage.get_budgets():
            if budget["function_id"] not in ("", function_id) or is_for_calls(budget):
                continue
            if budget["period"] != "run":
                yield budget, self._recorded(budget), None
            elif ledgers:
                yield budget, ledgers[0].rows(), ledgers[0]

    def check(self, function_id: Optional[str], ledgers: Iterable[Ledger], model: Optional[str]):
        """Raise BudgetExceeded if a budget does not allow a call of ``model``."""
        prices: Optional[dict[str, Row]] = None
        for budget, rows, ledger in self._applicable(function_id, ledgers):
            prices = self._storage.get_prices() if prices is None else prices
            spent, unknown = self._spent(budget, rows, prices)
            name = f"The budget of {describe(budget)}"
            if spent >= budget["amount"]:
                self._alert(budget, spent, ledger)
                used = format_amount(spent, budget["unit"])
                raise BudgetExceeded(f"{name} is used up ({used}).")
            if budget["unknown_usage"] == "allow":
                continue
            if budget["unit"] == "cost" and model not in prices:
                raise BudgetExceeded(
                    f"{name} cannot be kept: the model {model or '(unnamed)'} has no price. Set "
                    "one with 'autopromptix price', or let the budget allow unknown usage."
                )
            if unknown:
                what = "price or tokens" if budget["unit"] == "cost" else "tokens"
                raise BudgetExceeded(
                    f"{name} cannot be kept: the {what} of earlier calls are unknown. Let the "
                    "budget allow unknown usage to go on."
                )

    def spent_more(self, function_id: Optional[str], ledgers: Iterable[Ledger]):
        """Send the alerts that are due after a call. Never raises."""
        try:
            prices: Optional[dict[str, Row]] = None
            for budget, rows, ledger in self._applicable(function_id, ledgers):
                prices = self._storage.get_prices() if prices is None else prices
                spent, _ = self._spent(budget, rows, prices)
                if spent >= budget["amount"] * budget["warn_at"]:
                    self._alert(budget, spent, ledger)
        except Exception:
            logger.exception("The budgets could not be checked")

    def check_calls(self):
        """Send the alerts that are due for ordinary calls. Whoever watches them calls this."""
        budgets = [b for b in self._storage.get_budgets() if is_for_calls(b)]
        prices = self._storage.get_prices() if budgets else {}
        for budget in budgets:
            spent, _ = self._spent(budget, self._recorded(budget), prices)
            if spent >= budget["amount"] * budget["warn_at"]:
                self._alert(budget, spent, None)

    def _alert(self, budget: Row, spent: float, ledger: Optional[Ledger]):
        exceeded = spent >= budget["amount"]
        column = "exceeded_for" if exceeded else "warned_for"
        if ledger is not None:
            new = ledger.announce(column, budget.get("id"), describe(budget))
        else:
            # Whoever changes the row first sends the alert, also among several servers.
            key = _period_start(budget["period"])[: 10 if budget["period"] == "day" else 7]
            old = budget[column]
            new = old != key and bool(
                self._storage.update_budget(budget["id"], {column: old}, {column: key})
            )
        if not new:
            return
        name, used = f"budget of {describe(budget)}", format_amount(spent, budget["unit"])
        text = f"The {name} is used up: {used}."
        if not exceeded:
            text = f"{spent / budget['amount']:.0%} of the {name} is used: {used}."
        elif is_for_calls(budget):
            text += " The calls go on."
        data = {
            "budget_id": budget.get("id"),
            "function_id": budget["function_id"] or None,
            "covers": CALLS if is_for_calls(budget) else TESTS,
            "period": budget["period"],
            "unit": budget["unit"],
            "amount": budget["amount"],
            "spent": spent,
            "run_id": ledger.id if ledger else None,
        }
        for callback in self._callbacks:
            try:
                callback("budget.exceeded" if exceeded else "budget.warning", text, data)
            except Exception:
                logger.exception("A budget callback failed")

    def remarks(
        self, function_id: Optional[str], ledger: Ledger, outer: Iterable[Ledger], stopped: bool
    ):
        """What a run's report has to say about budgets that could not count everything."""
        prices = self._storage.get_prices()
        held = [
            (budget, self._spent(budget, ledger.rows(), prices)[1])
            for budget, *_ in self._applicable(function_id, [ledger, *outer])
        ]
        if held and not (ledger.rows() or ledger.mocked or stopped):
            yield (
                "No LLM call was seen in this run, so no budget could limit it. Calls are counted "
                "when they go through ask_llm() or are reported with report_usage()."
            )
        for budget, unknown in held:
            if unknown and budget["unknown_usage"] == "allow":
                yield (
                    f"The budget of {describe(budget)} counts too little: the tokens or the price "
                    "of some calls are unknown."
                )
