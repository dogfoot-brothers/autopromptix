"""Reports, trends, insights and the history of prompts."""

from flask import Response, abort, jsonify, request

from ..core import get_test_registry, insights, period_report, storage, test_runner
from ..core.period_report import render_period
from ..core.reports import MIME_TYPES, prompt_diff, render_reports
from .common import api, body, integer, record, username

MAX_PROMPT_LENGTH = 100_000


# Reports --------------------------------------------------------------------


def _download(reports: list, name: str) -> Response:
    format = request.args.get("format", "html")
    return download(render_reports(reports, format), name, format)


def download(text: str, name: str, format: str) -> Response:
    response = Response(text, mimetype=MIME_TYPES.get(format, "text/plain"))
    response.headers["Content-Disposition"] = f'attachment; filename="{name}.{format}"'
    # Reports hold what models answered. Whatever that is, it must not run as a script here.
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@api.get("/runs/<run_id>/report")
def run_report(run_id):
    run = storage.get_run(run_id)
    if run is None:
        abort(404, "Test run not found")
    return _download([run], f"run-{run['run_id']}")


@api.get("/reports")
def reports():
    """The newest runs in one file."""
    runs = storage.get_run_reports(request.args.get("function_id"), integer("limit", 20, 200))
    return _download(runs, "autopromptix-report")


@api.get("/reports/period")
def period():
    """Scores, changed prompts, failures, calls and cost of the last days in one file."""
    format = request.args.get("format", "html")
    found = period_report.collect(integer("days", 30, 3650), request.args.get("function_id"))
    return download(render_period(found, format), "autopromptix-period", format)


# Analytics ------------------------------------------------------------------


@api.get("/analytics/timeline")
def timeline():
    days = integer("days", 30, 3650)
    return jsonify({"timeline": insights.timeline(request.args.get("function_id"), days)})


@api.get("/analytics/insights")
def list_insights():
    return jsonify({"insights": insights.find(request.args.get("function_id"))})


# Prompt history -------------------------------------------------------------


@api.get("/functions/<function_id>/prompts")
def list_prompts(function_id):
    return jsonify({"prompts": storage.get_prompt_versions(function_id)})


@api.post("/functions/<function_id>/prompts")
def save_prompt(function_id):
    if function_id not in {*get_test_registry(), *storage.get_all_functions()}:
        abort(404, f"Function not found: {function_id}")
    data = body()
    prompt, note = data.get("prompt"), data.get("note") or ""
    if not isinstance(prompt, str) or not prompt.strip():
        abort(400, "prompt is required")
    if len(prompt) > MAX_PROMPT_LENGTH:
        abort(400, f"A prompt may have at most {MAX_PROMPT_LENGTH} characters")
    if not isinstance(note, str):
        abort(400, "note must be a string")
    version = storage.save_prompt_version(function_id, prompt, "user", note, username())
    record("prompt.saved", function_id, f"version {version['version']}")
    return jsonify(version), 201


def _require_version(function_id: str, number: int) -> dict:
    version = storage.get_prompt_version(function_id, number)
    if version is None:
        abort(404, f"{function_id} has no prompt version {number}")
    return version


@api.get("/functions/<function_id>/prompts/diff")
def compare_prompts(function_id):
    old = _require_version(function_id, integer("from", 1, 10**9))
    new = _require_version(function_id, integer("to", 1, 10**9))
    return jsonify({"from": old, "to": new, "diff": prompt_diff(old["prompt"], new["prompt"])})


@api.post("/functions/<function_id>/prompts/<int:number>/test")
def test_prompt(function_id, number):
    """Measure a saved prompt against the one in the code, on the same cases."""
    if function_id not in get_test_registry():
        abort(404, f"{function_id} is not loaded in this server")
    version = _require_version(function_id, number)
    body(required=False)
    record("run.started", function_id, f"prompt version {number}")
    report = test_runner.run(function_id, auto_improve=False, prompts=[version["prompt"]])
    return jsonify(report.to_dict())
