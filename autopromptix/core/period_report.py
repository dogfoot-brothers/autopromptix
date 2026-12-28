"""One report about a period: scores, changed prompts, failures, calls and cost of every function.

It holds no inputs, outputs or prompts, so it can go to people who may not see those.
"""

import html
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import mean, median
from typing import Any, Optional

from .budgets import ORDINARY
from .diagnosis import FailureAnalysis
from .insights import Insights, cases_of
from .reports import _STYLE, _cell, _table
from .storage import StorageManager, timestamp
from .test_runner import better_prompt
from .tokens import format_cost, format_tokens, group, summarize
from .usage_advice import suggest
from .values import to_json

# So many runs of a function, and calls of all, are read at most. The newest ones.
MAX_RUNS = 100
MAX_CALLS = 10_000
MAX_DAYS = 3650

Period = dict[str, Any]


def _counts(run: dict[str, Any]) -> bool:
    return not run.get("incomplete") and not run.get("is_mock")


class PeriodReport:
    """Joins what the storage knows. Nothing here calls an LLM."""

    def __init__(self, storage: StorageManager, insights: Insights, failures: FailureAnalysis):
        self._storage = storage
        self._insights = insights
        self._failures = failures

    def collect(self, days: int = 30, function_id: Optional[str] = None) -> Period:
        """The last ``days`` days, today included, in UTC. Usage also of as many days before."""
        if not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
            raise ValueError(f"days must be between 1 and {MAX_DAYS}")
        today = date.fromisoformat(timestamp()[:10])
        since = (today - timedelta(days=days - 1)).isoformat()
        before = (today - timedelta(days=2 * days - 1)).isoformat()
        start = f"{since} 00:00:00"
        notes: list[str] = []

        prices = self._storage.get_prices()
        rows = self._storage.get_usage(
            ("day", "function_id", "model", "purpose", "status"), f"{before} 00:00:00", function_id
        )
        now = [row for row in rows if row["day"] >= since]
        usage = {entry["function_id"]: entry for entry in group(now, "function_id", prices)}
        calls = self._calls(start, function_id, notes)
        names = [function_id] if function_id else sorted(
            {*self._storage.get_all_functions(), *filter(None, usage)}
        )  # fmt: skip
        functions = [
            {**self._tested(name, start, notes), "calls": calls.get(name), "usage": usage.get(name)}
            for name in names
        ]
        functions = [f for f in functions if f["runs"] or f["calls"] or f["usage"]]
        active = {f["function_id"] for f in functions}
        tested = {f["function_id"] for f in functions if f["runs"]}
        return {
            "days": days,
            "since": since,
            "until": today.isoformat(),
            "function_id": function_id,
            "functions": functions,
            "usage": summarize(now, prices),
            "usage_before": summarize((r for r in rows if r["day"] < since), prices),
            "usage_by_purpose": group(now, "purpose", prices),
            "insights": [
                {name: i[name] for name in ("function_id", "severity", "message")}
                for i in self._insights.find(function_id) if i["function_id"] in tested
            ],
            "suggestions": [
                {name: s[name] for name in ("function_id", "message")}
                for s in suggest(self._storage, function_id)
                if s["function_id"] in (tested if s["run_id"] else active)
            ],
            "notes": notes,
        }  # fmt: skip

    def _calls(self, since: str, function_id: Optional[str], notes: list[str]) -> dict[str, Any]:
        columns = ("timestamp", "function_id", "execution_time", "success")
        rows = self._storage.get_calls(function_id, MAX_CALLS + 1, columns)
        rows = [row for row in rows if row["timestamp"] >= since]
        found = defaultdict(list)
        for row in rows[:MAX_CALLS]:
            found[row["function_id"]].append(row)
        if len(rows) > MAX_CALLS:
            notes.append(f"Only the newest {MAX_CALLS:,} calls were read. There were more.")
        return {
            name: {
                "calls": len(some),
                "failed": sum(not row["success"] for row in some),
                "median_seconds": median(row["execution_time"] or 0.0 for row in some),
            }
            for name, some in found.items()
        }

    def _tested(self, function_id: str, since: str, notes: list[str]) -> dict[str, Any]:
        reports = self._storage.get_run_reports(function_id, MAX_RUNS + 1)
        recent = [r for r in reports if r["timestamp"] >= since]
        if len(recent) > MAX_RUNS:
            notes.append(f"{function_id}: only the newest {MAX_RUNS} runs were read.")
            recent = recent[:MAX_RUNS]
        runs = [r for r in recent if _counts(r)]
        # The last one before the period tells whether its first run had a new prompt.
        earlier = next(([r] for r in reports if r["timestamp"] < since and _counts(r)), [])
        if len(runs) < len(recent):
            notes.append(
                f"{function_id}: {len(recent) - len(runs)} runs with the mock provider or stopped "
                "early do not count."
            )
        found: dict[str, Any] = {
            "function_id": function_id, "runs": len(runs), "scores": [], "first_score": None,
            "last_score": None, "target_score": None, "comparable": False, "prompt_changes": [],
            "better_score": None, "failures": [],
        }  # fmt: skip
        if not runs:
            return found
        runs.reverse()  # Oldest first.
        by_day = defaultdict(list)
        for run in runs:
            by_day[run["timestamp"][:10]].append(run["initial_score"])
        latest = runs[-1]
        found.update(
            scores=[{"day": day, "score": mean(some)} for day, some in by_day.items()],
            first_score=runs[0]["initial_score"],
            last_score=latest["initial_score"],
            target_score=latest["target_score"],
            # Scores only say something about each other if they come from the same cases.
            comparable=len(runs) > 1 and cases_of(runs[0]) == cases_of(latest),
            better_score=latest["best_score"] if better_prompt(latest) else None,
            failures=self._failures_of(runs),
        )
        for old, new in zip([*earlier, *runs], runs if earlier else runs[1:]):
            if old["initial_prompt"] != new["initial_prompt"]:
                found["prompt_changes"].append(
                    {
                        "day": new["timestamp"][:10],
                        "score_before": old["initial_score"],
                        "score": new["initial_score"],
                        "comparable": cases_of(old) == cases_of(new),
                    }
                )
        return found

    def _failures_of(self, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """How many different cases failed for which reason, the most frequent first."""
        kinds: Counter = Counter()
        for case in self._failures.cases(reversed(runs)):
            if case["failed"]:
                kinds[case["kinds"].most_common(1)[0][0]] += 1
        return [
            {"label": self._failures.label(kind), "cases": count}
            for kind, count in kinds.most_common()
        ]


# For people -----------------------------------------------------------------


def _score(value: Optional[float]) -> str:
    return "" if value is None else f"{value:.2f}"


def _headline(period: Period) -> list[str]:
    functions, usage, before = period["functions"], period["usage"], period["usage_before"]
    tested = [f for f in functions if f["runs"]]
    reached = sum(f["last_score"] >= f["target_score"] for f in tested)
    calls = [f["calls"] for f in functions if f["calls"]]
    lines = [
        f"{period['since']} to {period['until']} (UTC).",
        f"{sum(f['runs'] for f in tested)} test runs of {len(tested)} functions. "
        f"{reached} of them reached the target in the last run."
        if tested
        else "No test runs.",
    ]
    if calls:
        lines.append(
            f"{sum(c['calls'] for c in calls):,} ordinary calls, "
            f"{sum(c['failed'] for c in calls):,} of them failed."
        )
    if usage["calls"] or before["calls"]:
        text = (
            f"{format_tokens(usage['tokens'])} tokens in {usage['calls']:,} LLM calls, "
            f"{format_cost(usage)}."
        )
        if usage["unknown_calls"]:
            text += f" {usage['unknown_calls']:,} calls did not tell their tokens."
        # Nothing recorded is not the same as nothing used: old data may have been deleted.
        text += f" The {period['days']} days before: " + (
            f"{format_tokens(before['tokens'])} tokens, {format_cost(before)}."
            if before["calls"]
            else "nothing is recorded."
        )
        lines.append(text)
    return lines


def _tables(period: Period) -> list[tuple[str, list[str], list[list[str]]]]:
    """Title, head and rows of every table that has any."""
    functions = period["functions"]
    scores = [
        [
            f["function_id"], str(f["runs"]), _score(f["first_score"]), _score(f["last_score"]),
            f"{f['last_score'] - f['first_score']:+.2f}" if f["comparable"]
            else "not comparable" if f["runs"] > 1 else "",
            _score(f["target_score"]), _score(f["better_score"]),
        ]
        for f in functions if f["runs"]
    ]  # fmt: skip
    changes = [
        [
            c["day"], f["function_id"], _score(c["score_before"]), _score(c["score"]),
            f"{c['score'] - c['score_before']:+.2f}" if c["comparable"] else "not comparable",
        ]
        for f in functions for c in f["prompt_changes"]
    ]  # fmt: skip
    failures = [
        [f["function_id"], failure["label"], str(failure["cases"])]
        for f in functions for failure in f["failures"]
    ]  # fmt: skip
    calls = [
        [
            f["function_id"], f"{f['calls']['calls']:,}", f"{f['calls']['failed']:,}",
            f"{f['calls']['median_seconds']:.1f} s",
        ]
        for f in functions if f["calls"]
    ]  # fmt: skip
    cost = [
        [f["function_id"], f"{f['usage']['calls']:,}", format_tokens(f["usage"]["tokens"]),
         format_cost(f["usage"])]
        for f in functions if f["usage"]
    ]  # fmt: skip
    purposes = [
        ["ordinary calls" if p["purpose"] == ORDINARY else p["purpose"].replace("_", " "),
         f"{p['calls']:,}", format_tokens(p["tokens"]), format_cost(p)]
        for p in period["usage_by_purpose"]
    ]  # fmt: skip
    used = ["LLM calls", "Tokens", "Cost"]
    found = [
        ("Scores", ["Function", "Runs", "First score", "Last score", "Change", "Target",
                    "Better prompt found"], scores),
        ("Changed prompts", ["Day", "Function", "Score before", "Score after", "Change"], changes),
        ("Why cases failed", ["Function", "Reason", "Cases"], failures),
        ("Ordinary calls", ["Function", "Calls", "Failed", "Median time"], calls),
        ("Cost by function", ["Function", *used], cost),
        ("Cost by purpose", ["Purpose", *used], purposes),
    ]  # fmt: skip
    return [table for table in found if table[2]]


def _lists(period: Period) -> list[tuple[str, list[str]]]:
    found = [
        (title, [f"{entry['function_id']}: {entry['message']}" for entry in period[name]])
        for title, name in (("What stands out", "insights"), ("Suggestions", "suggestions"))
    ]
    notes = list(period["notes"])
    if any(f["runs"] for f in period["functions"]):
        notes.insert(
            0,
            "Models do not answer the same way every time, so small changes of a score can be "
            "chance. \"Not comparable\": the test cases were different.",
        )
    return [entry for entry in (*found, ("Notes", notes)) if entry[1]]


def _markdown(period: Period) -> str:
    lines = ["# AutoPromptix: the period", ""]
    lines += [text for line in _headline(period) for text in (line, "")]
    for title, head, rows in _tables(period):
        lines += [f"## {title}", "", f"| {' | '.join(head)} |", f"|{'---|' * len(head)}"]
        lines += [f"| {' | '.join(map(_cell, row))} |" for row in rows]
        lines.append("")
    for title, entries in _lists(period):
        lines += [f"## {title}", "", *(f"- {_cell(entry, 2000)}" for entry in entries), ""]
    return "\n".join(lines).rstrip() + "\n"


def _line(scores: list[dict[str, Any]], name: str) -> str:
    """The scores as a small line, from 0 at the bottom to 1 at the top."""
    width, height = 480, 70
    step = width / (len(scores) - 1)
    points = " ".join(
        f"{6 + i * step:.0f},{6 + (1 - s['score']) * height:.0f}" for i, s in enumerate(scores)
    )
    first, last = scores[0], scores[-1]
    label = html.escape(
        f"{name}: {first['score']:.2f} on {first['day']}, {last['score']:.2f} on {last['day']}"
    )
    return (
        f'<figure><svg role="img" aria-label="{label}" viewBox="0 0 {width + 12} {height + 12}" '
        f'width="{width + 12}" style="max-width:100%"><path d="M6 6H{width + 6}M6 {height + 6}H'
        f'{width + 6}" stroke="currentColor" opacity=".25"/><polyline points="{points}" '
        'fill="none" stroke="currentColor" stroke-width="2"/></svg>'
        f"<figcaption>{label} (scale from 0 to 1)</figcaption></figure>"
    )


def _html(period: Period) -> str:
    parts = [f"<p>{html.escape(line)}</p>" for line in _headline(period)]
    for title, head, rows in _tables(period):
        lines = ""
        if title == "Scores":
            lines = "".join(
                _line(f["scores"], f["function_id"])
                for f in period["functions"] if len(f["scores"]) > 1
            )  # fmt: skip
        parts.append(f"<section><h2>{title}</h2>{_table(head, rows)}{lines}</section>")
    for title, entries in _lists(period):
        items = "".join(f"<li>{html.escape(entry)}</li>" for entry in entries)
        parts.append(f"<section><h2>{title}</h2><ul>{items}</ul></section>")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>AutoPromptix: the period</title><style>{_STYLE}</style></head><body>"
        f"<h1>AutoPromptix: the period</h1>{''.join(parts)}</body></html>\n"
    )


FORMATS = {
    "html": _html, "md": _markdown, "json": lambda period: to_json(period, indent=2) + "\n",
}  # fmt: skip


def render_period(period: Period, format: str) -> str:
    """The result of ``PeriodReport.collect()`` in one of FORMATS."""
    if format not in FORMATS:
        raise ValueError(f"Unknown report format '{format}'. Choose one of: {', '.join(FORMATS)}")
    return FORMATS[format](period)
