"""Test cases that are proposed from the recorded calls of a function."""

import json
import sys
import time
from collections import namedtuple
from datetime import date
from decimal import Decimal

import pytest

from autopromptix.core import TestDataPool as Pool
from autopromptix.core import pool_assistant, storage, use_prompt
from autopromptix.core import test as register
from autopromptix.core import test_data_manager as manager
from autopromptix.core.decorators import get_test_registry
from autopromptix.core.pool_assistant import _PERSONAL, classify_by_rules
from autopromptix.core.pool_files import add_case
from autopromptix.core.test_data_pool import TestCase


def inputs(proposal):
    return [case["input"] for case in proposal["cases"]]


@pytest.fixture
def pool():
    return Pool("calls")


def test_calls_become_cases_that_a_test_run_can_repeat(pool):
    @register(test_data_pool="calls", auto_improve=False)
    def join(first, second="b", *, prompt="Join", sep=" "):
        return first + sep + second

    join("a")
    join("a", second="c", prompt="Join them")
    join("a", "c", sep="-")
    proposal = pool_assistant.from_calls(pool)
    assert inputs(proposal) == [
        {"first": "a", "second": "c", "sep": "-"}, "a", {"first": "a", "second": "c"},
    ]  # fmt: skip
    assert [case["expected_output"] for case in proposal["cases"]] == ["a-c", "a b", "a c"]
    assert proposal["cases"][0]["tags"] == ["from-calls"]
    assert pool.total_cases == 0

    for case in proposal["cases"]:
        add_case(pool, case)
    manager.create_pool(pool)
    from autopromptix.core import test_runner

    report = test_runner.run(join._autopromptix_id).to_dict()
    assert report["passed"] and [r["success"] for r in report["results"]] == [True] * 3
    assert [r["actual_output"] for r in report["results"]] == ["a-c", "a b", "a c"]
    # What the pool holds is not proposed again.
    again = pool_assistant.from_calls(pool)
    assert again["cases"] == [] and "already there" in again["message"]


def test_an_object_as_the_only_argument(pool):
    @register(test_data_pool="calls")
    def size(order):
        return len(order)

    size({"id": 1})
    size([1, 2])
    assert inputs(pool_assistant.from_calls(pool)) == [[1, 2], {"order": {"id": 1}}]


def test_the_name_of_the_only_argument_is_kept_if_it_matters(pool):
    @register(test_data_pool="calls", auto_improve=False)
    def greet(text="hello", lang="en"):
        return f"{text}/{lang}"

    greet(lang="de")
    greet(text="hi")
    proposal = pool_assistant.from_calls(pool)
    assert inputs(proposal) == ["hi", {"lang": "de"}]
    for case in proposal["cases"]:
        add_case(pool, case)
    manager.create_pool(pool)
    from autopromptix.core import test_runner

    report = test_runner.run(greet._autopromptix_id).to_dict()
    assert [r["actual_output"] for r in report["results"]] == ["hi/en", "hello/de"]


def test_a_function_that_changes_its_arguments(pool):
    @register(test_data_pool="calls")
    def chat(messages):
        messages.append({"role": "assistant", "content": "hi"})
        return "hi"

    chat([{"role": "user", "content": "yo"}])
    assert inputs(pool_assistant.from_calls(pool)) == [[{"role": "user", "content": "yo"}]]


def test_arguments_without_names(pool):
    @register(test_data_pool="calls")
    def join(first, second="b", /):
        return first + second

    join("a")
    join("a", "c")
    proposal = pool_assistant.from_calls(pool)
    assert inputs(proposal) == ["a"] and "1 calls were left out" in proposal["message"]


def test_an_answer_that_is_an_object_expects_nothing(pool):
    @register(test_data_pool="calls")
    def answer(text):
        return object()

    answer("Ann")
    [case] = pool_assistant.from_calls(pool)["cases"]
    assert case["expected_output"] is None and case["type"] == "test_cases"


