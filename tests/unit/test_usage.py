"""Recording tokens, prices and statistics."""

import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest

from autopromptix.core import (
    ask_llm,
    report_usage,
    set_provider,
    storage,
    test as register,
    test_runner,
    usage,
    use_prompt,
)
from autopromptix.core.llm_integration import AnthropicProvider, GeminiProvider, LangChainProvider
from autopromptix.core.scorer import llm_judge_score
from autopromptix.core.storage import timestamp
from autopromptix.core.tokens import (
    CACHED,
    FAILED,
    Ledger,
    cost_of,
    format_cost,
    format_money,
    summarize,
)
from autopromptix.core.usage_advice import suggest
from autopromptix.core.usage_report import render_usage


def ask(text="hello"):
    return asyncio.run(ask_llm("system", text))


def rows(*by):
    return storage.get_usage(by or ("model", "purpose", "status"), "")


# Recording ------------------------------------------------------------------


def test_a_call_is_recorded_with_its_context(metered):
    metered()

    @register()
    def outer(text):
        return inner(text)

    @register()
    def inner(text):
        return ask(text)

    outer("hi")
    (row,) = rows("function_id", "purpose", "provider", "model", "status", "run_id")
    assert row["function_id"].endswith("outer")
    assert (row["purpose"], row["provider"], row["model"]) == ("call", "metered", "small")
    assert (row["status"], row["run_id"]) == ("ok", None)
    assert (row["input_tokens"], row["output_tokens"], row["calls"]) == (10, 5, 1)
    assert (row["unknown"], row["timed"]) == (0, 1) and row["duration"] > 0


def test_tokens_a_provider_does_not_tell_are_unknown_and_not_zero(metered):
    metered(tokens=None)
    ask()
    totals = usage.statistics()["totals"]
    assert (totals["calls"], totals["unknown_calls"]) == (1, 1)
    assert totals["tokens"] is totals["input_tokens"] is totals["cost"] is None
    assert not totals["cost_complete"]
    metered()
    ask()
    totals = usage.statistics()["totals"]
    assert (totals["tokens"], totals["unknown_calls"]) == (15, 1)


@pytest.mark.parametrize("value", [-1, True, "7", 1.5])
def test_nonsense_counts_as_unknown(value):
    report_usage(value, 3, model="m")
    (row,) = rows()
    assert (row["unknown"], row["input_tokens"], row["output_tokens"]) == (1, 0, 3)


def test_a_failed_call_is_counted_but_not_as_unknown(metered):
    def fail(*_):
        raise ConnectionError("no network")

    metered(reply=fail, tokens=None)
    with pytest.raises(ConnectionError):
        ask()
    totals = usage.statistics()["totals"]
    assert (totals["calls"], totals["failed_calls"], totals["unknown_calls"]) == (1, 1, 0)
    assert (totals["tokens"], totals["average_seconds"]) == (0, None)


def test_the_mock_provider_uses_nothing():
    ask()
    assert rows() == []


