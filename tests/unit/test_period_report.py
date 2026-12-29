"""The report that joins scores, changed prompts, failures, calls and cost of a period."""

import json
import sys
from datetime import timedelta

import pytest

from autopromptix.core import period_report, storage, test_runner, usage, use_prompt
from autopromptix.core import test as register
from autopromptix.core.period_report import render_period
from autopromptix.core.storage import timestamp

SPENT = {
    "function_id": "f", "purpose": "call", "status": "ok", "model": "m", "provider": "p",
    "calls": 1, "unknown": 0, "timed": 1, "duration": 1.0, "input_tokens": 1000,
    "output_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0,
}  # fmt: skip


def spend(ago=0, **values):
    when = timestamp(timedelta(days=ago))
    row = {**SPENT, **values, "timestamp": when, "day": when[:10]}
    storage.backend.insert({"llm_usage": [row]})


def run(ago, scores, prompt="old", best=None, name="f", **values):
    """A recorded run, ``ago`` days old, with a score for every case."""
    report = {
        "run_id": f"{name}{ago}{prompt}", "function_id": name, "target_score": 0.8,
        "initial_score": sum(scores.values()) / len(scores), "case_count": len(scores),
        "best_score": best or 0, "initial_prompt": prompt, "best_prompt": "best" if best else None,
        "improved": bool(best), "versions": [], "best_parameters": {}, "notes": [],
        "results": [
            {"test_name": case, "input": "SECRET input", "expected_output": "yes",
             "actual_output": "SECRET answer", "prompt_version": "v0", "passed": score > 0.8,
             "score": score, "success": True, "error": None, "duration": 1, "metadata": {},
             "weight": 1}
            for case, score in scores.items()
        ],
        **values,
    }  # fmt: skip
    storage.save_run(report)
    where = {"run_id": report["run_id"]}
    storage.backend.update("test_runs", where, {"timestamp": timestamp(timedelta(days=ago))})


def test_scores_and_changed_prompts():
    run(40, {"a": 0, "b": 0}, "ancient")
    run(9, {"a": 0, "b": 1})
    run(5, {"a": 0, "b": 1})
    run(2, {"a": 1, "b": 1}, "new")
    run(1, {"a": 1, "b": 1, "c": 0}, "newer")
    (found,) = period_report.collect(30)["functions"]
    assert (found["runs"], found["first_score"], found["target_score"]) == (4, 0.5, 0.8)
    assert found["last_score"] == pytest.approx(2 / 3) and found["comparable"] is False
    assert [(c["score_before"], c["score"], c["comparable"]) for c in found["prompt_changes"]] == [
        # The first run of the period already had another prompt than the last one before it.
        (0.0, 0.5, True), (0.5, 1.0, True), (1.0, pytest.approx(2 / 3), False),
    ]  # fmt: skip
    assert len(found["scores"]) == 4
    # "a" failed in half of its runs. "b" never did.
    assert sum(failure["cases"] for failure in found["failures"]) == 2


def test_runs_that_mean_nothing_do_not_count():
    run(3, {"a": 0}, is_mock=True)
    run(2, {"a": 0}, "x", incomplete=True)
    period = period_report.collect(30)
    assert period["functions"] == [] and "f: 2 runs with the mock" in period["notes"][0]


def test_the_mock_gives_no_warning():
    for ago in (6, 5, 4, 3):
        run(ago, {"a": 1})
    run(1, {"a": 0}, is_mock=True)
    period = period_report.collect(30)
    assert period["functions"][0]["last_score"] == 1 and period["insights"] == []


def test_what_is_missing_is_said(monkeypatch):
    spend()
    spend(unknown=1, input_tokens=None)
    text = render_period(period_report.collect(30), "md")
    assert "2 LLM calls" in text and "1 calls did not tell their tokens" in text
    assert "The 30 days before: nothing is recorded." in text

    module = sys.modules[render_period.__module__]
    monkeypatch.setattr(module, "MAX_CALLS", 2)
    monkeypatch.setattr(module, "MAX_RUNS", 2)
    for number in range(2):
        storage.log_execution("f", (number,), {}, "x", 1.0)
        run(number + 1, {"a": 1}, str(number))
    assert period_report.collect(30)["notes"] == []
    storage.log_execution("f", (), {}, "x", 1.0)
    run(0, {"a": 1})
    period = period_report.collect(30)
    assert len(period["notes"]) == 2 and period["functions"][0]["calls"]["calls"] == 2
    assert period["functions"][0]["runs"] == 2


