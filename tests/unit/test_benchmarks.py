"""The benchmarks have to run, since the README points to them."""

import csv
import hashlib
import io
import json
import runpy
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(FOLDER))

import public_data  # noqa: E402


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
    assert [(v["prompt"], v["confirmed"]) for v in result["versions"]] == [
        ("Threats are an escalation.", True)
    ]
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


@pytest.fixture
def snarks(monkeypatch, tmp_path):
    """A made-up file in place of the real one. Returns how often it was downloaded."""
    # Digits spread the texts, so that none are alike.
    examples = [
        {"input": hashlib.sha256(str(n).encode()).hexdigest(), "target": f"({'AB'[n % 2]})"}
        for n in range(150)
    ]
    content = json.dumps({"canary": "-", "examples": examples}).encode()
    downloads = []

    def urlopen(url, timeout):
        downloads.append(url)
        return io.BytesIO(content)

    monkeypatch.setattr(public_data, "DATA", tmp_path / "public")
    monkeypatch.setattr(public_data.urllib.request, "urlopen", urlopen)
    dataset = public_data.DATASETS["snarks"]
    sha256 = hashlib.sha256(content).hexdigest()
    monkeypatch.setitem(public_data.DATASETS, "snarks", replace(dataset, sha256=sha256))
    return downloads


def test_a_dataset_is_downloaded_once_and_split_the_same_way(snarks):
    search, check = public_data.load("snarks")
    assert Counter(answer for _, answer in search) == {"(A)": 15, "(B)": 15}
    assert Counter(answer for _, answer in check) == {"(A)": 50, "(B)": 50}
    assert not set(search) & set(check)
    assert public_data.load("snarks") == (search, check)
    assert len(snarks) == 1


def test_another_version_of_a_dataset_is_refused(snarks, monkeypatch):
    changed = replace(public_data.DATASETS["snarks"], sha256="0" * 64)
    monkeypatch.setitem(public_data.DATASETS, "snarks", changed)
    with pytest.raises(ValueError, match="https://.* is not the expected version"):
        public_data.load("snarks")
    assert not public_data.DATA.exists()  # The next try has to download it again.


def test_a_damaged_file_is_refused(snarks):
    public_data.load("snarks")
    (public_data.DATA / "snarks.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="snarks.json is not the expected version"):
        public_data.load("snarks")


def test_of_similar_questions_only_one_is_taken():
    story = "A machine starts if both wires touch the battery. Did the {} wire cause it?"
    rows = [(story.format(color), "Yes") for color in ("red", "blue", "black")]
    rows.append(("Tom pushed the vase and it fell. Did Tom break it?", "Yes"))
    search, check = public_data.split(rows, 1, 1)
    assert len(search) == len(check) == 1
    assert sum("machine" in text for text, _ in search + check) == 1
    with pytest.raises(ValueError, match="not enough different cases with the answer Yes"):
        public_data.split(rows, 2, 1)


def test_the_banking_prompt_names_the_topics_of_the_dataset():
    prompt = (FOLDER / "banking" / "prompt.md").read_text(encoding="utf-8")
    named = {word.strip(",\n") for word in prompt.split() if "_" in word}
    assert len(named) == 10 and all("transfer" in name for name in named)
    text = "text,category\nWhere is it?,pending_transfer\nMy PIN,change_pin\n"
    assert public_data._transfers(text) == [("Where is it?", "pending_transfer")]


def test_it_measures_on_a_public_dataset(improvement, fake_llm, snarks, tmp_path):
    answers = dict(public_data._big_bench(public_data.download("snarks")))
    check = [text for text, _ in public_data.load("snarks")[1]]
    shown = []

    def reply(system_prompt, user_input):
        if "improve system prompts" in system_prompt:
            shown.append(user_input)
            return json.dumps({"improved_prompt": "Look for irony.", "reason": "-"})
        return answers[user_input] if "irony" in system_prompt else "(A)"

    fake_llm(reply)
    improvement("snarks", "--output", str(tmp_path / "result.json"))
    (result,) = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))["results"]
    assert (result["check_before"]["right"], result["check_after"]["right"]) == (50, 100)
    # 30 cases, twice for each prompt, the new prompt itself, and the check with both.
    assert result["requests"] == 30 * 4 + 1 + 100 * 2
    assert shown and not any(text in message for text in check for message in shown)


@pytest.mark.parametrize("holdout", [0, None])
@pytest.mark.parametrize(
    "scenario", ["only fits the cases it was written from", "as good, but right in other cases"]
)
def test_the_simulation_runs(scenario, holdout):
    simulate = runpy.run_path(str(FOLDER / "adoption.py"))["simulate"]
    first, ours = simulate(scenario, 12, holdout, 10)
    assert 0 <= ours <= first <= 1