def test_long_texts_without_spaces_take_no_minutes(pool):
    started = time.perf_counter()
    for text in ("a" * 50_000, "0f" * 25_000, "\n" * 50_000, "x" + "\n" * 50_000):
        classify_by_rules(TestCase(id="", input=text))
        assert not _PERSONAL.search(text)
    assert time.perf_counter() - started < 5


def test_methods_and_objects_without_a_value(pool):
    @register(test_data_pool="calls")
    def show(thing):
        return "x"

    show(object())
    show("text")
    proposal = pool_assistant.from_calls(pool)
    assert inputs(proposal) == ["text"] and "1 calls were left out" in proposal["message"]

    module = sys.modules[__name__]
    try:
        class Greeter:
            def __str__(self):  # Recorded without an address.
                return "greeter"

            @register(test_data_pool="greeter")
            def greet(self, name):
                return f"Hi {name}"

        Greeter.__qualname__ = "Greeter"
        Greeter.greet.__qualname__ = "Greeter.greet"
        entry = get_test_registry()[Greeter.greet._autopromptix_id]["function"]
        entry.__qualname__ = "Greeter.greet"
        module.Greeter = Greeter
        Greeter().greet("Ann")
        assert inputs(pool_assistant.from_calls(Pool("greeter"))) == ["Ann"]
    finally:
        del module.Greeter


def test_errors_come_first_and_expect_nothing(pool):
    @register(test_data_pool="calls")
    def half(text):
        return 10 // len(text)

    for text in ("", "one", "two", "three"):
        try:
            half(text)
        except ZeroDivisionError:
            pass
    first = pool_assistant.from_calls(pool, 2)["cases"]
    assert [case["input"] for case in first] == ["", "three"]
    assert first[0]["expected_output"] is None and first[0]["type"] == "edge_cases"
    assert first[0]["description"] == "Raised ZeroDivisionError"
    assert inputs(pool_assistant.from_calls(pool, only_failed=True)) == [""]


def test_different_kinds_before_more_of_the_same(pool):
    @register(test_data_pool="calls")
    def answer(text):
        return "ok"

    answer("What is the capital of this country?")
    answer('{"a": 1}')
    for number in range(30):
        answer(f"The usual long sentence with a word {'x' * number}")
    found = inputs(pool_assistant.from_calls(pool, 3))
    assert "What is the capital of this country?" in found and '{"a": 1}' in found


def test_personal_data_is_pointed_out(pool):
    @register(test_data_pool="calls")
    def answer(text):
        return "ok"

    answer("Write to someone@example.com")
    answer("Call 010-1234-5678")
    answer("Order 12 cups")
    assert "2 seem to hold an e-mail address" in pool_assistant.from_calls(pool)["message"]


@pytest.mark.parametrize("reply", ["Ask ann@example.com", {"phone": "010-1234-5678"}])
def test_personal_data_in_an_answer_is_pointed_out(pool, reply):
    @register(test_data_pool="calls")
    def answer(text):
        return reply

    answer("Who helps me?")
    assert "1 seem to hold an e-mail address" in pool_assistant.from_calls(pool)["message"]


def test_arguments_that_were_recorded_as_text_only(pool):
    @register(test_data_pool="calls")
    def year(day, prices=(), *, prompt="p"):
        return str(day)[:4]

    year(date(2026, 1, 2))
    year(day=date(2026, 1, 3))
    year("2026-01-04", prices=[{"apple": Decimal("1.5")}])
    for changed in ({1: "one"}, float("nan"), [namedtuple("Price", "amount")(1)]):
        year("2026-01-04", prices=changed)
    nested = {}
    for _ in range(700):  # JSON knows it, but nobody can look at all of it.
        nested = {"a": nested}
    year("2026-01-04", prices=nested)
    year("2026-01-05", prices=(1, 2.5, None))
    proposal = pool_assistant.from_calls(pool)
    assert inputs(proposal) == [{"day": "2026-01-05", "prices": [1, 2.5, None]}]
    assert "7 calls were left out" in proposal["message"]

    # Without the function, too. And a call from before this was recorded is taken as it is.
    storage.log_execution("app.days", (date(2026, 1, 2),), {}, "x")
    storage.backend.insert({"test_executions": [{
        "timestamp": "2026-01-01 00:00:00", "function_id": "app.days", "args": '["2026-01-06"]',
        "kwargs": "{}", "result": '"x"', "success": True,
    }]})  # fmt: skip
    assert inputs(pool_assistant.from_calls(Pool("days"))) == ["2026-01-06"]