def test_suggestions_of_an_old_run_are_not_about_the_period():
    versions = [
        {"version": version, "score": 1, "scoring_errors": 0, "parameters": {},
         "input_tokens": tokens, "output_tokens": 0}
        for version, tokens in (("v0", 1000), ("v1", 100))
    ]  # fmt: skip
    run(20, {"a": 1}, versions=versions)
    storage.log_execution("f", (), {}, "x", 1.0)
    assert period_report.collect(7)["suggestions"] == []
    assert len(period_report.collect(30)["suggestions"]) == 1


def test_calls_and_cost_with_the_time_before():
    usage.set_price("m", 10, 10)
    storage.log_execution("f", (), {}, "x", 2.0)
    storage.log_execution("f", (), {}, "ValueError()", 4.0, success=False)
    spend()
    spend(input_tokens=2000, function_id="g", purpose="judge")
    spend(35, input_tokens=5000)
    spend(70, input_tokens=9000)
    period = period_report.collect(30)
    found = {f["function_id"]: f for f in period["functions"]}
    assert found["f"]["calls"] == {"calls": 2, "failed": 1, "median_seconds": 3.0}
    assert found["g"]["usage"]["tokens"] == 2000 and found["g"]["calls"] is None
    assert (period["usage"]["tokens"], period["usage_before"]["tokens"]) == (3000, 5000)
    text = render_period(period, "md")
    assert "3,000 tokens in 2 LLM calls, $0.0300. The 30 days before: 5,000 tokens, $0.0500" in text
    assert "| ordinary calls | 1 | 1,000 | $0.0100 |" in text
    assert period_report.collect(30, "g")["usage"]["tokens"] == 2000


def test_every_format_without_the_data_of_the_cases():
    run(3, {"a": 0}, "SECRET prompt", name="<b>|f")
    run(1, {"a": 1}, "SECRET other", name="<b>|f")
    period = period_report.collect(7)
    for format in ("html", "md", "json"):
        assert "SECRET" not in render_period(period, format)
    page = render_period(period, "html")
    assert "<b>" not in page and "&lt;b&gt;" in page
    assert 'points="6,76 486,6"' in page and "0.00 on" in page
    assert "+1.00" in render_period(period, "md") and "\\|f" in render_period(period, "md")
    assert json.loads(render_period(period, "json"))["days"] == 7
    with pytest.raises(ValueError, match="Unknown report format"):
        render_period(period, "csv")


def test_nothing_happened():
    text = render_period(period_report.collect(1), "html")
    assert "No test runs." in text and "<table>" not in text
    for days in (0, 999_999):
        with pytest.raises(ValueError, match="between 1 and 3650"):
            period_report.collect(days)


def test_real_runs_command_and_api(fake_llm, tmp_path, capsys):
    from autopromptix.api import create_app
    from autopromptix.cli import main

    fake_llm(lambda *_: "no")

    @register(test_cases=[("a", "yes"), ("b", "no")], auto_improve=False)
    def answer(text):
        return use_prompt("Answer") and "no"

    test_runner.run(answer._autopromptix_id)
    assert main(["report", "--days", "7"]) == 0
    assert "| 1 | 0.50 | 0.50 |  |" in capsys.readouterr()[0]
    path = tmp_path / "new" / "week.html"
    assert main(["report", "--days", "7", "--output", str(path)]) == 0
    assert "Why cases failed" in path.read_text(encoding="utf-8")
    assert main(["report", "--days", "7", "--output", "week.csv"]) == 2

    client = create_app().test_client()
    response = client.get("/api/reports/period?days=7&format=json")
    assert response.json["functions"][0]["runs"] == 1
    assert "autopromptix-period.json" in response.headers["Content-Disposition"]
    assert client.get("/api/reports/period?format=csv").status_code == 400
    described = client.get("/api/openapi.json").json["paths"]["/reports/period"]["get"]
    assert set(described["responses"]["200"]["content"]) == {
        "text/html", "text/markdown", "application/json",
    }  # fmt: skip
    assert client.get("/api/reports/period?days=0").status_code == 400
