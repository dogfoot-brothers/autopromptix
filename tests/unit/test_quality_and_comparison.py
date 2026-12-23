import itertools
import json

import pytest

from autopromptix.core import (
    ask_llm,
    assess,
    plugins,
    prompt_comparison,
    refactoring,
    set_provider,
    storage,
    test as register,
    test_data_manager,
    test_runner,
    use_prompt,
)
from autopromptix.core.llm_integration import MockProvider, OpenAIProvider, provider_for
from autopromptix.core.refactoring import find_suggestions, remove_repetitions, shorten_phrases
from autopromptix.core.runtime import run_sync
from autopromptix.core.test_data_pool import TestDataPool


def same(output, expected):
    return float(output == expected)


# Repeating cases --------------------------------------------------------------


def test_repeated_cases_show_the_spread():
    answers = itertools.cycle(["good", "bad", "good", "good"])

    @register(test_cases=[("q", "good")], scorer=same, repeat=4, target_score=0.7)
    def flaky(text):
        return next(answers)

    report = test_runner.run(flaky._autopromptix_id, auto_improve=False)
    [result] = report.results
    assert (report.repeat, report.initial_score, result.passed) == (4, 0.75, True)
    assert result.actual_output == "bad"  # The worst attempt.
    attempts = result.metadata["attempts"]
    assert [a["score"] for a in attempts] == [1, 0, 1, 1]
    quality = assess(report.to_dict())
    assert quality["attempts"] == 4 and quality["unstable_cases"] == ["case_1"]
    assert quality["spread"] == pytest.approx(0.433, abs=0.001)


def test_an_error_in_one_attempt_fails_the_case():
    outcomes = iter([1, 0])

    @register(test_cases=[("q", "good")], target_score=0.1)
    def breaks(text):
        1 / next(outcomes)
        return "good"

    report = test_runner.run(breaks._autopromptix_id, auto_improve=False, repeat=2)
    [result] = report.results
    assert (result.score, result.passed, result.success) == (0.5, False, False)

    scores = iter([1, 5])

    @register(test_cases=["q"], scorer=lambda output, expected: next(scores))
    def badly_scored(text):
        return text

    report = test_runner.run(badly_scored._autopromptix_id, repeat=2)
    assert report.versions[0]["scoring_errors"] == 1


def test_repeat_has_limits():
    @register(test_cases=[("q", "q")])
    def sample(text):
        return text

    for bad in (0, 21, "2"):
        with pytest.raises(ValueError, match="repeat must be"):
            test_runner.run(sample._autopromptix_id, repeat=bad)


def test_repeated_cases_leave_out_the_cache(monkeypatch, fake_llm):
    monkeypatch.setenv("AUTOPROMPTIX_CACHE", "memory")
    replies = itertools.cycle(["q", "x"])
    fake_llm(lambda prompt, text: next(replies))

    @register(test_cases=[("q", "q")], scorer=same)
    def sample(text):
        return run_sync(ask_llm("prompt", text))

    def score(repeat):
        return test_runner.run(sample._autopromptix_id, repeat=repeat).initial_score

    assert score(4) == 0.5
    assert score(1) == score(1) == 1


# Trust ------------------------------------------------------------------------


def run_cases(cases, answer=lambda text: text, **settings):
    @register(test_cases=cases, **{"scorer": same, **settings})
    def sample(text):
        return answer(text)

    return test_runner.run(sample._autopromptix_id, auto_improve=False).to_dict()


def kinds(quality):
    return {reason["kind"] for reason in quality["reasons"]}


def test_many_stable_cases_are_trusted():
    quality = assess(run_cases([(f"q{n}", f"q{n}") for n in range(30)], repeat=3))
    assert (quality["level"], quality["spread"]) == ("high", 0)
    assert kinds(quality) == {"interval", "stable"}


def test_few_cases_are_not_trusted():
    quality = assess(run_cases([(f"q{n}", f"q{n}") for n in range(3)]))
    assert quality["level"] == "low" and quality["pass_interval"] == [0.44, 1]
    assert kinds(quality) == {"few_cases", "not_repeated"}


