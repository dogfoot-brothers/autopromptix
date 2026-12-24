import json

import pytest

from autopromptix.core import prompt_improver, storage


def test_analysis_rewards_complete_prompts():
    poor = prompt_improver.analyze_prompt("Hi")
    good = prompt_improver.analyze_prompt(
        "You are a translator. You must translate the text. Return JSON. Never add notes. "
        "For example: hello becomes bonjour."
    )
    for score in ("clarity_score", "specificity_score", "completeness_score"):
        assert getattr(good, score) > getattr(poor, score)
    assert good.potential_issues == []
    assert "No role is defined" in poor.potential_issues


def test_parse_system_prompt():
    parsed = prompt_improver.parse_system_prompt(
        "Act as a chef. Given a dish:\n1. List ingredients\n- Explain steps\nAvoid nuts."
    )
    assert parsed["roles"] == ["chef"]
    assert parsed["instructions"][:2] == ["List ingredients", "Explain steps"]
    assert parsed["constraints"] == ["Avoid nuts."]
    assert parsed["context"].startswith("Given a dish")


def test_rules_keep_the_prompt_and_are_not_repeated():
    tried, seen = {}, []
    while True:
        result = prompt_improver.improve_prompt("f", "Say hi to {name}.", tried=tried, save=False)
        if not result.changed:
            break
        assert "Say hi to {name}." in result.improved_prompt
        assert result.method == "rules"
        tried[result.improved_prompt] = 0
        seen.append(result.improved_prompt)
    assert len(seen) == len(set(seen)) >= 3
    assert result.method == "none"


def test_improvement_type_limits_the_rules():
    result = prompt_improver.improve_prompt("f", "Hi", improvement_type="specificity")
    assert "format" in result.improved_prompt
    with pytest.raises(ValueError, match="improvement_type"):
        prompt_improver.improve_prompt("f", "Hi", improvement_type="magic")


def test_proposals_are_saved_as_unmeasured():
    prompt_improver.improve_prompt("f", "Hi")
    assert prompt_improver.get_improvement_history("f")[0]["baseline_score"] is None
    prompt_improver.improve_prompt("g", "Hi", save=False)
    assert storage.get_prompt_improvements("g") == []


def test_llm_sees_different_kinds_of_equally_weak_results(fake_llm):
    requests = []

    def reply(system_prompt, user_input):
        requests.append(json.loads(user_input))
        return json.dumps({"improved_prompt": "Better.", "reason": "test"})

    fake_llm(reply)
    kinds = ["delivery"] * 3 + ["refund"] * 3 + ["exchange", ["a", "list"], None]
    results = [
        {"input": str(i), "expected_output": kind, "actual_output": "?", "score": 0}
        for i, kind in enumerate(kinds)
    ]
    # A lower score still comes first, whatever it expected.
    results[0]["score"] = results[6]["score"] = 0.5
    results += [{**results[7], "input": "good", "expected_output": "new", "score": 0.9}]
    prompt_improver.improve_prompt("m.f", "Sort it.", results)
    shown = [r["input"] for r in requests[0]["weakest_test_results"]]
    assert shown == ["1", "3", "7", "8", "2"]


def test_llm_sees_the_weakest_results(fake_llm):
    requests = []

    def reply(system, data):
        requests.append(json.loads(data))
        return '{"improved_prompt": "Better {name}", "reason": "clearer"}'

    fake_llm(reply)
    results = [{"input": str(i), "score": i / 10} for i in range(8)]
    results[3]["actual_output"] = "x" * 5000
    result = prompt_improver.improve_prompt("f", "Hi {name}", results, tried={"Old": 0.2})

    assert (result.improved_prompt, result.method) == ("Better {name}", "llm")
    assert [r["input"] for r in requests[0]["weakest_test_results"]] == ["0", "1", "2", "3", "4"]
    assert requests[0]["weakest_test_results"][3]["actual"].endswith("[shortened]")
    assert requests[0]["already_tried"] == [{"prompt": "Old", "score": 0.2}]


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        '{"improved_prompt": "lost the placeholder"}',
        '{"improved_prompt": "Hi {name}"}',  # unchanged
    ],
)
def test_unusable_llm_replies_fall_back_to_rules(fake_llm, reply):
    fake_llm(lambda system, data: reply)
    result = prompt_improver.improve_prompt("f", "Hi {name}")
    assert result.method == "rules"
    assert "Hi {name}" in result.improved_prompt


def test_llm_errors_fall_back_to_rules(fake_llm, caplog):
    def fail(system, data):
        raise RuntimeError("quota")

    fake_llm(fail)
    assert prompt_improver.improve_prompt("f", "Hi").method == "rules"
    assert "quota" in caplog.text
