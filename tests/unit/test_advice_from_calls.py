"""Suggestions that come from ordinary calls and from comparisons of models."""

from datetime import timedelta

import pytest

from autopromptix.core import storage
from autopromptix.core.storage import timestamp
from autopromptix.core.usage_advice import suggest

SPENT = {
    "function_id": "f", "purpose": "call", "status": "ok", "model": "m", "calls": 60, "unknown": 0,
    "timed": 60, "duration": 60.0, "input_tokens": 6000, "output_tokens": 600, "cached_tokens": 0,
    "cache_write_tokens": 0, "provider": "openai",
}  # fmt: skip


def calls(count=60, text=lambda number: number, seconds=1.2, when=timestamp(), success=True):
    storage.backend.insert({"test_executions": [
        {"timestamp": when, "function_id": "f", "args": f'["{text(n)}"]', "kwargs": "{}",
         "result": '"x"', "execution_time": seconds, "success": success}
        for n in range(count)
    ]})  # fmt: skip


def advice(**used):
    storage.add_usage({**SPENT, **used})
    return {entry["kind"]: entry["message"] for entry in suggest(storage)}


def test_repeated_calls(monkeypatch):
    calls(text=lambda number: number % 30)
    message = advice()["repeated_calls"]
    assert "50% of the last 60 calls" in message and "about 3,300 tokens" in message
    monkeypatch.setenv("AUTOPROMPTIX_CACHE", "memory")
    assert "repeated_calls" not in {entry["kind"] for entry in suggest(storage)}


def test_calls_that_the_cache_would_not_answer():
    calls(30, when=timestamp(timedelta(days=3)))
    calls(30)
    assert advice() == {}


def test_replies_from_the_cache_mean_that_it_is_on():
    calls(text=lambda _: "same")
    storage.add_usage({**SPENT, "status": "cached", "calls": 5})
    assert advice() == {}


def test_long_input_without_the_providers_cache():
    calls()
    assert "3,000 tokens on average, and 0%" in advice(input_tokens=180_000)["long_input"]


def test_long_input_from_the_providers_cache():
    calls()
    assert advice(input_tokens=180_000, cached_tokens=90_000) == {}


def test_unknown_tokens_are_not_taken_for_none():
    calls(text=lambda _: "same")
    message = advice(input_tokens=180_000, unknown=1)
    assert set(message) == {"repeated_calls"} and "tokens" not in message["repeated_calls"]


def test_time_that_is_not_spent_on_the_llm():
    calls(seconds=4)
    assert "takes 4.0 s on average, but only 1.0 s" in advice()["slow_code"]


def test_requests_one_after_the_other():
    calls(seconds=3)
    message = advice(calls=180, timed=180, duration=170.0)["calls_in_turn"]
    assert "3.0 times on average" in message and "2.8 of its 3.0 s" in message


@pytest.mark.parametrize("used", [
    {"calls": 180, "timed": 180, "duration": 400.0},  # At the same time already.
    {"timed": 30},  # Not every request was timed.
    # Half of the time goes elsewhere, so the requests may well run at the same time.
    {"calls": 120, "timed": 120, "duration": 120.0},
    # The rest of its time was spent in requests that belong to the function that called it.
    {"calls": 12, "timed": 12, "duration": 12.0},
])  # fmt: skip
def test_no_advice_about_the_time(used):
    calls(seconds=3)
    assert advice(**used) == {}


def test_the_time_of_failed_requests_is_unknown():
    calls(seconds=11)
    storage.add_usage({**SPENT, "status": "error", "timed": 0, "duration": None})
    assert advice() == {}


def test_different_objects_with_the_same_text_are_not_repeated():
    class Document:
        def __repr__(self):
            return "<Document>"

    for _ in range(60):
        storage.log_execution("f", (Document(),), {}, "x", 1.0)
    assert advice() == {}


def test_the_cache_does_not_help_a_function_that_uses_an_sdk():
    calls(text=lambda _: "same")
    assert advice(provider=None) == {}


def test_a_provider_that_does_not_tell_what_it_had_cached():
    calls()
    assert advice(input_tokens=180_000, cached_tokens=None) == {}