def test_replies_from_the_cache_are_saved_and_not_spent(metered, monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_CACHE", "memory")
    provider = metered()
    usage.set_price("small", 1, 2)
    for _ in range(3):
        assert ask() == "yes"
    assert provider.asked == 1
    totals = usage.statistics()["totals"]
    assert (totals["calls"], totals["tokens"]) == (1, 15)
    assert (totals["saved_calls"], totals["saved_tokens"]) == (2, 30)
    assert totals["saved_cost"] == pytest.approx(2 * totals["cost"])


def test_a_storage_problem_does_not_break_the_call(metered, monkeypatch, caplog):
    metered()
    monkeypatch.setattr(
        type(storage), "add_usage", lambda *_: (_ for _ in ()).throw(OSError("disk full"))
    )
    assert ask() == "yes"
    assert "disk full" in caplog.text


def test_concurrent_cases_are_kept_apart(metered):
    metered(tokens=lambda user: (int(user), 1), reply=lambda system, user: user)

    @register(test_cases=[(str(n), str(n)) for n in range(1, 21)], auto_improve=False)
    def echo(text):
        return ask(text)

    report = test_runner.run(echo._autopromptix_id, concurrency=8)
    assert [r.input_tokens for r in report.results] == list(range(1, 21))
    assert report.usage["input_tokens"] == sum(range(1, 21))
    assert report.usage["calls"] == 20
    stored = rows("test_name", "run_id", "purpose")
    assert {row["run_id"] for row in stored} == {report.run_id}
    assert {row["purpose"] for row in stored} == {"function"}
    assert {row["test_name"]: row["input_tokens"] for row in stored} == {
        f"case_{n}": n for n in range(1, 21)
    }


def test_a_ledger_counts_right_with_many_threads():
    ledger = Ledger()
    row = {
        "model": "m", "purpose": "function", "status": "ok", "calls": 1, "unknown": 0, "timed": 1,
        "duration": 0.5, "input_tokens": 2, "output_tokens": 1, "cached_tokens": None,
        "cache_write_tokens": None,
    }  # fmt: skip
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: ledger.add(row), range(2000)))
    assert ledger.summary({})["tokens"] == 6000


def test_each_purpose_is_told_apart(metered):
    def reply(system, user):
        if "original_prompt" in user or "improve" in system.lower():
            return json.dumps({"improved_prompt": "Better.", "reason": "r"})
        return '{"score": 0.5}'

    metered(reply=reply)

    @register(test_cases=[("a", "b")], scorer="llm", max_iterations=2)
    def judged(text):
        return asyncio.run(ask_llm(use_prompt("Do it."), text))

    report = test_runner.run(judged._autopromptix_id)
    purposes = {part["purpose"]: part["calls"] for part in report.usage["by_purpose"]}
    assert purposes["function"] >= 1 and purposes["judge"] >= 1 and purposes["improver"] >= 1
    assert sum(purposes.values()) == report.usage["calls"]
    # A version's tokens are those of the function alone.
    assert report.versions[0]["input_tokens"] == 10


# What the vendors report ----------------------------------------------------


def test_anthropic_reports_every_model_that_worked_on_the_request():
    def part(model, read, written, output):
        return SimpleNamespace(
            model=model, input_tokens=100, output_tokens=output, cache_read_input_tokens=read,
            cache_creation_input_tokens=written,
        )  # fmt: skip

    whole = part("second", None, None, 7)
    whole.iterations = [part("first", 20, 3, 0), part("second", None, None, 7)]
    AnthropicProvider._report(whole)
    found = {row["model"]: row for row in rows()}
    assert found["first"]["input_tokens"] == 123
    assert (found["first"]["cached_tokens"], found["first"]["cache_write_tokens"]) == (20, 3)
    assert (found["second"]["input_tokens"], found["second"]["output_tokens"]) == (100, 7)


def gemini(**values):
    names = ("prompt", "tool_use_prompt", "candidates", "thoughts", "cached_content", "total")
    return SimpleNamespace(**{f"{name}_token_count": values.get(name) for name in names})


def test_gemini_counts_thoughts_as_output():
    GeminiProvider._report(gemini(prompt=10, candidates=5, thoughts=20, cached_content=4, total=35))
    GeminiProvider._report(gemini(prompt=10, candidates=5, thoughts=1))
    (row,) = rows()
    assert (row["input_tokens"], row["output_tokens"], row["cached_tokens"]) == (20, 31, 4)
    GeminiProvider._report(gemini(prompt=10))
    GeminiProvider._report(None)
    (row,) = rows()
    assert (row["calls"], row["unknown"]) == (3, 1)


