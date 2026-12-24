"""Budgets: managing them, and what happens to work that reaches one."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from autopromptix.core import (
    BudgetExceeded,
    PromptOptimizer,
    TestDataPool,
    ask_llm,
    insights,
    pool_assistant,
    report_usage,
    storage,
    test as register,
    test_runner,
    usage,
    use_prompt,
)
from autopromptix.core.budgets import Budgets
from autopromptix.core.prompt_optimizer import build_request
from autopromptix.core.reports import render_reports
from autopromptix.core.storage import timestamp
from autopromptix.core.usage import Scope, working

CASES = [(f"q{n}", "yes") for n in range(6)]


def answer(text):
    return asyncio.run(ask_llm(use_prompt("Answer."), text))


@pytest.fixture
def function():
    @register(test_cases=CASES, auto_improve=False)
    def answering(text):
        return answer(text)

    return answering


@pytest.fixture
def alerts():
    found = []
    usage.budgets.add_alert_callback(lambda event, text, data: found.append((event, text, data)))
    yield found
    usage.budgets._callbacks.pop()


def run(func, **options):
    return test_runner.run(func._autopromptix_id, **options)


# Managing -------------------------------------------------------------------


def test_budgets_can_be_managed():
    budget = usage.budgets.add(5, unit="cost", period="month")
    assert (budget["warn_at"], budget["unknown_usage"], budget["function_id"]) == (0.8, "stop", "")
    changed = usage.budgets.change(budget["id"], amount=7, unknown_usage="allow")
    assert (changed["amount"], changed["unknown_usage"], changed["unit"]) == (7, "allow", "cost")
    (status,) = usage.budgets.status()
    assert status["description"] == "$7.00 per month for all functions"
    assert (status["spent"], status["state"]) == (0, "ok")
    assert usage.budgets.change(99, amount=1) is None
    assert usage.budgets.remove(budget["id"]) and not usage.budgets.remove(budget["id"])


@pytest.mark.parametrize("wrong", [
    {"amount": 0}, {"amount": -1}, {"amount": "5"}, {"amount": True}, {"amount": float("inf")},
    {"unit": "euros"}, {"period": "year"}, {"warn_at": 0}, {"warn_at": 1.1}, {"warn_at": None},
    {"function_id": 5}, {"unknown_usage": "ignore"}, {"unit": ["cost"]},
])  # fmt: skip
def test_wrong_budgets_are_refused(wrong):
    with pytest.raises(ValueError):
        usage.budgets.add(**{"amount": 1, **wrong})
    assert usage.budgets.status() == []


# Runs -----------------------------------------------------------------------


def test_a_budget_ends_a_run_in_the_middle(metered, function, alerts):
    provider = metered()
    usage.budgets.add(45, period="run")  # Three calls of 15 tokens.
    report = run(function)
    assert provider.asked == 3 and len(report.results) == 3
    assert report.incomplete and not report.passed and report.initial_score == 1
    assert "45 tokens per run" in report.stopped
    assert report.usage["tokens"] == 45
    assert any("Only 3 of 6 cases" in note for note in report.notes)
    assert report.versions[0]["incomplete"]
    assert [event for event, *_ in alerts] == ["budget.exceeded"]
    assert alerts[0][2]["run_id"] == report.run_id

    (saved,) = storage.get_runs(function._autopromptix_id)
    assert saved["incomplete"]
    assert storage.get_prompt_versions(function._autopromptix_id) == []
    # The next run starts anew, and an unfinished one is no measurement.
    assert run(function).usage["tokens"] == 45
    assert test_runner.get_function_performance(function._autopromptix_id)["total_runs"] == 0
    assert insights.timeline(function._autopromptix_id) == []
    for format in ("html", "md", "xml", "csv", "json"):
        assert render_reports([report.to_dict()], format)
    assert "STOPPED" in render_reports([report.to_dict()], "md")
    assert 'errors="1"' in render_reports([report.to_dict()], "xml")


def test_concurrent_cases_go_over_by_no_more_than_the_calls_in_flight(metered, function):
    provider = metered()
    usage.budgets.add(30, period="run")
    report = run(function, concurrency=3)
    assert 2 <= provider.asked <= 2 + 2
    assert report.incomplete and len(report.results) == provider.asked


def test_nothing_is_measured_when_the_budget_was_used_before(metered, function):
    metered()
    usage.budgets.add(15, period="day")
    run(function)
    provider = metered()
    report = run(function)
    assert provider.asked == 0 and report.results == [] and report.versions == []
    assert report.incomplete and report.initial_score == 0
    for format in ("html", "md", "xml", "csv", "json"):
        assert render_reports([report.to_dict()], format)


def test_a_function_that_swallows_the_error_does_not_get_a_score(metered):
    metered()

    @register(test_cases=CASES, auto_improve=False)
    def careful(text):
        try:
            return answer(text)
        except Exception:
            return "yes"

    usage.budgets.add(30)
    report = run(careful)
    assert report.incomplete and len(report.results) == 2


def test_the_judge_counts_and_its_missing_verdict_is_no_score(metered):
    metered(reply='{"score": 1}')

    @register(test_cases=CASES, auto_improve=False, scorer="llm")
    def judged(text):
        return answer(text)

    usage.budgets.add(45)
    report = run(judged)
    assert len(report.results) == 1 and report.usage["tokens"] == 45


def test_what_was_found_before_the_stop_is_kept(metered):
    metered(reply=lambda system, user: "yes" if "Good" in system else "no")

    @register(test_cases=CASES[:2], target_score=1.0)
    def improvable(text):
        return answer(text)

    # Two versions with two cases, both once more because the second leads, and half of a third.
    usage.budgets.add(135)
    report = run(improvable, prompts=["Good.", "Other."], auto_improve=False)
    assert report.stopped and not report.incomplete
    assert (report.initial_score, report.best_score, report.best_prompt) == (0, 1, "Good.")
    assert [v["incomplete"] for v in report.versions] == [False, False, True]
    prompts = {v["prompt"] for v in storage.get_prompt_versions(improvable._autopromptix_id)}
    assert prompts == {"Answer.", "Good."}


def test_the_improver_stops_too(metered):
    metered(reply="no")

    @register(test_cases=CASES[:2])
    def improvable(text):
        return answer(text)

    usage.budgets.add(30)
    report = run(improvable)
    assert report.stopped and not report.incomplete and len(report.versions) == 1


def test_a_function_that_reports_its_usage_itself_is_stopped():
    calls = []

    @register(test_cases=CASES, auto_improve=False)
    def direct(text):
        calls.append(text)
        report_usage(10, 5, model="sdk")
        return "yes"

    usage.budgets.add(30)
    report = run(direct)
    assert len(calls) == 2 and report.incomplete


def test_a_budget_that_cannot_see_the_calls_says_so():
    @register(test_cases=CASES, auto_improve=False)
    def silent(text):
        return "yes"

    usage.budgets.add(30)
    report = run(silent)
    assert report.passed and any("No LLM call was seen" in note for note in report.notes)


def test_budgets_for_one_function(metered, function):
    metered()

    @register(test_cases=CASES, auto_improve=False)
    def other(text):
        return answer(text)

    usage.budgets.add(15, function_id=function._autopromptix_id)
    assert run(function).incomplete
    assert not run(other).incomplete


def test_a_limit_for_several_runs(metered, function):
    metered()
    with usage.limit(max_tokens=120) as ledger:
        first, second = run(function), run(function)
    assert not first.stopped and second.incomplete
    assert len(second.results) == 2 and "set for this work" in second.stopped
    assert ledger.summary({})["tokens"] == 120
    assert not run(function).stopped


# Money ----------------------------------------------------------------------


def test_a_budget_in_money(metered, function):
    metered()
    usage.set_price("small", 100_000, 0)  # A dollar for each call.
    usage.budgets.add(2, unit="cost")
    report = run(function)
    assert len(report.results) == 2 and report.usage["cost"] == pytest.approx(2)


def test_a_model_without_a_price_is_not_even_asked(metered, function):
    provider = metered()
    budget = usage.budgets.add(2, unit="cost")
    report = run(function)
    assert provider.asked == 0 and "small has no price" in report.stopped
    usage.budgets.change(budget["id"], unknown_usage="allow")
    report = run(function)
    assert not report.stopped and provider.asked == 6
    assert any("counts too little" in note for note in report.notes)


def test_unknown_tokens_end_the_run_unless_allowed(metered, function):
    provider = metered(tokens=None)
    budget = usage.budgets.add(1000, period="day")
    report = run(function)
    assert provider.asked == 1 and "tokens of earlier calls are unknown" in report.stopped
    assert usage.budgets.status()[0]["state"] == "unknown"
    usage.budgets.change(budget["id"], unknown_usage="allow")
    assert not run(function).stopped


# Periods and alerts ---------------------------------------------------------


def test_ordinary_calls_are_neither_counted_nor_stopped(metered, function):
    metered()
    usage.budgets.add(1, period="day")
    for _ in range(3):
        assert function("q") == "yes"
    assert usage.budgets.status()[0]["spent"] == 0


def test_only_the_current_period_counts():
    row = {
        "model": "m", "purpose": "judge", "status": "ok", "calls": 1, "unknown": 0,
        "input_tokens": 100, "output_tokens": 0,
    }  # fmt: skip
    old = timestamp(timedelta(days=32))
    storage.backend.insert({"llm_usage": [{**row, "timestamp": old, "day": old[:10]}]})
    usage.budgets.add(100, period="day")
    usage.budgets.add(100, period="month")
    assert [b["spent"] for b in usage.budgets.status()] == [0, 0]
    storage.add_usage(row)
    assert [(b["spent"], b["state"]) for b in usage.budgets.status()] == [(100, "exceeded")] * 2


def test_each_alert_comes_once_for_a_period(metered, function, alerts):
    metered()
    budget = usage.budgets.add(100, period="month", warn_at=0.5)
    run(function)
    assert [event for event, *_ in alerts] == ["budget.warning"]
    assert "60% of the budget of 100 tokens per month" in alerts[0][1]
    run(function)
    run(function)
    assert [event for event, *_ in alerts] == ["budget.warning", "budget.exceeded"]
    # A changed budget is a new one.
    usage.budgets.change(budget["id"], amount=1)
    run(function)
    assert len(alerts) == 3


def test_several_servers_send_an_alert_once():
    usage.budgets.add(10, period="day")
    storage.add_usage({
        "model": "m", "purpose": "judge", "status": "ok", "calls": 1, "unknown": 0,
        "input_tokens": 100, "output_tokens": 0,
    })  # fmt: skip
    sent = []
    servers = [Budgets(storage) for _ in range(8)]
    for server in servers:
        server.add_alert_callback(lambda *alert: sent.append(alert))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda server: server.spent_more("f", []), servers))
    assert len(sent) == 1


def test_a_broken_alert_does_not_break_the_run(metered, function, caplog):
    metered()
    usage.budgets.add(200, warn_at=0.1)
    usage.budgets.add_alert_callback(lambda *_: 1 / 0)
    try:
        assert run(function).passed
    finally:
        usage.budgets._callbacks.pop()
    assert "A budget callback failed" in caplog.text


# Optimizer ------------------------------------------------------------------


def optimize(limit=None):
    usage.budgets.add(limit)
    return asyncio.run(PromptOptimizer().optimize(build_request("Write a poem")))


def test_an_optimization_keeps_what_it_has(metered):
    metered(reply='{"score": 0.5, "category": "general"}')
    result = optimize(80)
    assert "80 tokens per run" in result["stopped"]
    assert result["usage"]["tokens"] >= 80 and result["best_prompt"]
    assert {part["purpose"] for part in result["usage"]["by_purpose"]} == {"optimizer"}


def test_an_optimization_can_stop_at_any_call(metered):
    metered(reply='{"score": 0.5, "prompt": "Better"}')
    budget = usage.budgets.add(1)
    trials = []
    for calls in range(3, 20):
        usage.budgets.change(budget["id"], amount=15 * calls)
        result = asyncio.run(PromptOptimizer().optimize(build_request("Write a poem")))
        assert result["best_prompt"]
        assert result["usage"]["calls"] == calls or not result["stopped"]
        trials.append(len(result["all_trials"]))
    assert trials == sorted(trials) and not result["stopped"]


def test_an_optimization_without_any_result_fails(metered):
    metered()
    with pytest.raises(BudgetExceeded):
        optimize(1)


def test_work_outside_a_run_is_checked_against_periods(metered):
    metered()
    usage.budgets.add(15, period="day")
    with working(Scope(purpose="judge")):
        asyncio.run(ask_llm("s", "u"))
        with pytest.raises(BudgetExceeded):
            asyncio.run(ask_llm("s", "u"))


def test_generated_test_cases_count_and_stop(metered):
    provider = metered(reply='{"cases": [{"input": "a", "expected_output": "b"}]}')
    pool = TestDataPool("greetings", "Says hello")
    usage.budgets.add(1, period="run")  # It belongs to no run.
    usage.budgets.add(20, period="day")
    assert len(pool_assistant.generate(pool, 1)["cases"]) == 1
    (part,) = usage.statistics(1)["by_purpose"]
    assert (part["purpose"], part["calls"]) == ("test_data", 1)
    # Other wishes, since the reply to the same request comes from the cache.
    pool_assistant.generate(pool, 1, instructions="short")
    with pytest.raises(BudgetExceeded):
        pool_assistant.generate(pool, 1, instructions="long")
    assert provider.asked == 2


def test_a_lead_that_cannot_be_measured_again_is_not_adopted(metered):
    metered(reply=lambda system, user: "yes" if "Good" in system else "no")

    @register(test_cases=CASES[:2], target_score=1.0)
    def improvable(text):
        return answer(text)

    usage.budgets.add(75)
    report = run(improvable, prompts=["Good."], auto_improve=False)
    assert report.stopped and not report.improved and report.best_prompt == "Answer."
    assert any("no budget left to measure it again" in note for note in report.notes)
