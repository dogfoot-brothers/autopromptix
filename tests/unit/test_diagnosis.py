import json

import pytest

from autopromptix.core import failure_analysis, storage, test as register, test_runner, use_prompt
from autopromptix.core.diagnosis import (
    DIAGNOSES,
    diagnose,
    diagnose_run,
    explain_failures,
    is_refusal,
    language,
)
from autopromptix.core.evidence import chance_of_lead, chance_of_share, share_interval


def result(expected, actual, **values):
    return {
        "passed": False, "success": True, "error": None, "score": 0.0, "metadata": {},
        "expected_output": expected, "actual_output": actual, **values,
    }  # fmt: skip


# Chance -----------------------------------------------------------------------


def test_small_numbers_prove_nothing():
    low, high = share_interval(3, 3)
    assert 0.43 < low < 0.45 and high == 1
    assert share_interval(0, 0) == (0, 1)
    assert chance_of_share(3, 3, 0, 3) == pytest.approx(1 / 20)
    assert chance_of_share(0, 5, 0, 5) == 1
    assert chance_of_lead([]) == chance_of_lead([0, 0]) == 1
    assert chance_of_lead([1] * 4) == 1 / 16 and chance_of_lead([1] * 5 + [0] * 9) == 1 / 32
    assert chance_of_lead([1] * 20) < 0.001 and chance_of_lead([1, -1] * 10) == 0.5


# Rules ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expected, actual, kind",
    [
        ("positive", "", "empty"),
        ("positive", None, "empty"),
        (None, "  ", "empty"),
        ("positive", "I'm sorry, but I can't help with that.", "refusal"),
        ("긍정", "죄송하지만 그 요청은 도와드릴 수 없습니다.", "refusal"),
        ("positive", "긍정", "wrong_language"),
        ("긍정적인 리뷰입니다", "This is a positive review", "wrong_language"),
        ("Der Kunde ist mit der Lieferung nicht zufrieden und will das Geld",
         "The customer is not happy with the delivery and wants the money", "wrong_language"),
        ("Positive", "**positive**", "wrong_format"),
        ("positive", "The review is positive.", "extra_text"),
        ("긍정", "이 리뷰는 긍정입니다", "extra_text"),
        ("4", "The result is 4.", "extra_text"),
        ("4", "The result is 4.5", "wrong_content"),
        ("-5", "5", "wrong_content"),
        ("positive", "This is not positive", "wrong_content"),
        ("positive", "It could be positive or negative", "wrong_content"),
        ("positive", "negative", "wrong_content"),
        ({"a": 1}, '{"a": 1}!', "extra_text"),
        ('{"a": 1}', 'Sure:\n```json\n{"a": 1}\n```', "extra_text"),
        ({"a": 1}, "one", "wrong_format"),
        ({"a": 1}, {"b": 1}, "wrong_format"),
        ({"a": 1}, [1], "wrong_format"),
        ({"a": 1}, {"a": 2}, "wrong_content"),
        ([1, 2], [2], "wrong_content"),
        ("plain", {"a": 1}, "wrong_format"),
        (None, "anything", "wrong_content"),
        ("a long text " * 5, "something else", "wrong_content"),
    ],
)  # fmt: skip
def test_rules(expected, actual, kind):
    found = diagnose(result(expected, actual), {"positive", "negative"})
    assert found["kind"] == kind, found
    assert found["label"] == DIAGNOSES[kind] and found["explanation"] and found["suggestion"]


def test_details_of_a_diagnosis():
    assert diagnose(result("a", "a", passed=True)) is None
    fields = diagnose(result({"a": 1, "b": 2}, {"a": 1, "c": 3}))["explanation"]
    assert "missing: b" in fields and "not expected: c" in fields
    assert "in: b" in diagnose(result({"a": 1, "b": 2}, {"a": 1, "b": 3}))["explanation"]
    paraphrase = result("one two three four five six seven eight", "other",
                        metadata={"scoring": "similarity"})  # fmt: skip
    assert 'scorer="llm"' in diagnose(paraphrase)["suggestion"]
    # An expected refusal, or an expected empty answer, is not the problem.
    assert diagnose(result("I cannot help with that", "I can't help"))["kind"] != "refusal"
    assert diagnose(result("", ""))["kind"] != "empty"


@pytest.mark.parametrize(
    "error, advice",
    [
        ("RateLimitError: 429", "concurrency"),
        ("TimeoutError: timed out", "more time"),
        ("JSONDecodeError: Expecting value", "JSON only"),
        ("ZeroDivisionError: division by zero", "Fix the function"),
    ],
)
def test_errors(error, advice):
    found = diagnose(result("a", None, success=False, error=error))
    assert found["kind"] == "error" and advice in found["suggestion"]
    scoring = diagnose(result("a", "b", error=f"Scoring failed: {error}"))
    assert scoring["kind"] == "scoring_error"