@pytest.mark.parametrize("metadata, unknown", [
    ({"input_tokens": 9, "output_tokens": 2, "input_token_details": {"cache_read": 4}}, 0),
    (None, 1),
])  # fmt: skip
def test_langchain(metadata, unknown):
    pytest.importorskip("langchain_core")

    class Chat:
        async def ainvoke(self, messages, **kwargs):
            return SimpleNamespace(content="fine", usage_metadata=metadata)

    provider = LangChainProvider.__new__(LangChainProvider)
    provider.chat_model, provider.model = Chat(), "chain"
    set_provider(provider)
    assert ask() == "fine"
    (row,) = rows()
    assert row["unknown"] == unknown
    if metadata:
        assert (row["input_tokens"], row["output_tokens"], row["cached_tokens"]) == (9, 2, 4)


# Prices ---------------------------------------------------------------------


def tokens(**values):
    row = dict.fromkeys(
        ("input_tokens", "output_tokens", "cached_tokens", "cache_write_tokens", "calls",
         "unknown", "timed", "duration"), 0,
    )  # fmt: skip
    return {**row, "model": "m", "status": "ok", **values}


def price(**values):
    return {
        "input_price": 2, "output_price": 10, "cached_input_price": None,
        "cache_write_price": None, **values,
    }  # fmt: skip


def test_cost():
    million = 1_000_000
    plain = tokens(input_tokens=million, output_tokens=million)
    assert cost_of(plain, price()) == 12
    assert cost_of(plain, None) is None
    cached = tokens(input_tokens=million, cached_tokens=million)
    assert cost_of(cached, price()) == 2
    assert cost_of(cached, price(cached_input_price=0.5)) == 0.5
    written = tokens(input_tokens=million, cache_write_tokens=million)
    assert cost_of(written, price()) is None
    assert cost_of(written, price(cache_write_price=3)) == 3


def test_a_cost_that_is_only_partly_known():
    known, unknown = tokens(input_tokens=500_000, calls=1), tokens(input_tokens=1, model="x")
    summary = summarize([known, unknown], {"m": price()})
    assert (summary["cost"], summary["cost_complete"]) == (1, False)
    assert format_cost(summary) == "at least $1.00"
    assert format_cost(summarize([unknown], {})) == "cost unknown"
    free = price(input_price=0, output_price=0)
    assert format_cost(summarize([tokens(unknown=1)], {"m": free})) == "$0.00"
    assert format_cost(summarize([], {})) == "$0.00"
    assert [format_money(a) for a in (0.00001, 0.0123, 1234.5)] == [
        "<$0.0001", "$0.0123", "$1,234.50",
    ]  # fmt: skip


def test_prices_are_checked_and_apply_to_the_past(metered):
    metered()
    ask()
    assert usage.statistics()["models_without_price"] == ["small"]
    usage.set_price(" small ", 100, 200)
    usage.set_price("small", 1000, 2000, 1)
    statistics = usage.statistics()
    assert statistics["totals"]["cost"] == pytest.approx(0.02)
    assert statistics["models_without_price"] == []
    assert usage.prices()["small"]["cached_input_price"] == 1
    for wrong in (("", 1, 1), (None, 1, 1), ("m", -1, 1), ("m", 1, None), ("m", "1", 1),
                  ("m", float("nan"), 1), ("m", True, 1), ("m", 1, 1, -2)):  # fmt: skip
        with pytest.raises(ValueError):
            usage.set_price(*wrong)
    assert usage.remove_price("small") and not usage.remove_price("small")


# Statistics -----------------------------------------------------------------


def test_statistics_by_day_model_function_and_purpose():
    report_usage(10, 1, model="a")
    report_usage(20, 2, model="b")
    old = timestamp(timedelta(days=40))
    row = {**tokens(input_tokens=5, calls=1, model="a"), "purpose": "judge", "function_id": "f"}
    storage.backend.insert({"llm_usage": [{**row, "timestamp": old, "day": old[:10]}]})
    month = usage.statistics(30)
    assert [entry["model"] for entry in month["by_model"]] == ["b", "a"]
    assert len(month["by_day"]) == 1 and month["totals"]["tokens"] == 33
    everything = usage.statistics(60)
    assert [entry["day"] for entry in everything["by_day"]] == sorted((old[:10], timestamp()[:10]))
    assert {entry["purpose"] for entry in everything["by_purpose"]} == {"call", "judge"}
    assert usage.statistics(60, "f")["totals"]["tokens"] == 5
    assert month["until"] == timestamp()[:10]


