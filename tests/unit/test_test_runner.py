import json
import threading
from dataclasses import dataclass
from typing import Any

import pytest

from autopromptix.core import TestCase as Case
from autopromptix.core import TestDataPool as Pool
from autopromptix.core import (
    ask_llm,
    get_test_registry,
    storage,
    test as register,
    test_data_manager,
    test_runner,
    use_param,
    use_prompt,
)
from autopromptix.core.reports import render_reports
from autopromptix.core.runtime import run_sync
from autopromptix.core.test_runner import NoMatchingCasesError, resolve_expected_output


def run(func, **options):
    return test_runner.run(func._autopromptix_id, **options)


def versions(report):
    return {v["version"]: v["score"] for v in report.versions}


def test_the_unchanged_function_decides_pass_or_fail():
    @register(test_cases=[("a", "A"), ("b", "wrong")], auto_improve=False, target_score=0.5)
    def upper(text):
        return text.upper()

    report = run(upper)
    assert report.passed and not report.improved
    assert report.initial_score == 0.5
    assert [r.passed for r in report.results] == [True, False]
    assert not run(upper, target_score=0.6).passed


def test_errors_score_zero_and_stop_the_search():
    @register(test_cases=["x"])
    def broken(text):
        use_prompt("Prompt")
        raise RuntimeError("boom")

    report = run(broken)
    assert (report.initial_score, report.passed) == (0, False)
    assert report.results[0].error == "RuntimeError: boom"
    assert list(versions(report)) == ["v0"]
    assert "Every case failed" in report.notes[-1]


def test_cases_without_expectations_count_as_run():
    @register(test_cases=["x"])
    def anything(text):
        return "whatever"

    report = run(anything)
    assert report.initial_score == 1
    assert "no expected output and no scorer" in report.notes[0]


def test_case_formats_and_arguments():
    seen = []

    @register(
        test_cases=[
            "plain",
            ("pair", "x"),
            {"input": {"text": "kwargs", "times": 2}, "expected_output": "x", "weight": 3},
            {"input": {"unknown": 1}, "expected": "x"},
            {"no": "input key"},
            Case("own", "object"),
        ],
        auto_improve=False,
    )
    def func(text, times=1):
        seen.append((text, times))
        return "x"

    report = run(func)
    assert seen == [
        ("plain", 1), ("pair", 1), ("kwargs", 2), ({"unknown": 1}, 1), ({"no": "input key"}, 1),
        ("object", 1),
    ]  # fmt: skip
    assert report.results[2].weight == 3
    assert report.results[5].test_name == "own"


def test_weights_count_in_the_average():
    @register(
        test_cases=[
            {"input": "a", "expected_output": "a", "weight": 3},
            {"input": "b", "expected_output": "other", "weight": 1},
        ],
        auto_improve=False,
    )
    def echo(text):
        return text

    assert run(echo).initial_score == 0.75


def test_cases_passed_to_run_replace_the_registered_ones():
    @register(test_cases=["a", "b"], auto_improve=False)
    def echo(text):
        return text

    assert run(echo, test_cases=[("z", "z")]).case_count == 1


def test_important_cases_run_first():
    cases = [
        {"input": "a", "priority": "low", "weight": 5},
        {"input": "b"},
        {"input": "c", "priority": "high"},
        ("d", "d"),
    ]

    @register(test_cases=cases, auto_improve=False)
    def echo(text):
        return text

    report = test_runner.run(echo._autopromptix_id)
    assert [r.input for r in report.results] == ["c", "b", "d", "a"]
    assert [r.test_name for r in report.results] == ["case_3", "case_2", "case_4", "case_1"]
    assert report.results[-1].weight == 5

    report = test_runner.run(echo._autopromptix_id, priority="normal")
    assert [r.input for r in report.results] == ["c", "b", "d"]
    assert any("3 of 4 cases" in note for note in report.notes)
    with pytest.raises(ValueError, match="priority must be one of"):
        test_runner.run(echo._autopromptix_id, priority="urgent")
    with pytest.raises(ValueError, match="priority of case_1"):
        test_runner.run(
            echo._autopromptix_id, test_cases=[{"input": "x", "priority": "urgent"}]
        )
    with pytest.raises(NoMatchingCasesError, match="no test cases with the priority high"):
        test_runner.run(echo._autopromptix_id, test_cases=["x"], priority="high")


