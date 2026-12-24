"""A prompt that scored higher only by luck is not an improvement."""

import random

import pytest

from autopromptix.core import test as register
from autopromptix.core import test_runner as runner
from autopromptix.core import use_prompt
from autopromptix.core.evidence import lead_is_real

CASES = [(f"case {i}", "yes") for i in range(12)]


def run(func, **options):
    options.setdefault("auto_improve", False)
    return runner.run(func._autopromptix_id, **options)


def scripted(good_calls):
    """A function whose n-th round of twelve calls has ``good_calls[n]`` right answers."""
    count = iter(range(10_000))

    @register(test_cases=CASES, target_score=1.0)
    def answer(text):
        use_prompt("Old.")
        number = next(count)
        return "yes" if number % 12 < good_calls[number // 12] else "no"

    return answer


def test_a_lucky_first_score_is_not_adopted():
    # Old, new, and new again, which is no better than the old one.
    report = run(scripted([6, 9, 6]), prompts=["New."])
    assert not report.improved and report.best_prompt == "Old."
    assert report.best_score == report.initial_score == 0.5
    version = report.versions[1]
    assert version["confirmed"] is False and version["score"] == 0.5
    assert any("no clear lead" in note for note in report.notes)
    assert len(report.results) == 24


def test_an_unlucky_first_score_of_the_old_prompt_is_noticed():
    report = run(scripted([4, 8, 8, 8]), prompts=["New."])
    assert not report.improved


def test_a_real_lead_is_adopted_with_its_second_score():
    report = run(scripted([3, 12, 11, 3]), prompts=["New."])
    assert report.improved and report.best_prompt == "New."
    assert report.versions[1]["confirmed"] is True
    assert report.best_score == pytest.approx(11 / 12)


def test_a_version_that_is_not_higher_is_measured_once():
    calls = []

    @register(test_cases=CASES, target_score=1.0)
    def steady(text):
        calls.append(use_prompt("Old."))
        return "no"

    report = run(steady, prompts=["New."])
    assert len(calls) == 24 and report.versions[1]["confirmed"] is None


def test_callbacks_see_each_result_once_and_while_it_runs():
    seen = []

    @register(test_cases=CASES[:3], target_score=1.0)
    def shouted(text):
        order.append(("call", len(seen)))
        return "yes" if use_prompt("Old.") == "New." else "no"

    order = []
    callback = seen.append
    runner.add_test_callback(callback)
    try:
        run(shouted, prompts=["New."])
    finally:
        runner._callbacks.remove(callback)
    assert [r.prompt_version for r in seen] == ["v0"] * 3 + ["v0.1"] * 3
    assert order[:3] == [("call", 0), ("call", 1), ("call", 2)]


def test_equal_prompts_seldom_look_like_an_improvement():
    chance = random.Random(7)

    @register(test_cases=CASES, target_score=1.0)
    def coin(text):
        use_prompt("Old.")
        return "yes" if chance.random() < 0.7 else "no"

    won = sum(run(coin, prompts=["A.", "B."]).improved for _ in range(40))
    assert won <= 8  # Without the second measurement it is about 24.


def test_lead_is_real():
    old, new = [0, 0, 0, 1], [1, 1, 1, 1]
    even = [1, 1, 1, 1]
    assert lead_is_real((new, new), (old, old), even)
    assert not lead_is_real((new, old), (old, old), even)
    # One case more, but the old one differs by as much from itself.
    assert not lead_is_real(([1, 1, 0, 0], [1, 1, 1, 0]), ([1, 0, 1, 0], [0, 1, 1, 0]), even)
    assert not lead_is_real((new, new), (old, old), [0, 0, 0, 0])
