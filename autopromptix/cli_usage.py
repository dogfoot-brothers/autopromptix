"""The commands ``autopromptix usage`` and ``autopromptix budget``."""

import argparse
from pathlib import Path

from .core import storage, usage
from .core.budgets import CALLS, COVERS, PERIODS, TESTS, UNITS, describe, format_amount
from .core.period_report import MAX_DAYS
from .core.tokens import format_cost, format_money, format_tokens
from .core.usage_advice import suggest
from .core.usage_report import FORMATS, headline, name_of, render_usage
from .core.values import to_json

# Exit code when a budget ended the work or is used up.
OVER_BUDGET = 3
_GROUPS = {
    "model": ("by_model", "model"), "function": ("by_function", "function_id"),
    "purpose": ("by_purpose", "purpose"), "day": ("by_day", "day"),
}  # fmt: skip


def show_usage(args) -> int:
    if not 1 <= args.days <= MAX_DAYS:
        raise ValueError(f"--days must be between 1 and {MAX_DAYS}")
    statistics = usage.statistics(args.days, args.function)
    suggestions = suggest(storage, args.function)
    if args.output:
        path = Path(args.output)
        text = render_usage(statistics, suggestions, path.suffix.lstrip(".").lower())
        path.parent.mkdir(parents=True, exist_ok=True)
        # newline="": CSV brings its own line endings.
        with path.open("w", encoding="utf-8", newline="") as file:
            file.write(text)
        return 0
    calls = usage.calls(args.days, args.function) if args.by == "call" else None
    if args.json:
        found = {**statistics, "suggestions": suggestions}
        if calls:
            found |= {"by_call": calls["calls"], "more_calls": calls["more"]}
        print(to_json(found, indent=2))
        return 0
    print("\n".join(headline(statistics)))
    if calls:
        _print_calls(calls)
    else:
        group, column = _GROUPS[args.by]
        for entry in statistics[group]:
            print(
                f"  {name_of(entry, column)}: {format_tokens(entry['tokens'])} tokens, "
                f"{entry['calls']} calls, {format_cost(entry)}"
            )
    for suggestion in suggestions:
        print(f"Suggestion for {suggestion['function_id']}: {suggestion['message']}")
    return 0


def _print_calls(found):
    for call in found["calls"]:
        print(
            f"  {call['timestamp']}  {name_of(call, 'function_id')} ({call['purpose']}): "
            f"{format_tokens(call['tokens'])} tokens, LLM calls: {call['calls']}, "
            f"{format_cost(call)}"
        )
    if found["more"]:
        print(f"  Only the newest {len(found['calls'])} calls are shown.")


def show_prices(args) -> int:
    prices = usage.prices()
    for model in sorted(prices):
        price = prices[model]
        extra = "".join(
            f", {label} {format_money(price[name])}"
            for name, label in (
                ("cached_input_price", "cached input"), ("cache_write_price", "cache write"),
            )
            if price[name] is not None
        )  # fmt: skip
        print(
            f"{model}: input {format_money(price['input_price'])}, "
            f"output {format_money(price['output_price'])}{extra} for a million tokens"
        )
    if not prices:
        print("No prices yet. Add one: autopromptix price MODEL --input 1.5 --output 6")
    return 0


def set_price(args) -> int:
    if args.remove:
        if not usage.remove_price(args.model):
            raise ValueError(f"{args.model} has no price")
        print(f"Removed the price of {args.model}")
        return 0
    if args.input is None or args.output is None:
        raise ValueError("Give the price of a million tokens with --input and --output")
    usage.set_price(args.model, args.input, args.output, args.cached_input, args.cache_write)
    print(f"Saved the price of {args.model}")
    return 0


def list_budgets(args) -> int:
    budgets = usage.budgets.status()
    for budget in budgets:
        used = ""
        if budget["spent"] is not None:
            used = f"  used: {format_amount(budget['spent'], budget['unit'])}"
            used += " or more, some usage is unknown" if budget["unknown"] else ""
        label = "" if budget["state"] in ("ok", "unknown") else f"  {budget['state'].upper()}"
        print(f"{budget['id']}  {budget['description']}{used}{label}")
    if not budgets:
        print("No budgets yet. Add one: autopromptix budget add 100000 --per day")
    return 0