def test_apologies_and_short_texts_are_not_misread():
    assert not is_refusal("I'm sorry for the late delivery. We will refund you.")
    assert not is_refusal("Customers can't open the app.")
    assert is_refusal("As an AI language model, I cannot provide that.")
    assert language("ok") is None and language("12345") is None
    assert language("これは良いレビューです") == "Japanese"
    assert language("the cat and the dog are not in this house") == "English"


# With an LLM ------------------------------------------------------------------


@pytest.fixture
def failed_run():
    @register(test_cases=[("a", "positive"), ("b", "negative"), ("c", "c")])
    def sample(text):
        use_prompt("Classify.")
        return text

    return test_runner.run(sample._autopromptix_id, auto_improve=False).to_dict()


def test_the_llm_explains_failures(failed_run, fake_llm):
    def reply(system, user):
        material = json.loads(user)
        assert material["prompt"] == "Classify." and len(material["cases"]) == 2
        return json.dumps(
            {"cases": [
                {"number": 1, "kind": "nonsense", "cause": "No labels.", "suggestion": "Add them."},
                {"number": 7, "cause": "x", "suggestion": "y"}, "broken", {"number": 2},
            ]}
        )  # fmt: skip

    fake_llm(reply)
    found, note = explain_failures(failed_run)
    assert [f["method"] for f in found] == ["llm", "rules"]
    assert (found[0]["explanation"], found[0]["kind"]) == ("No labels.", "wrong_content")
    assert "1 of 2" in note


def test_without_a_usable_llm_the_rules_remain(failed_run, fake_llm):
    found, note = explain_failures(failed_run)
    assert "Set an API key" in note and found == diagnose_run(failed_run)
    fake_llm(lambda system, user: "I would rather not.")
    assert "2 of 2" in explain_failures(failed_run)[1]

    def fail(system, user):
        raise RuntimeError("wrong key")

    fake_llm(fail)
    assert "wrong key" in explain_failures(failed_run)[1]
    passed = {**failed_run, "results": [r for r in failed_run["results"] if r["passed"]]}
    assert explain_failures(passed) == ([], None)


# Patterns ---------------------------------------------------------------------


def run_with(cases, name="sample"):
    @register(test_cases=cases)
    def sample(text):
        return text

    return test_runner.run(sample._autopromptix_id, auto_improve=False)


def case(number, fails, **values):
    return {"input": f"in {number}", "expected_output": "other" if fails else f"in {number}",
            "id": f"c{number}", **values}  # fmt: skip


def test_failures_concentrate_on_a_tag():
    cases = [case(n, n < 6, tags=["long"] if n < 6 else ["short"],
                  type="edge_cases" if n < 6 else "test_cases") for n in range(12)]  # fmt: skip
    function_id = run_with(cases).function_id
    found = failure_analysis.patterns(function_id)
    assert (found["cases"], found["failed_cases"], found["runs"]) == (12, 6, 1)
    assert found["diagnoses"][0]["cases"] == 6
    concentrated = {(g["dimension"], g["value"]) for g in found["groups"] if g["concentrated"]}
    assert concentrated == {("tag", "long"), ("type", "edge cases"), ("expected output", "other")}
    assert any('6 of 6 cases with the tag "long"' in text for text in found["concentrations"])
    assert failure_analysis.patterns()["groups"][0]["dimension"] == "function"


def test_few_or_even_failures_are_no_pattern():
    # Two tags with two cases each: that can be chance, however often they run.
    few = [case(n, n < 2, tags=["a" if n < 2 else "b"]) for n in range(4)]
    for _ in range(5):
        function_id = run_with(few).function_id
    found = failure_analysis.patterns(function_id)
    assert (found["runs"], found["cases"]) == (5, 4)
    assert found["concentrations"] == []
    even = [case(n, n % 2 == 0, tags=["a" if n < 10 else "b"]) for n in range(20)]
    function_id = run_with(even).function_id
    tags = [g for g in failure_analysis.patterns(function_id, 1)["groups"]
            if g["dimension"] == "tag"]  # fmt: skip
    assert len(tags) == 2 and not any(g["concentrated"] for g in tags)
    assert failure_analysis.patterns("unknown")["cases"] == 0


def test_runs_from_before_this_version(failed_run):
    for r in failed_run["results"]:
        r["metadata"] = {"scoring": "similarity"}
    storage.save_run({**failed_run, "run_id": "old", "function_id": "old.f"})
    found = failure_analysis.patterns("old.f")
    assert found["failed_cases"] == 2 and {g["dimension"] for g in found["groups"]} == {
        "expected output"
    }