def test_all_that_one_call_asked_is_one_entry(metered):
    metered()

    @register()
    def twice(text):
        ask(text)
        return ask(text + "!")

    twice("a")
    twice("b")
    ask("alone")
    usage.set_price("small", 1000, 1000)
    found = usage.calls()
    assert [entry["calls"] for entry in found["calls"]] == [1, 2, 2] and not found["more"]
    alone, newest, _ = found["calls"]
    assert alone["function_id"] is None and newest["function_id"].endswith("twice")
    assert newest["tokens"] == 2 * alone["tokens"] and newest["cost"] == 2 * alone["cost"]
    assert newest["models"] == ["small"] and newest["seconds"] >= 0
    assert len({entry["id"] for entry in found["calls"]}) == 3
    assert len(usage.calls(function_id=newest["function_id"])["calls"]) == 2
    assert usage.calls(limit=2) == {"calls": found["calls"][:2], "more": True}


def test_a_test_run_has_an_entry_for_each_case_and_for_each_score(metered):
    metered(reply='{"score": 0.5}')

    @register(test_cases=[("a", "x"), ("b", "x")], scorer="llm", auto_improve=False)
    def twice(text):
        ask(text)
        return ask(text + "!")

    test_runner.run(twice._autopromptix_id)
    found = usage.calls()["calls"]
    assert sorted((entry["purpose"], entry["calls"]) for entry in found) == [
        ("function", 2), ("function", 2), ("judge", 1), ("judge", 1)
    ]  # fmt: skip
    assert all(entry["run_id"] for entry in found)


def test_a_score_is_one_entry_however_often_it_asks(metered):
    metered(reply='{"score": 0.5}')

    def twice(output, expected):
        return (llm_judge_score(output, expected) + llm_judge_score(output, expected)) / 2

    @register(test_cases=[("a", "x")], scorer=twice, auto_improve=False)
    def judged(text):
        return ask(text)

    test_runner.run(judged._autopromptix_id)
    found = usage.calls()["calls"]
    assert [(e["purpose"], e["calls"]) for e in found] == [("judge", 2), ("function", 1)]


def test_calls_with_failed_unknown_cached_and_old_requests(monkeypatch):
    base = {**tokens(calls=1, model="a"), "purpose": "call", "function_id": "f"}

    def add(**row):
        now = timestamp()
        storage.backend.insert({"llm_usage": [{"timestamp": now, "day": now[:10], **base, **row}]})

    old = timestamp(timedelta(days=40))
    add(timestamp=old, day=old[:10], call_id="old")
    add()  # From before the calls were told apart.
    add()
    add(call_id="x", input_tokens=5, output_tokens=1, timed=1, duration=2.0)
    add(call_id="x", status=FAILED, input_tokens=None, output_tokens=None)
    add(call_id="y", unknown=1, input_tokens=None, output_tokens=None)
    add(call_id="z", status=CACHED, input_tokens=7, output_tokens=1, model=None)
    cached, unknown, failed, *others = usage.calls(30)["calls"]
    assert (cached["calls"], cached["saved_calls"], cached["seconds"]) == (0, 1, None)
    assert cached["models"] == []
    assert unknown["tokens"] is None and unknown["cost"] is None
    assert (failed["calls"], failed["failed_calls"], failed["tokens"]) == (2, 1, 6)
    assert failed["seconds"] is None  # Nobody knows how long the failed one took.
    assert len(others) == 2 and len(usage.calls(60)["calls"]) == 6
    assert usage.calls(30, "g") == {"calls": [], "more": False}

    # Of the call that made the oldest request that is read, a part may be missing.
    monkeypatch.setattr(sys.modules[type(usage).__module__], "MAX_REQUESTS", 3)
    found = usage.calls(30)
    assert [entry["id"] for entry in found["calls"]] == ["z", "y"] and found["more"]
    add(call_id="y")
    found = usage.calls(30)
    assert [entry["id"] for entry in found["calls"]] == ["z"] and found["more"]


