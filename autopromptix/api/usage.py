"""Tokens, cost, prices of the models and budgets."""

from flask import abort, jsonify, request

from ..core import storage, usage
from ..core.budgets import PERIODS, UNITS, describe
from ..core.usage_advice import suggest
from ..core.usage_report import render_usage
from ..core.values import check_known
from .analysis import download
from .common import api, body, integer, needs, record

MAX_DAYS = 3650
_PRICE = ("model", "input_price", "output_price", "cached_input_price", "cache_write_price")
_CHANGES = ("amount", "warn_at", "unknown_usage")


# Usage ----------------------------------------------------------------------


@api.get("/usage")
def get_usage():
    """Tokens and cost, in total and by day, model, function and purpose."""
    return jsonify(usage.statistics(integer("days", 30, MAX_DAYS), request.args.get("function_id")))


@api.get("/usage/calls")
def usage_calls():
    """The newest calls, each with its tokens and cost.

    What a function asked in one call is one entry.
    """
    days, limit = integer("days", 30, MAX_DAYS), integer("limit", 100, 500)
    return jsonify(usage.calls(days, request.args.get("function_id"), limit))


@api.get("/usage/suggestions")
def usage_suggestions():
    """How to use fewer tokens or to answer faster, from the newest run of each function."""
    return jsonify({"suggestions": suggest(storage, request.args.get("function_id"))})


@api.get("/usage/report")
def usage_report():
    """The usage and the suggestions as a file."""
    format = request.args.get("format", "html")
    function_id = request.args.get("function_id")
    statistics = usage.statistics(integer("days", 30, MAX_DAYS), function_id)
    text = render_usage(statistics, suggest(storage, function_id), format)
    return download(text, "autopromptix-usage", format)


# Prices ---------------------------------------------------------------------


@api.get("/usage/prices")
def list_prices():
    """US dollars for a million tokens of each model."""
    prices = sorted(usage.prices().values(), key=lambda price: price["model"])
    return jsonify({"prices": [{name: price[name] for name in _PRICE} for price in prices]})


@api.post("/usage/prices")
@needs("admin")
def set_price():
    """Set or replace the price of a model, in US dollars for a million tokens.

    It also applies to usage from before.
    """
    data = body()
    check_known(data, _PRICE, "field")
    price = usage.set_price(*(data.get(name) for name in _PRICE))
    record("price.set", price["model"])
    return jsonify({name: price[name] for name in _PRICE}), 201


@api.delete("/usage/prices/<path:model>")
@needs("admin")
def delete_price(model):
    if not usage.remove_price(model):
        abort(404, f"{model} has no price")
    record("price.deleted", model)
    return jsonify({"message": "Price deleted"})


# Budgets --------------------------------------------------------------------


@api.get("/budgets")
def list_budgets():
    """All budgets, with what is used of those for the day and the month."""
    return jsonify(
        {"budgets": usage.budgets.status(), "periods": PERIODS, "units": UNITS}
    )


def _status(budget_id: int):
    return next(entry for entry in usage.budgets.status() if entry["id"] == budget_id)


@api.post("/budgets")
@needs("admin")
def add_budget():
    """Limit the tokens or the US dollars per run, day or month.

    One that covers "calls" is for ordinary calls. It only sends alerts.
    """
    data = body()
    check_known(data, (*_CHANGES, "unit", "period", "function_id", "covers"), "field")
    budget = usage.budgets.add(data.pop("amount", None), **data)
    record("budget.added", str(budget["id"]), describe(budget))
    return jsonify(_status(budget["id"])), 201


@api.patch("/budgets/<int:budget_id>")
@needs("admin")
def change_budget(budget_id):
    """Change the amount, the warning threshold or what happens when usage is unknown."""
    data = body()
    check_known(data, _CHANGES, "field")
    budget = usage.budgets.change(budget_id, **data)
    if budget is None:
        abort(404, "Budget not found")
    record("budget.changed", str(budget_id), describe(budget))
    return jsonify(_status(budget_id))


@api.delete("/budgets/<int:budget_id>")
@needs("admin")
def delete_budget(budget_id):
    if not usage.budgets.remove(budget_id):
        abort(404, "Budget not found")
    record("budget.deleted", str(budget_id))
    return jsonify({"message": "Budget deleted"})