def test_reasons_against_a_score():
    copies = assess(run_cases([("q", "q")] * 20))
    assert {"few_cases", "repeated_inputs"} <= kinds(copies)
    heavy = [{"input": f"q{n}", "expected_output": "x", "weight": 100 if n else 1}
             for n in range(2)]  # fmt: skip
    assert "uneven_weights" not in kinds(assess(run_cases(heavy)))
    heavy = [{"input": f"q{n}", "expected_output": "x", "weight": 1 if n else 100}
             for n in range(20)]  # fmt: skip
    assert "uneven_weights" in kinds(assess(run_cases(heavy)))

    unjudged = assess(run_cases([f"q{n}" for n in range(20)], scorer=None))
    assert unjudged["level"] == "none" and "not_judged" in kinds(unjudged)
    text = "one two three four five six seven eight nine"
    words = assess(run_cases([(f"q{n}", text) for n in range(20)], scorer=None))
    assert "words_only" in kinds(words)
    errors = assess(run_cases([(f"q{n}", "x") for n in range(20)], lambda text: 1 / 0))
    assert errors["trust"] == 0 and "errors" in kinds(errors)
    unscored = assess(run_cases([("q", "x")], scorer=lambda a, b: 7))
    assert "scoring_errors" in kinds(unscored)


def test_earlier_runs_of_the_same_test_count_as_repetition():
    answers = itertools.cycle(["q", "x"])
    first = run_cases([("q", "q")], lambda text: next(answers))
    second = run_cases([("q", "q")], lambda text: next(answers))
    other = run_cases([("z", "z")])
    quality = assess(second, [second, first, other])
    assert quality["attempts"] == 2 and quality["unstable_cases"] == ["case_1"]
    assert assess(second, [second, other])["spread"] is None


def test_the_mock_proves_nothing():
    report = run_cases([("q", "q")], lambda text: run_sync(ask_llm("prompt", text)))
    quality = assess(report)
    assert report["is_mock"] and quality["level"] == "none"
    assert quality["reasons"][0]["kind"] == "mock"


# Comparing prompts ------------------------------------------------------------


@pytest.fixture
def classify(fake_llm):
    """A function whose LLM only follows a prompt that says how."""

    def reply(prompt, text):
        if "Korean" in prompt and "ko" in text:
            return "good"
        return "good" if "en" in text else "bad"

    fake_llm(reply)
    cases = [{"input": f"{lang} {n}", "expected_output": "good", "tags": [lang]}
             for lang in ("en", "ko") for n in range(6)]  # fmt: skip

    @register(test_cases=cases, scorer=same)
    def classify(text):
        return run_sync(ask_llm(use_prompt("Classify."), text))

    function_id = classify._autopromptix_id
    test_runner.run(function_id, auto_improve=False)
    storage.save_prompt_version(function_id, "Classify. Understand Korean.", "user")
    return function_id


def test_prompts_are_compared_per_scenario(classify):
    found = prompt_comparison.compare(classify, [1, 2])
    assert [v["label"] for v in found["variants"]] == ["Version 1 (in the code)", "Version 2"]
    assert [v["score"] for v in found["variants"]] == [0.5, 1]
    everything, english, korean = found["scenarios"]
    assert (everything["best"], everything["clear"]) == (1, True)
    assert (english["name"], english["best"], english["clear"]) == ("en", None, False)
    assert (korean["name"], korean["best"], korean["clear"]) == ("ko", 1, True)
    assert found["cases"][6]["answers"][0]["diagnosis"] == "Wrong content"
    # It is kept, but the function's own runs and statistics stay as they were.
    assert storage.get_comparisons(function_id=classify)[0]["scenarios"] == found["scenarios"]
    assert len(storage.get_runs(classify)) == 1


def test_a_small_lead_is_not_clear(classify):
    cases = [{"input": f"ko {n}", "expected_output": "good", "type": "edge_cases"}
             for n in range(4)]  # fmt: skip
    found = prompt_comparison.compare(classify, [2], group_by="type", test_cases=cases)
    assert [s["name"] for s in found["scenarios"]] == ["All cases", "Edge cases"]
    assert found["scenarios"][0]["best"] == 1 and not found["scenarios"][0]["clear"]


def test_models_are_compared(classify):
    good = MockProvider(lambda prompt, text: "good")
    good.name, good.is_mock = "strong", False
    plugins.load()
    plugins.add_provider("strong", lambda: good)
    plugins.add_provider("weak", lambda: MockProvider(lambda prompt, text: "bad"))
    found = prompt_comparison.compare(classify, [2], ["strong", "weak"])
    assert [(v["model"], v["score"]) for v in found["variants"]] == [
        ("strong", 1), ("strong", 1), ("weak", 0), ("weak", 0),
    ]  # fmt: skip
    assert found["is_mock"] and "mock provider" in found["notes"][0]