def test_runs_with_the_mock_give_no_advice():
    report = {
        "run_id": "r", "function_id": "f", "initial_score": 0.5, "best_score": 1, "case_count": 3,
        "target_score": 1, "is_mock": True, "results": [], "versions": [
            {"version": version, "score": score, "scoring_errors": 0, "parameters": {},
             "input_tokens": tokens, "output_tokens": 0}
            for version, score, tokens in (("v0", 0.5, 1000), ("v1", 1, 100))
        ],
    }  # fmt: skip
    storage.save_run(report)
    assert suggest(storage, "f") == []
    storage.save_run({**report, "run_id": "r2", "is_mock": False})
    assert [entry["kind"] for entry in suggest(storage, "f")] == ["fewer_tokens"]


def test_few_calls_or_none_with_an_llm_say_nothing():
    calls(49, text=lambda _: "same")
    assert advice() == {}
    calls(49, text=lambda _: "same")
    storage.backend.delete("llm_usage", {"function_id": "f"})
    assert suggest(storage) == []
    # What test runs used does not belong to the calls.
    assert advice(purpose="function") == {}


def compare(*variants, **values):
    shown = {"errors": 0, "scoring_errors": 0, "average_seconds": 1.0, "cached": False, "cost": 1.0}
    storage.save_comparison({
        "comparison_id": "c", "function_id": "g", "is_mock": False, "case_count": 10, **values,
        "variants": [{**shown, "label": f"model {n}", **v} for n, v in enumerate(variants)],
    })  # fmt: skip
    return {entry["kind"]: entry["message"] for entry in suggest(storage)}


def test_a_model_that_is_as_good_for_less():
    found = compare({"score": 0.9}, {"score": 0.89, "cost": 0.2, "average_seconds": 0.3})
    assert '"model 1" scores 0.89 and "model 0" 0.90, for $0.20 instead of $1.00' in found[
        "cheaper_variant"
    ]
    assert "in 0.3 s instead of 1.0 s" in found["faster_variant"]
    assert {entry["run_id"] for entry in suggest(storage)} == {None}


@pytest.mark.parametrize("other, values", [
    ({"score": 0.5}, {}),
    ({"score": 0.9, "errors": 1}, {}),
    ({"score": 0.9, "cost": None, "cached": True}, {}),
    ({"score": 0.9}, {"is_mock": True}),
    ({"score": 0.9}, {"case_count": 4}),
    # Nothing to change: this is what the code does.
    ({"score": 0.9, "in_code": True, "model": None}, {}),
])  # fmt: skip
def test_comparisons_that_do_not_show_it(other, values):
    cheap = {"cost": 0.2, "average_seconds": 0.3}
    assert compare({"score": 0.9}, {**cheap, **other}, **values) == {}


def test_a_comparison_from_before_this_version():
    old = {"label": "a", "score": 1, "errors": 0, "scoring_errors": 0, "average_seconds": 1}
    # Nobody knows whether the cache answered the second one.
    fast = {**old, "label": "b", "average_seconds": 0}
    storage.save_comparison({"comparison_id": "c", "function_id": "g", "is_mock": False,
                             "case_count": 9, "variants": [old, fast]})  # fmt: skip
    assert suggest(storage) == []


def test_a_real_comparison_knows_its_cost(metered, monkeypatch):
    import asyncio

    from autopromptix.core import ask_llm, prompt_comparison, usage, use_prompt
    from autopromptix.core import comparison as module
    from autopromptix.core import test as register

    @register(test_cases=[(str(n), "yes") for n in range(5)])
    def answer(text):
        return asyncio.run(ask_llm(use_prompt("Answer"), text))

    small, large = metered(), metered()
    large.model = "large"
    monkeypatch.setattr(module, "provider_for", {"small": small, "large": large}.get)
    usage.set_price("small", 1, 1)
    usage.set_price("large", 10, 10)
    result = prompt_comparison.compare(answer._autopromptix_id, models=["large", "small"])
    assert [v["cost"] for v in result["variants"]] == pytest.approx([75e-5, 75e-6])
    assert "cheaper_variant" in {entry["kind"] for entry in suggest(storage)}