def test_a_run_records_the_version_of_the_pool():
    pool = Pool("shared")
    pool.add_test_case("a", "a", case_id="1")
    test_data_manager.create_pool(pool)

    @register(test_data_pool="shared", auto_improve=False)
    def echo(text):
        return text

    function_id = echo._autopromptix_id
    first = test_runner.run(function_id)
    assert first.test_pool == {**pool.identity(), "version": 1, "modified": False}
    with test_data_manager.edit("shared") as pool:
        pool.add_test_case("b", "b")
    test_runner.run(function_id)
    path = test_data_manager.pools_dir / "shared_test_cases.json"
    path.write_text(path.read_text().replace('"b"', '"c"'))
    edited = test_runner.run(function_id)
    assert (edited.test_pool["version"], edited.test_pool["modified"]) == (2, True)
    assert test_runner.run(function_id, test_cases=["x"]).test_pool is None

    runs = test_runner.storage.get_runs(function_id)
    assert [(run["pool_name"], run["pool_version"]) for run in runs] == [
        (None, None), ("shared", None), ("shared", 2), ("shared", 1),
    ]  # fmt: skip
    text = render_reports([first.to_dict()], "md") + render_reports([edited.to_dict()], "html")
    assert "pool shared, version 1" in text
    assert "pool shared, version 2, edited by hand since" in text


def test_cases_from_pools():
    pool = Pool("shared")
    pool.add_test_case("a", "a")
    test_data_manager.create_pool(pool)
    test_data_manager.create_pool(Pool("by_name", test_cases=[Case("1", "b", "b")]))

    @register(test_data_pool="shared", test_cases=["x"])
    def explicit(text):
        return text

    @register()
    def by_name(text):
        return text

    @register(test_data_pool="missing")
    def wrong(text):
        return text

    assert run(explicit).case_count == 2
    assert run(by_name).results[0].input == "b"
    with pytest.raises(ValueError, match="missing"):
        run(wrong)


def test_functions_without_arguments_need_no_cases():
    @register(expected_output="done")
    def simple():
        return "done"

    @register()
    def needs_input(text):
        return text

    assert run(simple).results[0].score == 1
    with pytest.raises(ValueError, match="no test cases"):
        run(needs_input)


def test_async_functions():
    @register(test_cases=[("a", "a")])
    async def echo(text):
        return text

    assert run(echo).passed


def test_custom_scorer_and_its_failures():
    @register(test_cases=[("abc", 3)], scorer=lambda output, expected: len(output) == expected)
    def echo(text):
        return text

    @register(test_cases=["a"], scorer=lambda output, expected: 7, auto_improve=False)
    def out_of_range(text):
        return text

    @register(test_cases=["a"], scorer="magic", auto_improve=False)
    def unknown(text):
        return text

    assert run(echo).initial_score == 1
    assert "expected 0 to 1" in run(out_of_range).results[0].error
    assert "unknown scorer" in run(unknown).results[0].error


def test_llm_scorer(fake_llm):
    fake_llm(lambda system, data: '{"score": 70}')

    @register(test_cases=[("a", "b")], scorer="llm", auto_improve=False)
    def echo(text):
        return text

    assert run(echo).initial_score == 0.7


def test_invalid_settings():
    @register(test_cases=["a"], test_types=["temprature"])
    def typo(text):
        return text

    with pytest.raises(ValueError, match="temprature"):
        run(typo)

    @register(test_cases=["a"])
    def fine(text):
        return text

    with pytest.raises(ValueError, match="max_iterations"):
        run(fine, max_iterations=0)
    with pytest.raises(ValueError, match="target_score"):
        run(fine, target_score=85)
    with pytest.raises(KeyError):
        test_runner.run("unknown.function")


def test_rules_find_a_better_prompt():
    @register(test_cases=[("q", "good")])
    def func(text):
        # Only the last of the built-in rules helps.
        return "good" if "Never guess" in use_prompt("Answer.") else "bad"

    report = run(func)
    assert not report.passed and report.improved
    assert report.best_score == 1
    assert report.best_prompt.startswith("Answer.")
    assert report.initial_prompt == "Answer."
    saved = storage.get_prompt_improvements(report.function_id)[0]
    assert (saved["baseline_score"], saved["performance_score"]) == (0, 1)
    # The source did not change, so neither does the function.
    assert func("q") == "bad"


def test_llm_improvement_stops_at_the_target(fake_llm):
    fake_llm(lambda system, data: '{"improved_prompt": "Say good", "reason": "r"}')

    @register(test_cases=[("q", "good")])
    def func(text):
        return use_prompt("Say bad").split()[-1]

    report = run(func)
    assert versions(report) == {"v0": 0, "v1": 1}
    assert report.best_prompt == "Say good"


