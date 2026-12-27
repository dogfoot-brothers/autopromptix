"""Failures, trust in results, comparisons, refactoring, and the monitoring of ordinary calls."""

from typing import Any

from flask import abort, jsonify, request

from ..core import (
    failure_analysis,
    get_test_registry,
    monitor,
    prompt_comparison,
    refactoring,
    storage,
    usage,
)
from ..core.diagnosis import diagnose_run, explain_failures
from ..core.quality import assess
from .common import api, body, integer, plain, record, username

# As many earlier runs show how much the results of the same test vary.
EARLIER_RUNS = 10


def _require_registered(function_id: str):
    if function_id not in get_test_registry():
        abort(404, f"{function_id} is not loaded in this server")


def _settings(types: dict[str, Any]) -> dict[str, Any]:
    """The JSON body, if it holds only these fields with these types."""
    data = body(required=False)
    for name, value in data.items():
        if name not in types:
            abort(400, f"Unknown setting: {name}")
        if not isinstance(value, types[name]) or (
            isinstance(value, bool) and types[name] is not bool
        ):
            abort(400, f"{name} has the wrong type")
    return data


# Test runs ------------------------------------------------------------------


def _require_run(run_id: str) -> dict[str, Any]:
    run = storage.get_run(run_id)
    if run is None:
        abort(404, "Test run not found")
    return run


@api.get("/runs/<run_id>/analysis")
def analyze_run(run_id):
    """How far the score can be trusted, and why cases failed.

    This follows fixed rules and also works for old runs.
    """
    run = _require_run(run_id)
    others = storage.get_run_reports(run["function_id"], EARLIER_RUNS)
    return jsonify({"quality": assess(run, others), "diagnoses": diagnose_run(run)})


@api.post("/runs/<run_id>/explain")
def explain_run(run_id):
    """Have the LLM explain the failed cases of a run."""
    run = _require_run(run_id)
    body(required=False)
    metadata = get_test_registry().get(run["function_id"], {}).get("metadata", {})
    diagnoses, note = explain_failures(run, metadata.get("client"))
    return jsonify({"diagnoses": diagnoses, "note": note})


@api.get("/analytics/failures")
def failure_patterns():
    """What the failed cases of the newest runs have in common."""
    return jsonify(
        failure_analysis.patterns(request.args.get("function_id"), integer("runs", 10, 100))
    )


# Comparing prompts ----------------------------------------------------------


@api.post("/functions/<function_id>/comparisons")
def compare_versions(function_id):
    """Measure saved prompts, and models, side by side on groups of cases."""
    _require_registered(function_id)
    data = _settings(
        {"versions": list, "models": list, "group_by": str, "test_cases": list,
         "concurrency": int, "repeat": int}
    )  # fmt: skip
    record("comparison.started", function_id)
    try:
        return jsonify(plain(prompt_comparison.compare(function_id, **data)))
    except ImportError as error:
        abort(501, str(error))


@api.get("/functions/<function_id>/comparisons")
def list_comparisons(function_id):
    """The newest 20 comparisons, without their single cases."""
    found = storage.get_comparisons(function_id=function_id)
    return jsonify(
        {"comparisons": [{k: v for k, v in c.items() if k != "cases"} for c in found]}
    )


@api.get("/comparisons/<comparison_id>")
def get_comparison(comparison_id):
    found = storage.get_comparisons(1, comparison_id=comparison_id)
    if not found:
        abort(404, "Comparison not found")
    return jsonify(found[0])


@api.get("/functions/<function_id>/refactoring")
def suggest_refactoring(function_id):
    """What could be tidied up in the prompt. Nothing runs."""
    _require_registered(function_id)
    version = integer("version", 1, 10**9) if "version" in request.args else None
    return jsonify(refactoring.suggest(function_id, version))


@api.post("/functions/<function_id>/refactoring")
def test_refactoring(function_id):
    """Measure the suggestions and adopt those that score at least as well.

    An adopted prompt is saved in the history. The code is not changed.
    """
    _require_registered(function_id)
    data = _settings({"version": int, "use_llm": bool, "concurrency": int, "repeat": int})
    record("refactoring.started", function_id)
    return jsonify(plain(refactoring.test(function_id, username=username(), **data)))


# Ordinary calls -------------------------------------------------------------


@api.get("/monitoring")
def monitoring():
    """Calls, failures and durations of the last minutes, with the open alerts.

    ``budgets`` are those for ordinary calls, with what is used of them.
    """
    function_id = request.args.get("function_id")
    overview = monitor.overview(integer("minutes", 60, 7 * 24 * 60), function_id)
    return jsonify({**overview, "budgets": usage.budgets.status_of_calls(function_id)})


@api.get("/monitoring/alerts")
def list_alerts():
    """Alerts, newest first. ``status`` is open, resolved or accepted."""
    alerts = storage.get_alerts(
        integer("limit", 50, 500), function_id=request.args.get("function_id")
    )
    return jsonify({"alerts": alerts})


@api.post("/monitoring/alerts/<int:alert_id>/accept")
def accept_alert(alert_id):
    """Take the present state as the new normal and close the alert."""
    body(required=False)
    if not monitor.accept(alert_id, username()):
        abort(404, "There is no such open alert")
    record("alert.accepted", str(alert_id))
    return jsonify({"message": "Accepted"})
