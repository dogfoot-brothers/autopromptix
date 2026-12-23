"""The recorded usage as a file: HTML and Markdown to read, CSV and JSON for tools."""

import csv
import html
import io
from typing import Any

from .reports import _STYLE, _cell, _table
from .tokens import format_cost, format_tokens
from .values import to_json

# Grouping in the statistics -> heading.
GROUPS = {
    "by_model": ("model", "Model"),
    "by_function": ("function_id", "Function"),
    "by_purpose": ("purpose", "Purpose"),
    "by_day": ("day", "Day (UTC)"),
}
_COLUMNS = (
    "calls", "failed_calls", "unknown_calls", "input_tokens", "output_tokens", "tokens", "cost",
    "cost_complete", "average_seconds", "saved_calls", "saved_tokens", "saved_cost",
)  # fmt: skip


def name_of(entry: dict[str, Any], column: str) -> str:
    return entry[column] or ("no function" if column == "function_id" else "unnamed")


def headline(statistics: dict[str, Any]) -> list[str]:
    """The totals in a few sentences."""
    totals = statistics["totals"]
    lines = [
        f"{statistics['since']} to {statistics['until']} (UTC): {format_tokens(totals['tokens'])} "
        f"tokens in {totals['calls']} LLM calls, {format_cost(totals)}."
    ]
    if totals["unknown_calls"]:
        lines.append(f"{totals['unknown_calls']} calls did not tell their tokens.")
    if totals["saved_calls"]:
        lines.append(
            f"The cache answered {totals['saved_calls']} more and saved "
            f"{totals['saved_tokens']:,} tokens."
        )
    if statistics["models_without_price"]:
        lines.append(f"Without a price: {', '.join(statistics['models_without_price'])}.")
    return lines


def tables(statistics: dict[str, Any]) -> list[tuple[str, list[str], list[list[str]]]]:
    """Title, head and rows of every table."""
    found = []
    for group, (column, title) in GROUPS.items():
        rows = []
        for entry in statistics[group]:
            seconds = entry["average_seconds"]
            rows.append(
                [
                    name_of(entry, column), f"{entry['calls']:,}",
                    format_tokens(entry["input_tokens"]), format_tokens(entry["output_tokens"]),
                    format_cost(entry), "" if seconds is None else f"{seconds:.1f} s",
                    f"{entry['saved_tokens']:,}",
                ]
            )  # fmt: skip
        head = [title, "Calls", "Input", "Output", "Cost", "Average time", "Saved by the cache"]
        found.append((title, head, rows))
    return found


def _markdown(statistics: dict[str, Any], suggestions: list[dict[str, Any]]) -> str:
    lines = ["# Token usage and cost", ""]
    lines += [text for line in headline(statistics) for text in (_cell(line, 2000), "")]
    for title, head, rows in tables(statistics):
        lines += [f"## {title}", "", f"| {' | '.join(head)} |", f"|{'---|' * len(head)}"]
        lines += [f"| {' | '.join(map(_cell, row))} |" for row in rows]
        lines.append("")
    if suggestions:
        lines += ["## Suggestions", ""]
        lines += [f"- {_cell(s['function_id'])}: {_cell(s['message'], 2000)}" for s in suggestions]
    return "\n".join(lines).rstrip() + "\n"


def _html(statistics: dict[str, Any], suggestions: list[dict[str, Any]]) -> str:
    parts = [f"<p>{html.escape(line)}</p>" for line in headline(statistics)]
    for title, head, rows in tables(statistics):
        parts.append(f"<section><h2>{title}</h2>{_table(head, rows)}</section>")
    if suggestions:
        items = "".join(
            f"<li>{html.escape(s['function_id'])}: {html.escape(s['message'])}</li>"
            for s in suggestions
        )
        parts.append(f"<section><h2>Suggestions</h2><ul>{items}</ul></section>")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Token usage and cost</title><style>{_STYLE}</style></head><body>"
        f"<h1>Token usage and cost</h1>{''.join(parts)}</body></html>\n"
    )


def _csv(statistics: dict[str, Any], suggestions: list[dict[str, Any]]) -> str:
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow(["group", "name", *_COLUMNS])
    for group, (column, _) in GROUPS.items():
        for entry in statistics[group]:
            name = name_of(entry, column)
            # A spreadsheet would run these as formulas.
            name = f"'{name}" if name.startswith(("=", "+", "-", "@", "\t", "\r")) else name
            row = [entry[c] for c in _COLUMNS]
            writer.writerow([group.removeprefix("by_"), name, *row])
    return file.getvalue()


def _json(statistics: dict[str, Any], suggestions: list[dict[str, Any]]) -> str:
    return to_json({**statistics, "suggestions": suggestions}, indent=2) + "\n"


FORMATS = {"html": _html, "md": _markdown, "csv": _csv, "json": _json}


def render_usage(
    statistics: dict[str, Any], suggestions: list[dict[str, Any]], format: str
) -> str:
    """The result of ``Usage.statistics()`` and ``suggest()`` in one of FORMATS."""
    if format not in FORMATS:
        raise ValueError(f"Unknown report format '{format}'. Choose one of: {', '.join(FORMATS)}")
    return FORMATS[format](statistics, suggestions)
