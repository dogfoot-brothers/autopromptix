"""Cases that the LLM does not see show whether its prompt helps in general."""

import json

import pytest

from autopromptix.core import test as register
from autopromptix.core import test_runner as runner
from autopromptix.core import use_prompt
from autopromptix.core.evidence import average_lead
from autopromptix.core.reports import describe_held_out, render_reports
from autopromptix.core.usage_advice import suggest

ITEMS = [f"item-{i:02}" for i in range(12)]


def classifier(right, count=12, **settings):
    """A function whose answers are right if ``right(prompt, text)``."""

    cases = [{"id": text, "input": text, "expected_output": "yes"} for text in ITEMS[:count]]

    @register(test_cases=cases, target_score=1.0, **settings)
    def classify(text):
        return "yes" if right(use_prompt("Old."), text) else "no"

    return classify


@pytest.fixture
def writer(fake_llm):
    """An LLM that writes ``prompt(the inputs it was shown)``. Returns the inputs of each call."""

    def install(prompt):
        calls = []

        def reply(system_prompt, user_input):
            calls.append([text for text in ITEMS if text in user_input])
            return json.dumps({"improved_prompt": prompt(calls[-1]), "reason": "Because."})

        fake_llm(reply)
        return calls

    return install


def run(func, **options):
    return runner.run(func._autopromptix_id, **{"max_iterations": 2, **options})


def all_but(hidden):
    """A prompt that fits every case but the held-out ones."""
    return lambda shown: f"Say yes to {', '.join(sorted(set(ITEMS) - set(hidden)))}."


def memorize(shown):
    return f"Say yes to {', '.join(shown)}."


def test_the_llm_never_sees_the_held_out_cases(writer):
    calls = writer(lambda shown: f"Try {len(calls)}.")
    report = run(classifier(lambda prompt, text: False), max_iterations=10)
    held_out = report.held_out["cases"]
    assert len(held_out) == 3 and len(calls) == 2
    assert set(held_out) < set(ITEMS)
    assert all(shown and not set(held_out) & set(shown) for shown in calls)
    # Every version is still measured on all cases.
    assert all(sum(r.prompt_version == v["version"] for r in report.results) == 12
               for v in report.versions)  # fmt: skip


def test_a_prompt_that_helps_in_general_is_adopted(writer):
    writer(lambda shown: "General.")
    report = run(classifier(lambda prompt, text: prompt == "General."))
    assert report.improved and report.best_prompt == "General."
    assert report.held_out["initial_score"] == 0 and report.held_out["best_score"] == 1
    assert report.versions[1]["overfitted"] is False
    assert not any("did not see" in note for note in report.notes)
    label = "3 cases that the LLM did not see: 0.00 before, 1.00 now"
    assert describe_held_out(report.to_dict()) == label
    for format in ("md", "html"):
        assert label in render_reports([report.to_dict()], format)


def test_a_prompt_that_does_worse_on_unseen_cases_is_not_adopted(writer):
    def right(prompt, text):
        return text in ITEMS[7:] if prompt == "Old." else text in prompt

    writer(lambda shown: "Useless.")
    hidden = run(classifier(right)).held_out["cases"]
    writer(all_but(hidden))
    report = run(classifier(right))
    version = report.versions[1]
    assert version["score"] > report.initial_score and version["confirmed"] is True
    assert version["overfitted"] is True
    assert not report.improved and report.best_prompt == "Old."
    assert report.held_out["best_score"] == report.held_out["initial_score"]
    assert describe_held_out(report.to_dict()) == ""
    assert any("did not see" in note and "not adopted" in note for note in report.notes)
    assert "worse on unseen cases" in render_reports([report.to_dict()], "html")


def test_a_gain_on_the_shown_cases_alone_is_pointed_out(writer):
    writer(memorize)
    report = run(classifier(lambda prompt, text: text in prompt))
    assert report.improved and report.best_score == pytest.approx(5 / 12)
    assert report.held_out["best_score"] == 0
    assert any("More cases would show that" in note for note in report.notes)


def test_the_search_ends_when_only_unseen_cases_fail(writer):
    writer(lambda shown: "Useless.")
    hidden = run(classifier(lambda prompt, text: False)).held_out["cases"]
    calls = writer(all_but(hidden))
    report = run(classifier(lambda prompt, text: text in prompt), max_iterations=10)
    assert report.held_out["cases"] == hidden and len(calls) == 1
    assert any("cannot learn more" in note for note in report.notes)


@pytest.mark.parametrize(
    "count, share, hidden",
    [(7, None, 0), (8, None, 2), (12, None, 3), (12, 0, 0), (12, 0.5, 6), (4, 0.25, 1),
     (3, 0.5, 1), (2, 0.1, 1), (1, 0.5, 0)],
)  # fmt: skip
def test_how_many_cases_are_held_out(writer, count, share, hidden):
    writer(lambda shown: "New.")
    report = run(classifier(lambda prompt, text: False, count, holdout=share))
    assert len(report.held_out["cases"] if report.held_out else []) == hidden


def test_the_worst_case_is_always_shown_and_good_ones_are_held_out_too(writer):
    calls = writer(lambda shown: "New.")
    for bad in ITEMS:
        report = run(classifier(lambda prompt, text: text != bad))
        assert bad in calls[-1] and bad not in report.held_out["cases"]


def test_cases_without_weight_are_not_held_out(writer):
    writer(lambda shown: "New.")
    cases = [{"input": text, "expected_output": "yes", "weight": i % 2, "id": text}
             for i, text in enumerate(ITEMS)]  # fmt: skip
    report = run(classifier(lambda prompt, text: False), test_cases=cases, holdout=0.5)
    assert report.held_out and all(int(name[-2:]) % 2 for name in report.held_out["cases"])


def test_nothing_is_held_out_without_an_llm_that_writes():
    report = run(classifier(lambda prompt, text: prompt != "Old."), max_iterations=3)
    assert report.improved and report.held_out is None


def test_given_prompts_do_not_have_to_pass_the_unseen_cases(writer):
    writer(memorize)
    report = run(classifier(lambda prompt, text: prompt == "Given."), prompts=["Given."])
    assert report.best_prompt == "Given." and report.held_out is None


@pytest.mark.parametrize("share", [-0.1, 0.6])
def test_an_impossible_share_is_refused(share):
    with pytest.raises(ValueError, match="holdout"):
        register(holdout=share)(lambda text: text)
    with pytest.raises(ValueError, match="holdout"):
        run(classifier(lambda prompt, text: True), holdout=share)


def test_an_overfitted_version_is_no_way_to_save():
    storage = runner.storage
    report = run(classifier(lambda prompt, text: False), auto_improve=False).to_dict()
    now = {**report["versions"][0], "input_tokens": 900, "output_tokens": 100}
    cheap = {**now, "version": "v1", "input_tokens": 90, "output_tokens": 10, "score": 0.5}
    for overfitted in (False, True):
        report["versions"] = [now, {**cheap, "overfitted": overfitted}]
        storage.save_run({**report, "run_id": f"run-{overfitted}"})
        found = [s for s in suggest(storage, report["function_id"]) if s["kind"] == "fewer_tokens"]
        assert bool(found) is not overfitted


def test_average_lead():
    assert average_lead(([1, 0], [1, 1]), ([0, 0], [0, 0]), [1, 1]) == 0.75
    assert average_lead(([1, 0], [1, 0]), ([0, 1], [0, 1]), [1, 3]) == -0.5
