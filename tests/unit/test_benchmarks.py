"""The benchmarks have to run, since the README points to them."""

import csv
import json
import runpy
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "benchmarks"


@pytest.fixture
def improvement(monkeypatch, tmp_path):
    def run(*arguments):
        monkeypatch.setattr(sys, "argv", ["improvement.py", *arguments])
        runpy.run_path(str(FOLDER / "improvement.py"), run_name="__main__")

    monkeypatch.setenv("AUTOPROMPTIX_STORAGE_DIR", str(tmp_path / "data"))
    return run


def rows(task, part):
    with open(FOLDER / task / f"{part}.csv", encoding="utf-8", newline="") as file:
        return [(row["input"], row["expected_output"]) for row in csv.DictReader(file)]


@pytest.mark.parametrize("task", ["tickets", "reviews"])
def test_the_check_cases_are_new(task):
    search, check = rows(task, "search"), rows(task, "check")
    assert not {text for text, _ in search} & {text for text, _ in check}
    assert {label for _, label in search} == {label for _, label in check}
    assert len(check) > len(search)


def test_it_measures_on_cases_that_the_writer_never_sees(improvement, fake_llm, tmp_path, capsys):
    answers = dict(rows("tickets", "search") + rows("tickets", "check"))
    shown = []

    def reply(system_prompt, user_input):
        if "improve system prompts" in system_prompt:
            shown.append(user_input)
            return json.dumps({"improved_prompt": "Threats are an escalation.", "reason": "-"})
        right = answers[user_input]
        return "billing" if right == "escalation" and "Threats" not in system_prompt else right

    fake_llm(reply)
    improvement("tickets", "--output", str(tmp_path / "result.json"))
    (result,) = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))["results"]
    assert result["new_prompt"] == "Threats are an escalation."
    assert (result["check_before"]["right"], result["check_after"]["right"]) == (32, 40)
    assert result["chance"] < 0.05
    assert shown and not any(text in s for text, _ in rows("tickets", "check") for s in shown)
    assert "| tickets | 0.80 → 1.00 | 32/40" in capsys.readouterr().out


def test_a_good_prompt_is_kept(improvement, fake_llm, capsys):
    answers = dict(rows("reviews", "search") + rows("reviews", "check"))
    fake_llm(lambda system_prompt, user_input: answers[user_input])
    improvement("reviews")
    assert "no better prompt found" in capsys.readouterr().out


def test_a_failed_request_is_no_result(improvement, fake_llm):
    def reply(system_prompt, user_input):
        raise RuntimeError("overloaded")

    fake_llm(reply)
    with pytest.raises(RuntimeError, match="overloaded"):
        improvement("reviews")


def test_the_simulation_runs():
    simulate = runpy.run_path(str(FOLDER / "adoption.py"))["simulate"]
    first, ours = simulate("only fits the cases it was written from", 0.25, 10)
    assert 0 <= ours <= first <= 1
