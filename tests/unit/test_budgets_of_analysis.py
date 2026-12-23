"""Work that measures or explains with several LLM calls keeps to the budgets."""

import asyncio

import pytest

from autopromptix.core import (
    BudgetExceeded,
    ask_llm,
    explain_failures,
    prompt_comparison,
    refactoring,
    storage,
    test as register,
    test_runner,
    usage,
    use_prompt,
)

PROMPT = "Please answer every question politely. Please answer every question politely."


@pytest.fixture
def function_id():
    @register(test_cases=[("a", "yes"), ("b", "yes")], auto_improve=False)
    def answering(text):
        return asyncio.run(ask_llm(use_prompt(PROMPT), text))

    return answering._autopromptix_id


def purposes():
    return {part["purpose"]: part["calls"] for part in usage.statistics(1)["by_purpose"]}


def test_repeated_cases_count_every_attempt(metered, function_id):
    provider = metered()
    report = test_runner.run(function_id, repeat=3)
    assert provider.asked == report.usage["calls"] == 6
    assert report.versions[0]["input_tokens"] == 60
    # One case shows its average, like the time, so that runs can be compared.
    assert (report.results[0].input_tokens, report.results[0].output_tokens) == (10, 5)


def test_a_case_that_was_not_repeated_often_enough_is_left_out(metered, function_id):
    provider = metered()
    usage.budgets.add(60)  # Four calls: all of the first case and one of the second.
    report = test_runner.run(function_id, repeat=3)
    assert provider.asked == 4
    assert report.incomplete and [r.test_name for r in report.results] == ["case_1"]


def test_a_comparison_stops(metered, function_id):
    provider = metered()
    storage.save_prompt_version(function_id, "Other.", "user")
    usage.budgets.add(45)
    with pytest.raises(BudgetExceeded):
        prompt_comparison.compare(function_id, [1])
    assert provider.asked == 3 and purposes() == {"function": 3}
    assert storage.get_comparisons() == []


def test_refactoring_keeps_what_was_measured(metered, function_id):
    provider = metered(reply=lambda system, user: "yes" if "answer" in system.lower() else "{}")
    usage.budgets.add(75)  # The prompt in the code, one rewrite and half of the next.
    found = refactoring.test(function_id, use_llm=False)
    assert provider.asked == 5, found
    assert [step["kind"] for step in found["steps"]] == ["repetition"]
    assert found["changed"] and found["prompt"] == "Please answer every question politely."
    assert "stopped early" in found["notes"][-1]


def test_rewriting_and_explaining_have_a_purpose(metered, function_id):
    metered(reply=lambda system, user: "no" if system.startswith(("Please", "Answer")) else "{}")
    refactoring.test(function_id)
    assert purposes()["improver"] == 1
    report = test_runner.run(function_id)
    explain_failures(report.to_dict())
    assert purposes()["analysis"] == 1

    usage.budgets.add(1, period="day")
    findings, note = explain_failures({**report.to_dict(), "initial_prompt": "Changed."})
    assert findings and "budget" in note.lower()
    assert purposes()["analysis"] == 1