def test_llm_improvement_gives_up_without_progress(fake_llm):
    count = iter(range(100))
    fake_llm(lambda system, data: json.dumps({"improved_prompt": f"Try {next(count)}"}))

    @register(test_cases=[("q", "good")])
    def func(text):
        use_prompt("Start")
        return "bad"

    report = run(func)
    assert list(versions(report)) == ["v0", "v1", "v2"]
    assert report.best_prompt == "Start"


def test_max_iterations_and_auto_improve_limit_the_search():
    @register(test_cases=[("q", "good")])
    def func(text):
        use_prompt("Start")
        return "bad"

    assert list(versions(run(func, max_iterations=2))) == ["v0", "v1"]
    assert list(versions(run(func, auto_improve=False))) == ["v0"]


def test_prompt_variations():
    @register(
        test_cases=[("q", "good")],
        test_types=["system_prompt"],
        prompt_variations=["Start", "Say good", "Say more"],
        auto_improve=False,
    )
    def func(text):
        return use_prompt("Start").split()[-1]

    report = run(func)
    # "Start" is the current prompt and is not measured twice.
    assert versions(report) == {"v0": 0, "v0.2": 1, "v0.3": 0}
    assert report.best_prompt == "Say good"


@pytest.mark.parametrize("required", [True, False])
def test_prompt_taken_as_an_argument(required):
    if required:

        def func(text, system_prompt):
            return "good" if "Never guess" in system_prompt else "bad"

    else:

        def func(text, system_prompt="Default."):
            return "good" if "Never guess" in system_prompt else "bad"

    func = register(test_cases=[("q", "good")])(func)
    assert run(func).best_score == 1


def test_a_prompt_that_cannot_be_replaced_is_reported():
    @register(test_cases=[("q", "good")])
    def fixed(text):
        system_prompt = "Fixed"
        return system_prompt

    report = run(fixed)
    assert report.initial_prompt == "Fixed"
    assert "cannot be replaced" in report.notes[-1]
    assert list(versions(report)) == ["v0"]


def test_a_prompt_that_depends_on_the_input_is_reported():
    @register(test_cases=[("a", "x"), ("b", "x")])
    def varying(text):
        return use_prompt(f"About {text}")

    assert "differs between test cases" in run(varying).notes[0]


def test_parameter_sweep():
    @register(test_cases=[("q", "good")], test_types=["temperature", "top_k"], auto_improve=False)
    def func(text):
        return "good" if use_param("temperature", 1.0) == 0.3 else "bad"

    report = run(func)
    assert report.best_parameters == {"temperature": 0.3}
    assert versions(report)["temperature=0.3"] == 1
    assert "top_k was not tested" in report.notes[-1]


def test_sweep_uses_the_argument_and_the_best_prompt():
    calls = []

    @register(test_cases=[("q", "good")], test_types=["temperature"])
    def func(text, temperature=1.0):
        prompt = use_prompt("Answer.")
        calls.append((prompt, temperature))
        return "good" if "Never guess" in prompt else "bad"

    report = run(func)
    assert calls[-1] == (report.best_prompt, 1.0)
    assert {t for _, t in calls} == {0.0, 0.3, 0.7, 1.0}


def test_callbacks(caplog):
    results = []

    def fail(result):
        raise RuntimeError("callback problem")

    @register(test_cases=["a"])
    def echo(text):
        return text

    test_runner.add_test_callback(fail)
    test_runner.add_test_callback(results.append)
    try:
        run(echo)
    finally:
        test_runner._callbacks.clear()
    assert results[0].input == "a"
    assert "A test callback failed" in caplog.text


def test_run_callbacks(caplog):
    seen = []

    def fail(report):
        raise RuntimeError("callback problem")

    @register(test_cases=["a"])
    def echo(text):
        return text

    before = list(test_runner._run_callbacks)
    try:
        test_runner.add_run_callback(fail)
        test_runner.add_run_callback(seen.append)
        report = run(echo)
    finally:
        test_runner._run_callbacks[:] = before
    assert seen == [report]
    assert "callback problem" in caplog.text


def test_history():
    @register(test_cases=[("a", "a")])
    def echo(text):
        return text

    function_id = echo._autopromptix_id
    assert test_runner.get_function_performance(function_id)["total_runs"] == 0
    assert len(test_runner.run_automated_tests(function_id)) == 1
    run(echo, test_cases=[("a", "b")])
    performance = test_runner.get_function_performance(function_id)
    assert performance == {
        "total_runs": 2, "avg_score": 0.5, "success_rate": 0.5, "latest_score": 0,
    }  # fmt: skip
    assert len(test_runner.get_test_results(function_id)) == 2
    assert [r.function_id for r in test_runner.run_all()] == list(get_test_registry())


