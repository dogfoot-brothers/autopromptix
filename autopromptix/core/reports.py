"""Turns test runs into files: HTML and Markdown to read, CSV, JSON and JUnit for tools.

Works on the dicts of ``TestRunReport.to_dict()``. A function that could not be
tested at all is ``{"function_id", "passed": False, "error"}``.
"""

import csv
import difflib
import html
import io
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from .plugins import plugins
from .test_runner import BASELINE, better_prompt
from .tokens import format_cost, format_tokens
from .values import to_json, to_text

Report = dict[str, Any]

MIME_TYPES = {
    "html": "text/html", "md": "text/markdown", "csv": "text/csv", "json": "application/json",
    "xml": "application/xml",
}  # fmt: skip


def prompt_diff(old: str, new: str) -> str:
    """What changed from one prompt to another, line by line. Empty if nothing did."""
    lines = difflib.unified_diff(old.splitlines(), new.splitlines(), "old", "new", lineterm="")
    return "\n".join(lines)


def render_reports(reports: list[Report], format: str) -> str:
    """The text of a report file.

    Args:
        reports: Run reports as dicts, from ``TestRunReport.to_dict()`` or the storage.
        format: ``html``, ``md``, ``csv``, ``json``, ``xml``, or the name of a plugin's format.
    """
    render = _FORMATS.get(format) or plugins.get("report", format)
    if render is None:
        known = ", ".join([*_FORMATS, *plugins.names("report")])
        raise ValueError(f"Unknown report format '{format}'. Choose one of: {known}")
    return render(reports)


def write_report(reports: list[Report], path: str):
    """Write a file in the format that its ending names."""
    target = Path(path)
    text = render_reports(reports, target.suffix.lstrip(".").lower())
    target.parent.mkdir(parents=True, exist_ok=True)
    # newline="": CSV brings its own line endings.
    with target.open("w", encoding="utf-8", newline="") as file:
        file.write(text)


def _baseline(report: Report) -> list[dict[str, Any]]:
    """The results of the function as it is."""
    return [r for r in report["results"] if r["prompt_version"] == BASELINE]


def _text(value: Any) -> str:
    text = to_text(value)
    return "" if text is None else text


def pool_label(report: Report) -> str:
    """The pool that cases came from and its version. Empty if there was none."""
    pool = report.get("test_pool")
    if not pool:
        return ""
    edited = ", edited by hand since" if pool["modified"] else ""
    return f"pool {pool['name']}, version {pool['version']}{edited}"


def describe_held_out(report: Report) -> str:
    """How a better version did on the cases that the LLM did not see. Empty if there is none."""
    held_out = report.get("held_out")  # Runs of older versions have none.
    if not held_out or not report["improved"]:
        return ""
    count = len(held_out["cases"])
    return (
        f"{count} {'case' if count == 1 else 'cases'} that the LLM did not see: "
        f"{held_out['initial_score']:.2f} before, {held_out['best_score']:.2f} now"
    )


def _status(report: Report) -> str:
    if report.get("incomplete"):
        return "STOPPED"
    return "ERROR" if "error" in report else "PASS" if report["passed"] else "FAIL"


def describe_usage(report: Report) -> str:
    """The tokens and the cost of a run in one line. Empty if no LLM call was seen."""
    usage = report.get("usage")  # Runs of older versions have none.
    if not usage or not (usage["calls"] or usage["saved_calls"]):
        return ""
    text = (
        f"{format_tokens(usage['tokens'])} tokens in {usage['calls']} LLM calls, "
        f"{format_cost(usage)}"
    )
    parts = [
        f"{part['purpose']} {format_tokens(part['tokens'])}"
        for part in usage["by_purpose"]
        if part["calls"]
    ]
    if len(parts) > 1:
        text += f" ({', '.join(parts)})"
    if usage["unknown_calls"] and usage["tokens"] is not None:
        text += f"; {usage['unknown_calls']} calls did not tell their tokens"
    if usage["saved_calls"]:
        text += f"; the cache saved {usage['saved_tokens']:,} tokens"
    return text


def _total(reports: list[Report]) -> str:
    passed = sum(report["passed"] for report in reports)
    return f"{passed} of {len(reports)} functions reach their target"


# Markdown -------------------------------------------------------------------


def _cell(value: Any, limit: int = 200) -> str:
    text = " ".join(_text(value).split())
    text = text if len(text) <= limit else text[:limit] + "…"
    # Outputs of a model must not become links, images or HTML in the report.
    return re.sub(r"([\\`*_\[\]<>|&!])", r"\\\1", text)


def _fence(text: str) -> str:
    ticks = max([2, *map(len, re.findall(r"`+", text))]) + 1
    return f"{'`' * ticks}text\n{text}\n{'`' * ticks}"