def test_models_cannot_be_compared_if_the_function_chooses():
    plugins.load()
    plugins.add_provider("other", MockProvider)

    @register(test_cases=[("q", "q")])
    def fixed(text):
        return text

    with pytest.raises(ValueError, match="without a provider"):
        prompt_comparison.compare(fixed._autopromptix_id, models=["mock", "other"])


def test_unusable_comparisons(classify, monkeypatch):
    compare = prompt_comparison.compare
    for arguments, message in (
        (([],), "at least one saved prompt"),
        (([1],), "is the prompt in the code"),
        (([9],), "no prompt version 9"),
        ((["1"],), "list of numbers"),
        (([True],), "list of numbers"),
        (([2], [1]), "list of names"),
        (([2], None, "color"), "group_by"),
        (([1, 2], ["mock", "nothing"]), "Unknown provider"),
    ):
        with pytest.raises(ValueError, match=message):
            compare(classify, *arguments)
    for number in range(12):
        storage.save_prompt_version(classify, f"Prompt {number}", "user")
    with pytest.raises(ValueError, match="At most 12"):
        compare(classify, list(range(1, 13)))

    @register(test_cases=[("q", "q")])
    def no_prompt(text):
        return text

    storage.save_prompt_version(no_prompt._autopromptix_id, "x", "user")
    with pytest.raises(ValueError, match="use_prompt"):
        compare(no_prompt._autopromptix_id, [1])