def test_current_prompt():
    @register(test_cases=["a"])
    def by_argument(text, system_prompt="Argument"):
        return text

    @register(test_cases=["a"])
    def by_call(text):
        return use_prompt("Called")

    assert test_runner.current_prompt(by_argument._autopromptix_id) == "Argument"
    assert test_runner.current_prompt(by_call._autopromptix_id) == "Called"
    get_test_registry()[by_call._autopromptix_id]["metadata"]["prompt"] = "Configured"
    assert test_runner.current_prompt(by_call._autopromptix_id) == "Configured"


def test_resolve_expected_output(tmp_path):
    path = tmp_path / "output.txt"
    path.write_text("first\nsecond\n", encoding="utf-8")
    assert resolve_expected_output(f"{path}/@L2") == "second"
    assert resolve_expected_output(f"{path}@L1") == "first"
    assert resolve_expected_output(str(path)) == "first\nsecond"
    assert resolve_expected_output("plain text") == "plain text"
    assert resolve_expected_output(5) == 5
    with pytest.raises(ValueError, match="no line 9"):
        resolve_expected_output(f"{path}@L9")


def test_the_input_never_lands_in_a_value_under_test():
    seen = []

    @register(test_cases=[("q", "good")])
    def required(system_prompt, text):
        seen.append(text)
        return "good" if "Never guess" in system_prompt else "bad"

    @register(test_cases=[("q", "good")])
    def optional(system_prompt="Default.", text=""):
        seen.append(text)
        return "good" if "Never guess" in system_prompt else "bad"

    @register(test_cases=[("q", "good")], test_types=["temperature"], auto_improve=False)
    def swept(temperature=1.0, text=""):
        seen.append(text)
        return "good" if temperature == 0.3 else "bad"

    for func in (required, optional, swept):
        report = run(func)
        assert (report.initial_score, report.best_score) == (0, 1)
        assert not any(result.error for result in report.results)
    assert run(optional).initial_prompt == "Default."
    assert set(seen) == {"q"}


def test_unusual_signatures():
    @register(test_cases=[("q", "q")], auto_improve=False)
    def positional_only(text, /):
        return text

    @register(test_cases=[("q", "q")], auto_improve=False)
    def any_number(*texts):
        return texts[0]

    @register(test_cases=[("q", "q")], auto_improve=False)
    def keyword_only(*, text):
        return text

    @register(test_cases=[("q", "q")], auto_improve=False)
    def prompt_only(system_prompt="Default."):
        return system_prompt

    assert run(positional_only).passed and run(any_number).passed and run(keyword_only).passed
    assert "no argument for the input" in run(prompt_only).results[0].error


def test_pairs_from_json_are_lists():
    @register(test_cases=[["I love it", "positive"]], auto_improve=False)
    def wrong(text):
        return "WRONG"

    report = run(wrong)
    assert not report.passed
    assert (report.results[0].input, report.results[0].expected_output) == (
        "I love it", "positive",
    )  # fmt: skip
    assert run(wrong, test_cases=[{"input": ["a", "b"]}]).results[0].input == ["a", "b"]
    for unclear in (["a", "b", 2], ("a",), []):
        with pytest.raises(ValueError, match='"input"'):
            run(wrong, test_cases=[unclear])


def failing_scorer(*failing_calls):
    """Scores 0.5, but raises on the calls with these numbers."""
    calls = []

    def scorer(output, expected):
        calls.append(output)
        if len(calls) in failing_calls:
            raise RuntimeError("429")
        return 0.5

    return scorer


def test_a_scoring_error_in_the_baseline_is_no_improvement():
    @register(test_cases=["a", "b"], scorer=failing_scorer(1))
    def func(text):
        return use_prompt("Answer.")

    report = run(func)
    assert not report.passed and not report.improved
    assert list(versions(report)) == ["v0"]
    assert "could not be scored" in report.notes[-1]
    assert storage.get_prompt_improvements(report.function_id) == []


def test_a_version_with_a_scoring_error_is_left_out():
    calls = []

    def scorer(output, expected):
        calls.append(output)
        if len(calls) == 3:
            raise RuntimeError("429")
        return 0.0 if len(calls) < 3 else 1.0

    @register(
        test_cases=["a", "b"], scorer=scorer, test_types=["system_prompt"],
        prompt_variations=["Second"], auto_improve=False,
    )  # fmt: skip
    def func(text):
        return use_prompt("First")

    report = run(func)
    assert versions(report) == {"v0": 0, "v0.1": 0.5}
    assert report.versions[1]["scoring_errors"] == 1
    assert not report.improved and report.best_prompt == "First"
    assert "v0.1" in report.notes[-1]