def check_budgets(args) -> int:
    """Exit code 3 if a budget for the day or the month does not allow any more calls."""
    budgets = [b for b in usage.budgets.status() if b["covers"] != CALLS]  # Those stop nothing.
    closed = [b for b in budgets if b["state"] in ("exceeded", "unknown")]
    for budget in closed:
        why = "is used up" if budget["state"] == "exceeded" else "cannot be kept: usage is unknown"
        print(f"The budget of {budget['description']} {why}")
    if not closed:
        print("Every budget has something left")
    return OVER_BUDGET if closed else 0


def add_budget(args) -> int:
    budget = usage.budgets.add(
        args.amount,
        unit=args.unit,
        period=args.per,
        function_id=args.function,
        warn_at=args.warn_at,
        unknown_usage="allow" if args.allow_unknown else "stop",
        covers=args.covers,
    )
    print(f"Added budget {budget['id']}: {describe(budget)}")
    return 0


def change_budget(args) -> int:
    given = {"amount": args.amount, "warn_at": args.warn_at, "unknown_usage": args.unknown}
    budget = usage.budgets.change(args.id, **{k: v for k, v in given.items() if v is not None})
    if budget is None:
        raise ValueError(f"There is no budget {args.id}")
    print(f"Changed budget {args.id}: {describe(budget)}")
    return 0


def remove_budget(args) -> int:
    if not usage.budgets.remove(args.id):
        raise ValueError(f"There is no budget {args.id}")
    print(f"Removed budget {args.id}")
    return 0


def add_limits(parser: argparse.ArgumentParser):
    """Options of a command that may use only so much."""
    parser.add_argument(
        "--max-tokens", type=int, metavar="N", help="stop when this command used N tokens"
    )
    parser.add_argument(
        "--max-cost", type=float, metavar="USD", help="stop when this command cost USD dollars"
    )


def add_commands(commands):
    p = commands.add_parser("usage", help="show the tokens and the cost of LLM calls")
    p.set_defaults(run=show_usage)
    p.add_argument("--days", type=int, default=30, help="default: %(default)s")
    p.add_argument("--function", help="only this function (full id)")
    p.add_argument("--by", choices=[*_GROUPS, "call"], default="model")
    p.add_argument("--json", action="store_true")
    p.add_argument("--output", metavar="FILE", help=f"write a report: {', '.join(FORMATS)}")

    p = commands.add_parser("prices", help="show the prices of models")
    p.set_defaults(run=show_prices)

    p = commands.add_parser("price", help="set what a model costs, in US dollars")
    p.add_argument("model", help="the name you use, such as in OPENAI_MODEL")
    p.add_argument("--input", type=float, metavar="USD", help="for a million input tokens")
    p.add_argument("--output", type=float, metavar="USD", help="for a million output tokens")
    p.add_argument("--cached-input", type=float, metavar="USD", help="read from the prompt cache")
    p.add_argument("--cache-write", type=float, metavar="USD", help="written to the prompt cache")
    p.add_argument("--remove", action="store_true")
    p.set_defaults(run=set_price)

    budgets = commands.add_parser("budget", help="limit the tokens or the cost of testing")
    actions = budgets.add_subparsers(dest="action", required=True)
    p = actions.add_parser("list", help="show all budgets and what is used of them")
    p.set_defaults(run=list_budgets)
    p = actions.add_parser("check", help="exit code 3 if one is used up for today or this month")
    p.set_defaults(run=check_budgets)

    p = actions.add_parser("add", help="add a budget")
    p.add_argument("amount", type=float)
    p.add_argument("--unit", choices=UNITS, default="tokens", help="cost is in US dollars")
    p.add_argument("--per", choices=PERIODS, default="run", help="default: %(default)s")
    p.add_argument("--for", dest="covers", choices=COVERS, default=TESTS,
                   help="calls: the ordinary calls of your functions. Only warns")  # fmt: skip
    p.add_argument("--function", default="", help="only this function (full id)")
    p.add_argument("--warn-at", type=float, default=0.8, metavar="SHARE", help="default: 0.8")
    p.add_argument(
        "--allow-unknown",
        action="store_true",
        help="go on when tokens or prices are unknown; they then count as nothing",
    )
    p.set_defaults(run=add_budget)

    p = actions.add_parser("change", help="change a budget")
    p.add_argument("id", type=int)
    p.add_argument("--amount", type=float)
    p.add_argument("--warn-at", type=float, metavar="SHARE")
    p.add_argument("--unknown", choices=["stop", "allow"], help="when usage is unknown")
    p.set_defaults(run=change_budget)

    p = actions.add_parser("remove", help="remove a budget")
    p.add_argument("id", type=int)
    p.set_defaults(run=remove_budget)
