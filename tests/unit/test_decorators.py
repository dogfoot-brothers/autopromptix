"""What can be decorated, and that it still behaves like the original."""

import asyncio
import functools
import importlib
import json
import sys

import pytest

from autopromptix import autopromptix
from autopromptix.core import (
    get_function_metadata,
    get_test_registry,
    prompt_template,
    storage,
    test as register,
    test_context as registry_context,
    test_runner,
    use_param,
    use_prompt,
)

CASES = [("a", "a")]


def run(func, **options):
    return test_runner.run(func._autopromptix_id, **{"auto_improve": False, **options})


def history(func):
    """Logged calls, oldest first, as (result, success)."""
    calls = storage.get_execution_history(func._autopromptix_id)
    return [(json.loads(call["result"]), bool(call["success"])) for call in reversed(calls)]


@pytest.fixture
def from_template(tmp_path):
    path = tmp_path / "prompt.yaml"
    path.write_text("prompt: From the file.")
    return prompt_template(str(path))


METHODS = '''
from autopromptix.core import test, use_prompt


class Bot:
    def __init__(self):
        self.seen = []

    @test(test_cases=[("a", "a"), ("b", "b")])
    def method(self, text):
        self.seen.append(text)
        return "".join(self.seen)

    @test(test_cases=[("q", "good")])
    async def improvable(self, text):
        return "good" if "Never guess" in use_prompt("Answer.") else "bad"

    @test(test_cases=[("a", "a")])
    @classmethod
    def class_above(cls, text):
        return text if cls is Bot else "wrong class"

    @classmethod
    @test(test_cases=[("a", "a")])
    def class_below(cls, text):
        return text if cls is Bot else "wrong class"

    @test(test_cases=[("a", "a")])
    @staticmethod
    def static_above(text):
        return text

    @staticmethod
    @test(test_cases=[("a", "a")])
    def static_below(text):
        return text


class NeedsModel:
    def __init__(self, model):
        self.model = model

    @test(test_cases=[("a", "a")])
    def method(self, text):
        return text
'''


@pytest.fixture
def bots(tmp_path, monkeypatch):
    """A module with methods of every kind, decorated above and below Python's own decorators."""
    (tmp_path / "sample_bots.py").write_text(METHODS)
    monkeypatch.syspath_prepend(tmp_path)
    yield importlib.import_module("sample_bots")
    del sys.modules["sample_bots"]


# Without parentheses -----------------------------------------------------------


def test_parentheses_are_optional():
    @autopromptix.test
    def tested(text):
        """Says it again."""
        return text

    @autopromptix
    def configured(text):
        return use_param("temperature", 1)

    assert tested("a") == "a" and configured("a") == 0.7
    assert get_function_metadata(tested._autopromptix_id)["description"] == "Says it again."


# Methods -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["class_above", "class_below", "static_above", "static_below"])
def test_class_and_static_methods(bots, name):
    assert getattr(bots.Bot, name)("x") == getattr(bots.Bot(), name)("x") == "x"
    assert run(getattr(bots.Bot, name)).passed


def test_methods_get_a_new_object_for_every_case(bots):
    bot = bots.Bot()
    assert (bot.method("x"), bot.method("y")) == ("x", "xy")
    report = run(bots.Bot.method)
    assert [r.actual_output for r in report.results] == ["a", "b"]


def test_the_prompt_of_a_method_can_be_improved(bots):
    report = run(bots.Bot.improvable, auto_improve=True)
    assert (report.initial_score, report.best_score) == (0, 1)
    assert test_runner.current_prompt(bots.Bot.improvable._autopromptix_id) == "Answer."


def test_a_method_whose_object_cannot_be_made(bots):
    assert bots.NeedsModel("m").method("a") == "a"
    with pytest.raises(ValueError, match=r"NeedsModel\(\) needs arguments"):
        run(bots.NeedsModel.method)


# Other callables ---------------------------------------------------------------


def test_partial_functions_and_callable_objects():
    def join(prefix, text):
        """Joins."""
        return prefix + text

    class Echo:
        async def __call__(self, text):
            return text

    partial = register(test_cases=[("a", ">a")])(functools.partial(join, ">"))
    assert partial("b") == ">b" and run(partial).passed
    assert get_function_metadata(partial._autopromptix_id)["description"] == "Joins."
    echo = register(test_cases=CASES)(Echo())
    assert asyncio.run(echo("b")) == "b" and run(echo).passed
    assert history(echo) == [("b", True)]
    assert run(register(test_cases=CASES)(lambda text: text)).passed


@pytest.mark.parametrize("target", [dict, "text", property(len)])
def test_what_cannot_be_decorated(target):
    with pytest.raises(TypeError, match="can only decorate functions"):
        register()(target)


# Streaming ---------------------------------------------------------------------


