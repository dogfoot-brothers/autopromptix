"""Cases that the LLM does not see show whether its prompt helps in general."""

import json

import pytest

from autopromptix.core import test as register
from autopromptix.core import test_runner as runner
from autopromptix.core import use_prompt
from autopromptix.core.evidence import gain_is_clear, lead_per_case
from autopromptix.core.reports import describe_held_out, render_reports
from autopromptix.core.usage_advice import suggest

ITEMS = [f"item-{i:02}" for i in range(24)]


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


def all_but(missed):
    """A prompt that fits every case but these."""
    return lambda shown: f"Say yes to {', '.join(sorted(set(ITEMS) - set(missed)))}."


def fits(prompt, text):
    """The prompt helps with the cases that it names."""
    return text in prompt


def hidden_cases(writer, right, count=12):
    """Which cases a run holds out. It is always the same choice."""
    writer(lambda shown: "Useless.")
    return run(classifier(right, count)).held_out["cases"]


def memorize(shown):
    return f"Say yes to {', '.join(shown)}."


def test_the_llm_never_sees_the_held_out_cases(writer):
    calls = writer(lambda shown: f"Try {len(calls)}.")
    report = run(classifier(lambda prompt, text: False), max_iterations=10)
    held_out = report.held_out["cases"]
    assert len(held_out) == 6 and len(calls) == 2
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
    label = "6 cases that the LLM did not see: 0.00 before, 1.00 now"
    assert describe_held_out(report.to_dict()) == label
    for format in ("md", "html"):
        assert label in render_reports([report.to_dict()], format)


def test_a_prompt_that_does_worse_on_unseen_cases_is_not_adopted(writer):
    def right(prompt, text):
        return text in ITEMS[8:] if prompt == "Old." else text in prompt

    writer(all_but(hidden_cases(writer, right)[-3:]))
    report = run(classifier(right))
    version = report.versions[1]
    assert version["score"] > report.initial_score and version["confirmed"] is True
    assert version["overfitted"] is True
    assert not report.improved and report.best_prompt == "Old."
    assert report.held_out["best_score"] == report.held_out["initial_score"] > 0
    assert describe_held_out(report.to_dict()) == ""
    assert any("did not see" in note and "not adopted" in note for note in report.notes)
    assert "no clear gain on unseen cases" in render_reports([report.to_dict()], "html")


def test_a_gain_on_the_shown_cases_alone_is_not_enough(writer):
    writer(memorize)
    report = run(classifier(fits))
    assert report.versions[1]["confirmed"] is True and report.versions[1]["overfitted"] is True
    assert not report.improved and report.best_score == 0


@pytest.mark.parametrize(
    "count, gained, adopted, chance",
    # Of 6 held-out cases two are enough, but that is no proof. Of 12 it takes five.
    [(12, 1, False, None), (12, 2, True, "25%"), (12, 5, True, None),
     (24, 4, False, None), (24, 5, True, None)],
)  # fmt: skip
def test_how_much_a_prompt_has_to_gain_on_unseen_cases(writer, count, gained, adopted, chance):
    hidden = hidden_cases(writer, fits, count)
    assert len(hidden) == count // 2
    writer(all_but(hidden[gained:]))
    report = run(classifier(fits, count))
    assert report.improved is adopted
    luck = [note for note in report.notes if "could be luck" in note]
    assert bool(luck) is bool(chance) and all(chance in note for note in luck)


def test_the_search_ends_if_the_unseen_cases_cannot_show_a_gain(writer):
    calls = writer(lambda shown: "New.")
    report = run(classifier(lambda prompt, text: text in ITEMS[3:]))
    assert not calls and len(report.versions) == 1 and report.held_out is None
    assert any("too few to show" in note and "holdout=0" in note for note in report.notes)
    report = run(classifier(lambda prompt, text: text in ITEMS[3:] or prompt == "New."), holdout=0)
    assert calls and report.improved
    # Of four that fail, two are held out. That is enough.
    writer(lambda shown: "New.")
    assert run(classifier(lambda prompt, text: text in ITEMS[4:])).held_out


def test_the_search_ends_when_only_unseen_cases_fail(writer):
    hidden = hidden_cases(writer, fits)
    calls = writer(all_but(hidden[2:]))
    report = run(classifier(fits), max_iterations=10)
    assert report.held_out["cases"] == hidden and len(calls) == 1
    assert any("cannot learn more" in note for note in report.notes)


@pytest.mark.parametrize(
    "count, share, hidden",
    [(7, None, 0), (8, None, 4), (12, None, 6), (12, 0, 0), (12, 0.25, 3), (5, 0.5, 2),
     (1, 0.5, 0)],
)  # fmt: skip
def test_how_many_cases_are_held_out(writer, count, share, hidden):
    writer(lambda shown: "New.")
    report = run(classifier(lambda prompt, text: False, count, holdout=share))
    assert len(report.held_out["cases"] if report.held_out else []) == hidden


def test_the_worst_case_is_always_shown_and_good_ones_are_held_out_too(writer):
    calls = writer(lambda shown: "New.")
    for number, bad in enumerate(ITEMS[:12]):
        poor = {ITEMS[(number + step) % 12] for step in range(1, 6)}

        def grade(text, expected):
            return 0.0 if text == bad else 0.5 if text in poor else 1.0

        cases = [{"id": text, "input": text, "expected_output": text} for text in ITEMS[:12]]

        @register(test_cases=cases, target_score=1.0, scorer=grade)
        def repeat(text):
            use_prompt("Old.")
            return text

        hidden = set(run(repeat).held_out["cases"])
        assert bad in calls[-1] and bad not in hidden
        assert hidden & poor and hidden - poor


def test_cases_without_weight_are_not_held_out(writer):
    writer(lambda shown: "New.")
    cases = [{"input": text, "expected_output": "yes", "weight": i % 2, "id": text}
             for i, text in enumerate(ITEMS[:16])]  # fmt: skip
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


def test_lead_per_case():
    assert lead_per_case(([1, 0], [1, 1]), ([0, 0], [0, 0]), [1, 1]) == [1, 0.5]
    assert lead_per_case(([1, 0], [1, 0]), ([0, 1], [0, 1]), [1, 3]) == [1, -3]


@pytest.mark.parametrize(
    "gains, room, clear",
    [([], 0, False), ([1], 1, False), ([1, 1], 2, True), ([1, 1, 1, -1], 5, False),
     ([1, 1, 1, 1, -1], 5, True), ([1] * 4 + [0] * 6, 10, False), ([1] * 5 + [0] * 5, 10, True),
     ([-1, -1], 5, False), ([0.1, 0.1], 5, True)],
)  # fmt: skip
def test_what_is_a_clear_gain(gains, room, clear):
    assert gain_is_clear(gains, room) is clear