def _markdown(reports: list[Report]) -> str:
    lines = ["# AutoPromptix report", "", _total(reports), ""]
    lines += ["| Result | Function | Score | Target | Best found |", "|---|---|---|---|---|"]
    for r in reports:
        scores = (
            ["–"] * 3
            if "error" in r
            else [f"{r[name]:.2f}" for name in ("initial_score", "target_score", "best_score")]
        )
        lines.append(f"| {' | '.join([_status(r), _cell(r['function_id']), *scores])} |")
    for r in reports:
        lines += ["", f"## {_cell(r['function_id'])}", ""]
        if "error" in r:
            lines.append(f"Could not run: {_cell(r['error'])}")
            continue
        if pool_label(r):
            lines += [f"Test data: {_cell(pool_label(r))}", ""]
        failed = [result for result in _baseline(r) if not result["passed"]]
        if failed:
            lines.append("| Failed case | Score | Input | Expected | Actual |")
            lines.append("|---|---|---|---|---|")
            for result in failed:
                actual = result["error"] or result["actual_output"]
                cells = [
                    _cell(result["test_name"]), f"{result['score']:.2f}", _cell(result["input"]),
                    _cell(result["expected_output"]), _cell(actual),
                ]  # fmt: skip
                lines.append(f"| {' | '.join(cells)} |")
        elif not r.get("incomplete"):
            lines.append(f"All {r['case_count']} cases passed.")
        if better_prompt(r):
            lines += ["", f"A better prompt was found ({r['best_score']:.2f}):", ""]
            lines.append(_fence(r["best_prompt"]))
        if describe_held_out(r):
            lines += ["", _cell(describe_held_out(r))]
        for name, value in r["best_parameters"].items():
            lines += ["", f"Best {_cell(name)}: {_cell(value)}"]
        if describe_usage(r):
            lines += ["", f"Usage: {_cell(describe_usage(r), 1000)}"]
        lines += [text for note in r["notes"] for text in ("", f"Note: {_cell(note, 1000)}")]
    return "\n".join(lines) + "\n"


# HTML -----------------------------------------------------------------------

_STYLE = """
:root { color-scheme: light dark; --line: #8884; --ok: #17803d; --bad: #c0262d; }
@media (prefers-color-scheme: dark) { :root { --ok: #4ade80; --bad: #ff8a8a; } }
body { font: 15px/1.5 system-ui, sans-serif; max-width: 70rem; margin: 2rem auto; padding: 0 1rem }
section { border-top: 1px solid var(--line); margin-top: 2rem; padding-top: .5rem }
.scroll { overflow-x: auto }
table { border-collapse: collapse; width: 100% }
th, td { border-bottom: 1px solid var(--line); padding: .4rem .6rem; text-align: left;
  vertical-align: top; white-space: pre-wrap; overflow-wrap: anywhere; min-width: 4rem }
pre { background: #8881; padding: .8rem; border-radius: 6px; white-space: pre-wrap;
  overflow-wrap: anywhere }
.PASS { color: var(--ok) } .FAIL, .ERROR, .STOPPED { color: var(--bad) }
"""


def _version_name(version: dict[str, Any]) -> str:
    if version.get("confirmed") is False:
        return f"{version['version']} (no clear lead)"
    if version.get("overfitted"):
        return f"{version['version']} (no clear gain on unseen cases)"
    return version["version"]


def _version_tokens(version: dict[str, Any]) -> str:
    tokens = [version.get("input_tokens"), version.get("output_tokens")]
    return "unknown" if None in tokens else f"{sum(tokens):,}"


def _table(head: list[str], rows: list[list[Any]]) -> str:
    def row(tag: str, values: list[Any]) -> str:
        cells = "".join(f"<{tag}>{html.escape(_text(value))}</{tag}>" for value in values)
        return f"<tr>{cells}</tr>"

    body = "".join(row("td", values) for values in rows)
    return f'<div class="scroll"><table>{row("th", head)}{body}</table></div>'