def test_generators_are_followed_to_their_end(from_template):
    @from_template
    def stream(text):
        yield use_prompt("Own prompt.")
        yield text

    iterator = stream("!")
    assert history(stream) == []  # Nothing has run yet.
    assert next(iterator) == "From the file."
    assert use_prompt("outside") == "outside"  # The settings do not leak to the caller.
    assert list(iterator) == ["!"]
    assert history(stream) == [("From the file.!", True)]


def test_a_generator_that_fails_or_is_left_early():
    closed = []

    @register()
    def stream(count):
        try:
            for number in range(count):
                yield number
            raise RuntimeError("no more")
        finally:
            closed.append(count)

    with pytest.raises(RuntimeError):
        list(stream(1))
    for number in stream(5):
        if number == 1:
            break
    iterator = stream(3)
    next(iterator)
    iterator.close()
    assert closed == [1, 5, 3]
    assert [success for _, success in history(stream)] == [False, True, True]


def test_values_and_errors_reach_the_generator():
    @register()
    def talk():
        received = []
        try:
            while True:
                received.append((yield len(received)))
        except KeyError:
            return received

    generator = talk()
    assert (next(generator), generator.send("a"), generator.send("b")) == (0, 1, 2)
    with pytest.raises(StopIteration) as stop:
        generator.throw(KeyError())
    assert stop.value.value == ["a", "b"]


def test_async_generators(from_template):
    @from_template
    async def stream(count):
        for _ in range(count):
            try:
                yield use_prompt("Own prompt.")
            except KeyError:
                yield "caught"
        if count == 2:
            raise RuntimeError("no more")

    async def use():
        assert [item async for item in stream(1)] == ["From the file."]
        with pytest.raises(RuntimeError):
            [item async for item in stream(2)]
        left = stream(3)
        await left.__anext__()
        assert await left.athrow(KeyError()) == "caught"
        await left.aclose()

    asyncio.run(use())
    assert history(stream)[0] == ("From the file.", True)
    assert history(stream)[1][1] is False
    assert history(stream)[2] == ("From the file.caught", True)


def test_an_endless_stream_does_not_fill_the_memory(monkeypatch):
    monkeypatch.setattr("autopromptix.core.decorators._Call.MAX_ITEMS", 3)

    @register()
    def count():
        yield from "abcdef"

    assert "".join(count()) == "abcdef"
    assert history(count) == [("abc", True)]


# Together with other decorators ------------------------------------------------


def passing_on(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)

    return wrapper


def shouting(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs).upper()

    return wrapper


def test_an_async_function_behind_a_plain_decorator(from_template):
    @from_template
    @passing_on
    async def ask(text):
        if not text:
            raise ValueError("empty")
        return use_prompt("Own prompt.")

    assert asyncio.run(ask("a")) == "From the file."
    with pytest.raises(ValueError):
        asyncio.run(ask(""))
    assert [success for _, success in history(ask)] == [True, False]


def test_a_decorator_between_two_of_ours_is_tested_too():
    @register(test_cases=[("q", "GOOD")])
    @shouting
    @autopromptix(temperature=0.1)
    def answer(text):
        return "good" if "Never guess" in use_prompt("Answer.") else "bad"

    report = run(answer, auto_improve=True)
    assert (report.initial_score < 1, report.best_score) == (True, 1)
    assert history(answer) == []  # A test run is not an ordinary call.
    assert answer("q") == "BAD"
    assert len(history(answer)) == 1


# Settings ----------------------------------------------------------------------


def test_defaults_do_not_replace_what_another_decorator_set():
    @autopromptix(max_tokens=5)
    @register(test_cases=CASES)
    @autopromptix(temperature=0.1, top_k=3)
    def func(text):
        return [use_param(n) for n in ("role", "temperature", "max_tokens", "top_k")]

    assert func("a") == ["assistant", 0.1, 5, 3]


def test_autopromptix_takes_the_settings_of_test(tmp_path):
    (tmp_path / "settings.json").write_text('{"target_score": 0.5}')

    @autopromptix(test_cases=CASES, config_file=str(tmp_path / "settings.json"))
    def func(text):
        return text

    assert run(func).target_score == 0.5
    with pytest.raises(TypeError, match="taget_score"):
        autopromptix(taget_score=0.5)


@pytest.mark.parametrize(
    "settings, message",
    [
        ({"test_types": ["temprature"]}, "temprature"),
        ({"test_types": "temperature"}, r"must be a list, for example \['temperature'\]"),
        ({"target_score": 85}, "target_score"),
        ({"max_iterations": 0}, "max_iterations"),
        ({"concurrency": 1000}, "concurrency"),
    ],
)
def test_impossible_settings_are_refused_at_once(settings, message):
    with pytest.raises(ValueError, match=message):
        register(**settings)(lambda text: text)
    assert get_test_registry() == {}


def test_context_undoes_changed_settings():
    @register(test_cases=CASES, target_score=0.9)
    def func(text):
        return use_param("temperature", 1)

    with registry_context():
        autopromptix(target_score=0.1, temperature=0.2)(func)
        assert func("a") == 0.2
    assert get_function_metadata(func._autopromptix_id)["target_score"] == 0.9
    assert func("a") == 1
