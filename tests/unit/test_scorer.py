import pytest

from autopromptix.core import (
    composite_score,
    cosine_similarity,
    evaluate_prompt_quality,
    final_score_with_forbidden_check,
    keyword_coverage,
    plugins,
    rouge_l_score,
    similarity_score,
    structure_score,
    test_runner,
)
from autopromptix.core import test as register
from autopromptix.core.scorer import contains, llm_judge_score


@pytest.mark.parametrize("metric", [cosine_similarity, rouge_l_score])
def test_text_metrics(metric):
    assert metric("the cat sat", "the cat sat") == pytest.approx(1)
    assert metric("안녕하세요 반갑습니다", "안녕하세요 반갑습니다") == pytest.approx(1)
    assert metric("red", "blue") == 0
    assert metric("", "blue") == 0
    assert 0 < metric("the cat sat", "the dog sat") < 1
    assert 0 < metric("학교에 갔습니다", "학교로 갔습니다") < 1


def test_rouge_respects_order_and_cosine_does_not():
    assert cosine_similarity("a b c", "c b a") == pytest.approx(1)
    assert rouge_l_score("a b c", "c b a") == pytest.approx(1 / 3)


def test_similarity_of_equal_values_is_one():
    assert similarity_score("Positive", " positive ") == 1
    assert similarity_score({"a": 1}, {"a": 1}) == 1
    assert similarity_score(None, "x") == 0
    assert similarity_score("positive", "negative") == 0


def test_contains_matches_whole_words():
    assert contains("You can.", "can")
    assert not contains("You cannot.", "can")
    assert contains("C++ is fine", "c++")
    assert contains("삼성전자가 발표", "삼성전자")
    assert not contains("text", " ")


def test_keyword_coverage():
    assert keyword_coverage("red green", ["red", "blue"]) == 0.5
    assert keyword_coverage("anything", []) == 1


def test_structure_score():
    assert structure_score("word") == 0
    text = "# Title\n\n- " + "word " * 60
    assert structure_score(text) == 1
    assert structure_score("word " * 30) == pytest.approx(0.1)
    assert structure_score("word " * 600) == pytest.approx(0.2)


def test_composite_score_weights():
    assert composite_score("a", "a", weights={"cosine": 2}) == pytest.approx(1)
    assert composite_score("a", "b", weights={"cosine": 1, "keywords": 1}) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        composite_score("a", "b", weights={"cosine": 0})


def test_forbidden_words():
    assert final_score_with_forbidden_check(0.9, "fine", ["bad"]) == 0.9
    assert final_score_with_forbidden_check(0.9, "bad", ["bad"]) == pytest.approx(0.6)
    assert final_score_with_forbidden_check(0.5, "bad worse", ["bad", "worse"]) == 0


def test_evaluate_prompt_quality():
    result = evaluate_prompt_quality(
        "good result",
        "good result",
        forbidden_words=["result"],
        custom_criteria={"min_length": 5, "max_length": 5, "contains_phrase": "Good"},
    )
    assert result["custom_criteria"] == {"min_length": 0, "max_length": 1, "contains_phrase": 1}
    assert result["components"]["forbidden_penalty"] == pytest.approx(0.3)
    expected = (result["base_score"] - 0.3) * 0.8 + 2 / 3 * 0.2
    assert result["final_score"] == pytest.approx(expected)
    with pytest.raises(ValueError, match="Unknown criteria"):
        evaluate_prompt_quality("a", "b", custom_criteria={"minlength": 1})


def test_llm_judge(fake_llm):
    fake_llm(lambda system, data: 'Sure: {"score": 80, "reasoning": "ok"}')
    assert llm_judge_score("out", "exp", "in") == 0.8
    fake_llm(lambda system, data: '{"score": 900}')
    assert llm_judge_score("out", "exp") == 1
    fake_llm(lambda system, data: "no idea")
    with pytest.raises(ValueError, match="no score"):
        llm_judge_score("out", "exp")


@pytest.mark.parametrize("name, output, expected, score", [
    ("exact", " Positive\n", "positive", 1), ("exact", "Positive.", "positive", 0),
    ("exact", 3, "3", 1), ("exact", {"a": 1}, {"a": 1}, 1),
    ("contains", "It is positive.", "Positive", 1), ("contains", "cannot", "can", 0),
    ("contains", "refund in 5 days", ["refund", "sorry"], 0.5),
    ("json", '{"a": 1, "b": 2, "c": 3}', {"a": 1, "b": 3}, 0.5),
    ("json", {"a": None}, '{"a": null, "b": null}', 0.5),
    ("json", 'Here: {"a": 1}', {"a": 1}, 0), ("json", "[1]", {"a": 1}, 0),
    ("json", "[1, 2]", [1, 2], 1), ("similarity", "yes", "yes", 1),
])  # fmt: skip
def test_scorers_by_name(name, output, expected, score):
    @register(test_cases=[("a", expected)], scorer=name)
    def answer(text):
        return output

    (result,) = test_runner.run(answer._autopromptix_id, auto_improve=False).results
    assert (result.error, result.score) == (None, score)
    assert result.metadata["scoring"] == name


@pytest.mark.parametrize("name, expected, message", [
    ("exact", None, "needs an expected output"), ("contains", " ", "no expected text"),
])  # fmt: skip
def test_scorers_by_name_need_something_to_compare(name, expected, message):
    @register(test_cases=[{"input": "a", "expected_output": expected}], scorer=name)
    def answer(text):
        return "a"

    (result,) = test_runner.run(answer._autopromptix_id, auto_improve=False).results
    assert message in result.error


def test_a_plugin_can_replace_a_scorer():
    plugins.add_scorer("exact", lambda output, expected: 0.3)

    @register(test_cases=[("a", "a")], scorer="exact")
    def answer(text):
        return text

    assert test_runner.run(answer._autopromptix_id, auto_improve=False).initial_score == 0.3
