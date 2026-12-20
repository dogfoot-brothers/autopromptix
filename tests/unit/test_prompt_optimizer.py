import asyncio
import json
from threading import Event

import pytest

from autopromptix.core import PromptOptimizer, optimize_prompt_simple, optimize_prompt_streaming
from autopromptix.core.prompt_optimizer import build_request


def optimize(**options):
    return asyncio.run(optimize_prompt_simple(**options))


async def collect(stream):
    return [update async for update in stream]


def test_build_request_fills_in_defaults():
    request = build_request(" Write ", exclude_keywords=[" a ", " "], evaluation_weights=None)
    assert request.user_input == "Write"
    assert request.expected_output
    assert request.exclude_keywords == ["a"]
    assert request.evaluation_weights == {}


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"user_input": " "}, "user_input is required"),
        ({"user_input": 5}, "user_input must be a string"),
        ({"user_input": "x", "exclude_keywords": "never"}, "list of strings"),
        ({"user_input": "x", "evaluation_weights": [1]}, "must be an object"),
        ({"user_input": "x", "evaluation_weights": {"other": 1}}, "Unknown evaluation_weights"),
        ({"user_input": "x", "evaluation_weights": {"product_name": -1}}, "at least 0"),
    ],
)
def test_build_request_explains_mistakes(arguments, message):
    with pytest.raises(ValueError, match=message):
        build_request(**arguments)


@pytest.mark.parametrize(
    "text, direction",
    [
        ("Write a project plan", "Structure"),
        ("사업 계획 작성", "Structure"),
        ("Technical comparison", "Expertise"),
        ("Sales email", "Persuasiveness"),
        ("How to bake", "Actionability"),
        ("Say hi", "Specificity"),
    ],
)
def test_direction_without_an_llm(text, direction):
    analysis = asyncio.run(PromptOptimizer().analyze_user_input(text))
    assert analysis["direction"] == direction


def test_variations_hold_the_requirements():
    request = build_request("Write", "Good", "Acme", ["never"], ["Be kind"])
    analysis = {"direction": "Structure", "instructions": "Use headings"}
    mutations = dict(PromptOptimizer().generate_mutations(request, analysis))
    assert list(mutations) == ["base", "custom", "structure", "format"]
    assert "Acme" not in mutations["base"]
    for name in ("custom", "structure", "format"):
        assert all(text in mutations[name] for text in ("Acme", "never", "Be kind"))


def test_mock_run_is_labelled():
    result = optimize(user_input="Write a plan")
    assert result["is_mock"] and result["score_improvement"] == 0
    assert result["evaluation_method"] == "heuristic"
    assert [t["name"] for t in result["all_trials"]] == ["base", "structure", "format"]


def test_heuristic_evaluation():
    request = build_request("x", "red fox", "Acme", ["bad", "worse"], ["mention foxes"])

    def breakdown(output):
        return asyncio.run(PromptOptimizer().evaluate_output(output, request))["breakdown"]

    assert breakdown("Acme red fox")["product_name"] == 1
    assert breakdown("red fox")["product_name"] == 0
    assert breakdown("fine")["exclude_keywords"] == 1
    assert breakdown("bad")["exclude_keywords"] == 0.6
    assert breakdown("bad worse")["exclude_keywords"] == 0
    assert breakdown("mention")["custom_requirements"] == 0.5


def test_weights():
    def score(weights):
        request = build_request("x", "y", "Acme", evaluation_weights=weights)
        return asyncio.run(PromptOptimizer().evaluate_output("Acme", request))["score"]

    assert score({"expected_output": 0}) == 1
    assert score({"expected_output": 0, "product_name": 0}) == 0.5


def llm(grades):
    """A fake LLM: answers with its prompt, and grades by words in the answer."""

    def reply(system, data):
        if system.startswith("Choose how"):
            return json.dumps({"direction": "Structure", "instructions": "Use headings"})
        if system.startswith("Grade"):
            response = json.loads(data)["response"]
            grade = next((g for word, g in grades.items() if word in response), 10)
            return json.dumps(
                {"expected_output": grade, "custom_requirements": grade, "reasoning": "weak"}
            )
        if system.startswith("Improve a prompt"):
            return json.dumps({"prompt": "Refined prompt"})
        return f"Answer to: {system}"

    return reply


def test_refines_the_best_variation(fake_llm):
    fake_llm(llm({"Refined": 95, "headings": 50}))
    result = optimize(user_input="Say hi", custom_mutators=["Be kind"])
    assert result["best_prompt"] == "Refined prompt"
    assert (result["best_variant"], result["best_score"]) == ("refined_1", 0.95)
    assert (result["initial_score"], result["score_improvement"]) == (0.1, 0.85)
    assert result["generations_completed"] == 2
    assert (result["evaluation_method"], result["is_mock"]) == ("llm", False)


def test_does_not_refine_at_the_target(fake_llm):
    fake_llm(llm({"headings": 90}))
    assert optimize(user_input="Say hi")["generations_completed"] == 1


def test_unusable_replies_fall_back(fake_llm):
    fake_llm(lambda system, data: "no json here")
    result = optimize(user_input="Say hi", custom_mutators=["Be kind"])
    assert result["evaluation_method"] == "heuristic"
    assert result["generations_completed"] == 1


def test_one_failed_variation_is_skipped(fake_llm):
    answer = llm({"headings": 80})

    def reply(system, data):
        if "Use this structure" in system:
            raise RuntimeError("timeout")
        if system.startswith("Improve a prompt"):
            raise RuntimeError("refining failed")
        return answer(system, data)

    fake_llm(reply)
    result = optimize(user_input="Say hi")
    assert result["errors"] == ["format: timeout"]
    assert result["best_variant"] == "structure"


def test_missing_base_gives_no_improvement_figure(fake_llm):
    answer = llm({"headings": 90})

    def reply(system, data):
        if system.endswith("addresses the request."):
            raise RuntimeError("timeout")
        return answer(system, data)

    fake_llm(reply)
    result = optimize(user_input="Say hi")
    assert result["initial_score"] is None and result["score_improvement"] is None


def test_fails_when_every_variation_fails(fake_llm):
    def reply(system, data):
        if system.startswith("Choose how"):
            return "{}"
        raise RuntimeError("invalid key")

    fake_llm(reply)
    with pytest.raises(RuntimeError, match="invalid key"):
        optimize(user_input="Say hi")


def test_events_and_stopping():
    updates = asyncio.run(collect(optimize_prompt_streaming("Say hi")))
    kinds = [update["type"] for update in updates]
    assert kinds[:3] == ["status", "analysis", "mutations"]
    assert kinds[3:6] == ["evaluation_start", "llm_response", "evaluation_result"]
    assert kinds[-1] == "final_results"
    assert all(update["data"]["message"] for update in updates)

    stop = Event()
    stop.set()
    updates = asyncio.run(collect(optimize_prompt_streaming("Say hi", stop_event=stop)))
    assert updates[-1]["type"] == "stopped"


def test_stopping_before_a_refinement(fake_llm):
    stop = Event()
    fake_llm(llm({}))

    async def watch():
        updates = []
        async for update in optimize_prompt_streaming("Say hi", stop_event=stop):
            updates.append(update["type"])
            if update["data"].get("trial", {}).get("name") == "format":
                stop.set()
        return updates

    updates = asyncio.run(watch())
    assert updates[-2:] == ["evaluation_result", "stopped"]