def test_reports_escape_what_comes_from_outside():
    report_usage(10, 1, model="=<b>|x")
    statistics = usage.statistics()
    advice = [{"function_id": "f<i>", "message": "a|b", "kind": "k", "run_id": "r"}]
    text = render_usage(statistics, advice, "html")
    assert "<b>" not in text and "&lt;b&gt;" in text and "f&lt;i&gt;" in text
    assert "'=<b>|x" in render_usage(statistics, advice, "csv")
    markdown = render_usage(statistics, advice, "md")
    assert "## Suggestions" in markdown and "a\\|b" in markdown
    assert json.loads(render_usage(statistics, advice, "json"))["suggestions"] == advice
    with pytest.raises(ValueError, match="Unknown report format"):
        render_usage(statistics, advice, "pdf")


# Suggestions ----------------------------------------------------------------


def version(name="v0", score=0.9, used=(1000, 100), **values):
    return {
        "version": name, "score": score, "scoring_errors": 0, "parameters": {},
        "input_tokens": used[0], "output_tokens": used[1], "cost": None, **values,
    }  # fmt: skip


def result(number, seconds=1.0, name="v0", output=10, **values):
    return {
        "test_name": f"c{number}", "prompt_version": name, "success": True, "duration": seconds,
        "output_tokens": output, **values,
    }  # fmt: skip


def advise(monkeypatch, **run):
    run = {"run_id": "r", "versions": [version()], "results": [], **run}
    monkeypatch.setattr(type(storage), "get_run_reports", lambda *_, **__: [run])
    return {entry["kind"]: entry["message"] for entry in suggest(storage, "f")}


def test_a_version_with_fewer_tokens(monkeypatch):
    cheap = version("v1", 0.89, (500, 50), cost=0.5)
    found = advise(monkeypatch, versions=[version(cost=1.0), cheap])
    assert "50% fewer tokens" in found["fewer_tokens"] and "$0.50" in found["fewer_tokens"]
    for useless in (version("v1", 0.5, (1, 1)), version("v1", 0.9, (990, 100)),
                    version("v1", used=(None, None)), {**cheap, "incomplete": True}):  # fmt: skip
        assert advise(monkeypatch, versions=[version(), useless]) == {}


def test_a_gain_that_costs_a_lot(monkeypatch):
    found = advise(monkeypatch, versions=[version(), version("v1", 0.91, (3000, 300))])
    assert "200% more tokens" in found["expensive_gain"]


def test_a_faster_version(monkeypatch):
    results = [result(n, 3) for n in range(3)] + [result(n, 1, "v1") for n in range(3)]
    versions = [version(), version("v1")]
    assert "1.0 s instead of 3.0 s" in advise(
        monkeypatch, versions=versions, results=results
    )["faster"]
    # Replies from the cache say nothing about the time.
    results[4]["cached"] = True
    assert advise(monkeypatch, versions=versions, results=results) == {}


def test_slow_cases(monkeypatch):
    results = [result(n) for n in range(5)] + [result(9, 8, output=500)]
    message = advise(monkeypatch, results=results)["slow_cases"]
    assert "c9 (8.0 s)" in message and "500 tokens" in message


def test_a_costly_judge(monkeypatch):
    spent = {"tokens": 100, "by_purpose": [{"purpose": "judge", "tokens": 80}]}
    assert "80% of the run's tokens" in advise(monkeypatch, usage=spent)["costly_judge"]


def test_no_suggestions_without_a_complete_run(monkeypatch):
    assert suggest(storage) == []
    assert advise(monkeypatch, incomplete=True) == {}
    assert advise(monkeypatch, versions=[version(scoring_errors=1)]) == {}
