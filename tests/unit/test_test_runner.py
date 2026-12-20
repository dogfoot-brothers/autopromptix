import json

import pytest

from autopromptix.core import TestCase as Case
from autopromptix.core import TestDataPool as Pool
from autopromptix.core import (
    get_test_registry,
    storage,
    test as register,
    test_data_manager,
    test_runner,
    use_param,
    use_prompt,
)
from autopromptix.core.test_runner import resolve_expected_output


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
    assert test_runner.current_prompt(by_call._autopromptix_id) is None
    run(by_call)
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