def test_every_output_can_be_stored():
    class Unprintable:
        def __repr__(self):
            raise RuntimeError("no text")

    @dataclass
    class Answer:
        text: str
        lock: Any

    circular = []
    circular.append(circular)
    outputs = {
        "lock": Answer("hi", threading.Lock()),
        "keys": {("a", 1): "x", "b": (1, 2)},
        "circular": circular,
        "unprintable": [Unprintable()],
        "surrogate": "a\ud800b",
        "nan": float("nan"),
    }
    seen = []

    def scorer(output, expected):
        seen.append(output)
        return 1

    @register(test_cases=list(outputs), scorer=scorer, auto_improve=False)
    def func(name):
        return outputs[name]

    report = run(func)
    stored = {r["input"]: r["actual_output"] for r in storage.get_run(report.run_id)["results"]}
    assert stored["lock"]["text"] == "hi" and "lock" in stored["lock"]["lock"]
    assert stored["keys"] == {"('a', 1)": "x", "b": [1, 2]}
    assert stored["unprintable"] == ["<Unprintable>"]
    assert (stored["surrogate"], stored["nan"]) == ("a?b", "nan")
    # The scorer still gets the real object.
    assert seen[0] is outputs["lock"]


def test_inputs_that_are_not_json():
    @register(test_cases=[{"input": {("a", 1): threading.Lock()}, "expected_output": "x"}])
    def func(value):
        return "x"

    report = run(func)
    assert report.passed and storage.get_run(report.run_id)


def test_streamed_answers_are_collected():
    @register(test_cases=[("q", "New prompt")], auto_improve=False)
    def chunks(text):
        yield use_prompt("New prompt")[:3]
        yield " prompt"

    @register(test_cases=[("q", "ab")], auto_improve=False)
    async def async_chunks(text):
        yield "a"
        yield "b"

    @register(test_cases=[("q", [1, 2])], auto_improve=False)
    def numbers(text):
        yield 1
        yield 2

    for func in (chunks, async_chunks, numbers):
        assert run(func).passed
    assert run(chunks).initial_prompt == "New prompt"


def test_ignored_parameters_are_not_swept(fake_llm):
    calls = []

    def reply(system, data):
        calls.append(data)
        return "good" if len(calls) == 3 else "bad"  # A random difference.

    fake_llm(reply).unsupported = ("temperature",)

    @register(test_cases=[("q", "good")], test_types=["temperature"], auto_improve=False)
    def always(text):
        return run_sync(ask_llm("s", text, temperature=use_param("temperature", 1.0)))

    @register(test_cases=[("q", "good")], test_types=["temperature"], auto_improve=False)
    def only_when_set(text):
        return run_sync(ask_llm("s", text, temperature=use_param("temperature")))

    report = run(always)
    assert list(versions(report)) == ["v0"] and report.best_parameters == {}
    assert "temperature was not tested" in report.notes[-1]

    report = run(only_when_set)
    assert list(versions(report)) == ["v0", "temperature=0.0"]
    assert not report.improved and report.best_parameters == {}
    assert "temperature was not tested" in report.notes[-1]


@pytest.mark.parametrize("weight", [0, -1, "2", True])
def test_unusable_weights(weight):
    @register(test_cases=[{"input": "a", "weight": weight}])
    def echo(text):
        return text

    with pytest.raises(ValueError, match="weight"):
        run(echo)


CONSTANT_PROMPT = "From a constant"


def test_current_prompt_follows_the_source():
    @register(test_cases=["a"])
    def edited(text):
        return use_prompt("New")

    @register(test_cases=["a"])
    def constant(text):
        return use_prompt(CONSTANT_PROMPT)

    @register(test_cases=["a"], auto_improve=False)
    def computed(text):
        local = "Comp" + "uted"
        return use_prompt(local)

    # A run from before the edit.
    report = run(edited, auto_improve=False).to_dict()
    storage.save_run({**report, "run_id": "old", "initial_prompt": "Old"})
    assert test_runner.current_prompt(edited._autopromptix_id) == "New"
    assert test_runner.current_prompt(constant._autopromptix_id) == "From a constant"
    assert test_runner.current_prompt(computed._autopromptix_id) is None
    run(computed)
    assert test_runner.current_prompt(computed._autopromptix_id) == "Computed"