def test_choosing_a_model(monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    provider = provider_for("openai:llama3:8b")
    assert isinstance(provider, OpenAIProvider) and provider.model == "llama3:8b"
    assert provider_for("mock").is_mock
    for bad in ("", 1, "mock:x"):
        with pytest.raises(ValueError):
            provider_for(bad)


def test_an_answer_that_cannot_be_scored_never_leads(classify):
    from autopromptix.core import get_test_registry

    def scorer(output, expected):
        if output == "good":
            raise RuntimeError("no")
        return 0.0

    get_test_registry()[classify]["metadata"]["scorer"] = scorer
    found = prompt_comparison.compare(classify, [2])
    assert found["scenarios"][0]["best"] is None
    assert not found["scenarios"][0]["scores"][1]["complete"]


def test_measuring_starts_with_the_own_prompt(classify):
    with pytest.raises(ValueError, match="own prompt"):
        test_runner.measurement(classify).measure("Other")


def test_pools_give_the_type_of_a_case():
    pool = TestDataPool("pooled")
    pool.add_test_case("a", "a", case_type="negative_cases", tags=["x"])
    test_data_manager.create_pool(pool)

    @register()
    def pooled(text):
        return text

    [result] = test_runner.run(pooled._autopromptix_id).results
    assert (result.metadata["type"], result.metadata["tags"]) == ("negative_cases", ["x"])


# Refactoring ------------------------------------------------------------------

PROMPT = (
    "Please classify the customer review. Answer with one word only.\n"
    "- It is important to note that irony counts as negative.\n"
    "- You must classify the customer review."
)


def found_kinds(prompt, func=None):
    return {s["kind"]: s for s in find_suggestions(prompt, func)}


def test_repetition_and_wordiness():
    found = found_kinds(PROMPT)
    assert set(found) == {"repetition", "wordy"}
    assert found["repetition"]["details"] == ["- You must classify the customer review."]
    assert remove_repetitions(PROMPT).endswith("negative.")
    assert "- Irony counts as negative." in shorten_phrases(PROMPT)
    assert shorten_phrases("In order to win, read the note that explains it.") == (
        "To win, read the note that explains it."
    )
    # Similar is not the same.
    assert not found_kinds("Label it A if it is good. Label it B if it is bad. Use {a} or {b}.")
    assert not found_kinds("Fill in the value {a}. Fill in the value {b}.")
    assert not find_suggestions("")


@pytest.mark.parametrize(
    "prompt, text",
    [
        ("Be brief. Give a detailed answer.", "short answer and a detailed"),
        ("Reply with only JSON. Use markdown.", "only JSON"),
        ("Write at most 50 words. Write at least 100 words.", "at most 50 and at least 100"),
        ("Answer in English. Always respond in Korean.", "English and in Korean"),
        ("Mention the price. Never mention the price.", "demands and forbids"),
    ],
)
def test_contradictions(prompt, text):
    found = found_kinds(prompt)["contradiction"]
    assert text in found["details"][0] and found["prompt"] is None


@pytest.mark.parametrize(
    "prompt",
    [
        "Be brief. If the user asks for more, give a detailed answer.",
        "Be brief. Do not give a detailed answer.",
        "Write at least 50 words and at most 100 words.",
        "Write at most 3 sentences. Write at least 20 words.",
        "Answer in English. Never answer in slang.",
        "Never mention the price. Never mention the discount.",
    ],
)
def test_no_contradiction(prompt):
    assert "contradiction" not in found_kinds(prompt)


def test_unused_placeholders_and_length():
    def fills(text):
        return use_prompt("{product} {tone}").format(product="x")

    def replaces(text):
        return use_prompt("{product} {tone}").replace("{tone}", "x").format(product=text)

    def unknown(text, **values):
        return use_prompt("{product} {tone}").format(**values)

    prompt = "Describe {product} in a {tone} voice, as {{json}}."
    assert found_kinds(prompt, fills)["unused_placeholder"]["details"] == ["{tone}"]
    for func in (replaces, unknown, len, None):
        assert "unused_placeholder" not in found_kinds(prompt, func)
    assert "401 words" in found_kinds("word " * 401)["length"]["details"]


@pytest.fixture
def wordy(fake_llm):
    """The answer is right as long as the prompt mentions irony."""
    replies = {"rewrite": '{"prompt": "Judge irony.", "reason": "Shorter"}'}

    def reply(prompt, text):
        if "tidy up" in prompt:
            return replies["rewrite"]
        return "good" if "rony" in prompt else "bad"

    fake_llm(reply)

    @register(test_cases=[("a", "good"), ("b", "good")], scorer=same)
    def wordy(text):
        return run_sync(ask_llm(use_prompt(PROMPT), text))

    return wordy._autopromptix_id, replies


def test_harmless_suggestions_are_adopted(wordy):
    function_id, _ = wordy
    assert len(refactoring.suggest(function_id)["suggestions"]) == 2
    found = refactoring.test(function_id, username="ann")
    assert [(s["kind"], s["adopted"]) for s in found["steps"]] == [
        ("repetition", True), ("wordy", True), ("llm", True),
    ]  # fmt: skip
    assert found["prompt"] == "Judge irony." and found["words_after"] < found["words_before"]
    saved = storage.get_prompt_version(function_id, found["saved_version"])
    assert (saved["prompt"], saved["score"], saved["username"]) == ("Judge irony.", 1, "ann")
    assert "refactored: repetition, wordy, llm" == saved["note"]


def test_harmful_suggestions_are_not_adopted(wordy):
    function_id, replies = wordy
    replies["rewrite"] = '{"prompt": "Judge."}'
    found = refactoring.test(function_id)
    assert not found["steps"][-1]["adopted"] and "rony" in found["prompt"]
    for bad, note in (("no", "no prompt"), ('{"prompt": "{x}"}', "placeholders"),
                      (json.dumps({"prompt": found["prompt"]}), "changed nothing")):  # fmt: skip
        replies["rewrite"] = bad
        assert note in refactoring.test(function_id)["notes"][-1]
    assert len(refactoring.test(function_id, use_llm=False)["steps"]) == 2


def test_a_saved_version_can_be_refactored(wordy):
    function_id, _ = wordy
    storage.save_prompt_version(function_id, "Judge irony. Please be fair.", "user")
    found = refactoring.test(function_id, 1, use_llm=False)
    assert found["original_prompt"] == "Judge irony. Please be fair."
    assert found["prompt"] == "Judge irony. Be fair."
    with pytest.raises(ValueError, match="no prompt version"):
        refactoring.suggest(function_id, 9)
    with pytest.raises(KeyError):
        refactoring.suggest("unknown")


def test_nothing_is_adopted_without_evidence(wordy):
    function_id, _ = wordy
    set_provider(MockProvider())
    mocked = refactoring.test(function_id)
    assert mocked["is_mock"] and not mocked["changed"] and not mocked["steps"]

    @register(test_cases=["a"])
    def unjudged(text):
        return use_prompt("Please answer.")

    found = refactoring.test(unjudged._autopromptix_id)
    assert not found["changed"] and "No answer is judged" in found["notes"][-1]

    @register(test_cases=["a"], scorer=lambda output, expected: 7)
    def unscored(text):
        return use_prompt("Please answer.")

    found = refactoring.test(unscored._autopromptix_id)
    assert not found["changed"] and "could not be scored" in found["notes"][-1]

    @register(test_cases=[("a", "a")])
    def no_prompt(text):
        return text

    with pytest.raises(ValueError, match="use_prompt"):
        refactoring.test(no_prompt._autopromptix_id)