def _html(reports: list[Report]) -> str:
    parts = []
    for r in reports:
        status = _status(r)
        parts.append(
            f'<section><h2><span class="{status}">{status}</span> '
            f"{html.escape(r['function_id'])}</h2>"
        )
        if "error" in r:
            parts.append(f"<p>Could not run: {html.escape(r['error'])}</p></section>")
            continue
        when = f" &middot; {html.escape(r['timestamp'])} UTC" if r.get("timestamp") else ""
        pool = f" &middot; {html.escape(pool_label(r))}" if pool_label(r) else ""
        parts.append(
            f"<p>Score {r['initial_score']:.2f} &middot; target {r['target_score']:.2f} &middot; "
            f"best version {r['best_score']:.2f} &middot; {r['case_count']} cases{pool}{when}</p>"
        )
        if describe_held_out(r):
            parts.append(f"<p>{html.escape(describe_held_out(r))}</p>")
        parts.append("<h3>Cases</h3>")
        parts.append(
            _table(
                ["Case", "Result", "Score", "Input", "Expected", "Actual"],
                [
                    [
                        x["test_name"], "passed" if x["passed"] else "failed", f"{x['score']:.2f}",
                        x["input"], x["expected_output"], x["error"] or x["actual_output"],
                    ]
                    for x in _baseline(r)
                ],
            )  # fmt: skip
        )
        if len(r["versions"]) > 1:
            parts.append("<h3>Versions tried</h3>")
            parts.append(
                _table(
                    ["Version", "Score", "Passed cases", "Tokens", "Parameters", "Prompt"],
                    [
                        [
                            _version_name(v),
                            f"{v['score']:.2f}", v["passed_cases"],
                            _version_tokens(v),
                            v["parameters"] or "", v["prompt"] or r["initial_prompt"],
                        ]
                        for v in r["versions"]
                    ],
                )  # fmt: skip
            )
        if better_prompt(r):
            diff = prompt_diff(r["initial_prompt"], r["best_prompt"])
            parts.append(f"<h3>What the best prompt changes</h3><pre>{html.escape(diff)}</pre>")
        if describe_usage(r):
            parts.append(f"<p>Usage: {html.escape(describe_usage(r))}</p>")
        parts += [f"<p>Note: {html.escape(note)}</p>" for note in r["notes"]]
        parts.append("</section>")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>AutoPromptix report</title><style>{_STYLE}</style></head><body>"
        f"<h1>AutoPromptix report</h1><p>{_total(reports)}</p>{''.join(parts)}</body></html>\n"
    )


# For tools ------------------------------------------------------------------


def _csv(reports: list[Report]) -> str:
    def cell(value: Any) -> Any:
        if value is None or isinstance(value, (int, float)):
            return value
        text = _text(value)
        # A spreadsheet would run these as formulas.
        return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text

    columns = (
        "test_name", "prompt_version", "score", "success", "passed", "error", "duration",
        "input", "expected_output", "actual_output", "input_tokens", "output_tokens",
    )  # fmt: skip
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow(["run_id", "function_id", "target_score", *columns])
    for r in reports:
        if "error" in r:
            row = {"success": False, "passed": False, "error": r["error"]}
            values = [cell(row.get(name)) for name in columns]
            writer.writerow([None, cell(r["function_id"]), None, *values])
            continue
        for result in r["results"]:
            values = [cell(result.get(name)) for name in columns]
            writer.writerow([r["run_id"], cell(r["function_id"]), r["target_score"], *values])
    return file.getvalue()


def _junit(reports: list[Report]) -> str:
    """The format in which CI systems read test results."""

    def clean(value: Any) -> str:
        # XML has no way to write these characters.
        return re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "?", _text(value))

    root = ElementTree.Element("testsuites", name="autopromptix")
    for r in reports:
        name = clean(r["function_id"])
        if "error" in r:
            suite = ElementTree.SubElement(root, "testsuite", name=name, tests="1", errors="1")
            case = ElementTree.SubElement(suite, "testcase", classname=name, name="run")
            ElementTree.SubElement(case, "error", message=clean(r["error"]))
            continue
        results = _baseline(r)
        # The function is what passes or fails. A weak case of one that reached its target is
        # only noted, or CI systems would call the build failed although the command did not.
        errors = [] if r["passed"] else [x for x in results if x["error"] is not None]
        failures = [] if r["passed"] else [
            x for x in results if x["error"] is None and not x["passed"]
        ]
        stopped = bool(r.get("incomplete"))
        suite = ElementTree.SubElement(
            root,
            "testsuite",
            name=name,
            tests=str(len(results) + stopped),
            failures=str(len(failures)),
            errors=str(len(errors) + stopped),
            time=f"{sum(x['duration'] for x in results):.3f}",
        )
        for x in results:
            case = ElementTree.SubElement(
                suite,
                "testcase",
                classname=name,
                name=clean(x["test_name"]),
                time=f"{x['duration']:.3f}",
            )
            message = f"score {x['score']:.2f}, target {r['target_score']:.2f}"
            if x in errors:
                ElementTree.SubElement(case, "error", message=clean(x["error"]))
            elif x in failures:
                failure = ElementTree.SubElement(case, "failure", message=message)
                failure.text = clean(
                    f"Input: {_text(x['input'])}\nExpected: {_text(x['expected_output'])}\n"
                    f"Actual: {_text(x['actual_output'])}"
                )
            elif not x["passed"]:
                note = ElementTree.SubElement(case, "system-out")
                note.text = clean(f"{message}. {x['error'] or ''}".strip())
        if stopped:
            case = ElementTree.SubElement(suite, "testcase", classname=name, name="budget")
            ElementTree.SubElement(case, "error", message=clean(r["stopped"]))
    declaration = '<?xml version="1.0" encoding="UTF-8"?>\n'
    return declaration + ElementTree.tostring(root, encoding="unicode") + "\n"


_FORMATS = {
    "html": _html,
    "md": _markdown,
    "csv": _csv,
    "json": lambda reports: to_json(reports, indent=2) + "\n",
    "xml": _junit,
}