def test_functions_that_are_not_loaded():
    storage.log_execution("app.tickets", ("one",), {}, "A")
    storage.log_execution("app.tickets", (), {"text": "two", "kind": 1}, "B")
    storage.log_execution("app.tickets", ("three", 1), {}, "C")
    proposal = pool_assistant.from_calls(Pool("tickets"))
    assert inputs(proposal) == [{"text": "two", "kind": 1}, "one"]
    assert "Load the function" in proposal["message"]
    # The prompt is no part of the input.
    storage.log_execution("app.old", (), {"text": "x", "system_prompt": "OLD"}, "A")
    assert inputs(pool_assistant.from_calls(Pool("old"))) == [{"text": "x"}]

    storage.log_execution("other.tickets", ("one",), {}, "A")
    with pytest.raises(ValueError, match="Choose a function: app.tickets, other.tickets"):
        pool_assistant.from_calls(Pool("tickets"))
    assert len(pool_assistant.from_calls(Pool("tickets"), function_id="other.tickets")["cases"])
    with pytest.raises(ValueError, match="No function uses the pool"):
        pool_assistant.from_calls(Pool("unknown"))
    with pytest.raises(ValueError, match="between 1 and"):
        pool_assistant.from_calls(Pool("tickets"), 0)


def test_a_function_with_other_arguments_than_before(pool):
    @register(test_data_pool="calls")
    def answer(text):
        return use_prompt("p") and "ok"

    storage.log_execution(answer._autopromptix_id, ("a", "b"), {}, "x")
    assert "left out" in pool_assistant.from_calls(pool)["message"]


def test_command_and_api(capsys, tmp_path, monkeypatch):
    from autopromptix.api import create_app
    from autopromptix.cli import main

    storage.log_execution("app.names", ("Ann",), {}, "Hi Ann")
    storage.log_execution("app.names", ("Bob",), {}, "ValueError('x')", success=False)
    manager.create_pool(Pool("names"))
    assert main(["pool", "from-calls", "names"]) == 0
    output, error = capsys.readouterr()
    assert [json.loads(line)["input"] for line in output.splitlines()] == ["Bob", "Ann"]
    assert "Nothing was stored" in error
    path = tmp_path / "new.jsonl"
    assert main(["pool", "from-calls", "names", "--failed", "--output", str(path)]) == 0
    assert "Bob" in path.read_text(encoding="utf-8") and "Ann" not in path.read_text("utf-8")
    monkeypatch.setattr("builtins.input", lambda _: "a")
    assert main(["pool", "from-calls", "names", "--review"]) == 0
    assert [case.input for case in manager.load_pool("names").all_cases] == ["Ann", "Bob"]
    assert manager.get_versions("names", 1)[0]["note"] == "Cases from calls accepted: 2"

    client, url = create_app().test_client(), "/api/test-pools/names/from-calls"
    storage.log_execution("app.names", ("Cid",), {}, "Hi Cid")
    body = client.post(url, json={"count": 5}).json
    assert inputs(body) == ["Cid"] and body["version"] == 2
    assert client.post(url, json={"only_failed": True}).json["cases"] == []
    for wrong in ({"count": True}, {"count": 99}, {"only_failed": 1}, {"other": 1}):
        assert client.post(url, json=wrong).status_code == 400
    assert client.post("/api/test-pools/none/from-calls", json={}).status_code == 404
