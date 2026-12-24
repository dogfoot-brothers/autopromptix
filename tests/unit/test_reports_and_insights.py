import asyncio
import csv
import io
import json
from datetime import timedelta
from xml.etree import ElementTree

import pytest

from autopromptix.core import (
    insights,
    optimize_many,
    plugins,
    prompt_improver,
    storage,
    test as register,
    test_runner,
    use_param,
    use_prompt,
)
from autopromptix.core.reports import prompt_diff, render_reports, write_report
from autopromptix.core.storage import timestamp
from autopromptix.core.test_data_pool import load_cases


@pytest.fixture
def reports():
    @register(test_cases=[("=1+1", "good"), ("<script>alert(1)</script>|x\x00", "good")])
    def sample(text):
        return "good" if "Never guess" in use_prompt("Answer `it`.") else text

    report = test_runner.run(sample._autopromptix_id).to_dict()
    return [report, {"function_id": "app.broken", "passed": False, "error": "no <cases>"}]


# Reports ----------------------------------------------------------------------


def test_html_report(reports):
    text = render_reports(reports, "html")
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert "no &lt;cases&gt;" in text and "0 of 2 functions" in text
    assert "+Never guess" in text  # What the best prompt changes.


def test_markdown_report(reports):
    text = render_reports(reports, "md")
    assert "<script>" not in text.replace("\\<script\\>", "")
    assert "\\|x" in text and "Could not run: no \\<cases\\>" in text
    assert "```text\nAnswer `it`." in text or "```text\nYou are" in text


def test_csv_report(reports):
    rows = list(csv.DictReader(io.StringIO(render_reports(reports, "csv"))))
    assert rows[0]["input"] == "'=1+1"  # Not a formula.
    assert rows[-1]["error"] == "no <cases>"
    assert len(rows) == len(reports[0]["results"]) + 1


def test_junit_agrees_with_the_result_of_the_function():
    @register(test_cases=[("a", "a"), ("b", "other")], target_score=0.5)
    def half(text):
        return text

    report = test_runner.run(half._autopromptix_id, auto_improve=False).to_dict()
    suite = ElementTree.fromstring(render_reports([report], "xml")).find("testsuite")
    assert (suite.get("tests"), suite.get("failures"), suite.get("errors")) == ("2", "0", "0")
    assert suite.find(".//failure") is None
    assert suite.find(".//system-out").text.startswith("score 0.00, target 0.50")


def test_junit_report(reports):
    root = ElementTree.fromstring(render_reports(reports, "xml").encode())
    first, second = root
    assert (first.get("tests"), first.get("failures"), first.get("errors")) == ("2", "2", "0")
    assert "Expected: good" in first[0][0].text
    assert second[0][0].tag == "error"


def test_reports_of_runs_without_a_replaceable_prompt():
    @register(test_cases=[("q", "good")], test_types=["temperature"])
    def fixed(text):
        system_prompt = "Never changes."  # noqa: F841
        return "good" if use_param("temperature", 1.0) == 0.3 else "bad"

    report = test_runner.run(fixed._autopromptix_id).to_dict()
    assert report["improved"] and report["best_prompt"] is None
    for format in ("html", "md", "csv", "json", "xml"):
        assert "fixed" in render_reports([report], format)
    assert insights.find(fixed._autopromptix_id) == []


def test_errors_in_reports():
    @register(test_cases=["q"])
    def broken(text):
        raise RuntimeError("no luck")

    report = test_runner.run(broken._autopromptix_id).to_dict()
    root = ElementTree.fromstring(render_reports([report], "xml"))
    assert "no luck" in root[0][0][0].get("message")
    assert "no luck" in render_reports([report], "md")


def test_report_files_and_formats(reports, tmp_path):
    write_report(reports, str(tmp_path / "new" / "report.JSON"))
    assert json.loads((tmp_path / "new" / "report.JSON").read_text("utf-8")) == reports
    plugins.load()
    plugins.add_report("txt", lambda found: f"{len(found)} reports")
    write_report(reports, str(tmp_path / "report.txt"))
    assert (tmp_path / "report.txt").read_text() == "2 reports"
    with pytest.raises(ValueError, match="'pdf'.*html.*txt"):
        write_report(reports, str(tmp_path / "report.pdf"))
    assert prompt_diff("a", "a") == ""


# Prompt history ---------------------------------------------------------------


def test_runs_fill_the_prompt_history(reports):
    function_id = reports[0]["function_id"]
    best, first = storage.get_prompt_versions(function_id)
    assert (first["prompt"], first["source"]) == ("Answer `it`.", "code")
    assert (best["prompt"], best["source"]) == (reports[0]["best_prompt"], "run")
    assert best["score"] == reports[0]["best_score"] > first["score"]
    test_runner.run(function_id)
    assert len(storage.get_prompt_versions(function_id)) == 2


def test_given_prompts_are_measured_even_without_a_search():
    @register(test_cases=[("q", "good")])
    def sample(text):
        return "good" if "please" in use_prompt("Answer.") else "bad"

    function_id = sample._autopromptix_id
    storage.save_prompt_version(function_id, "Answer, please.", "user", "politer", "ann")
    report = test_runner.run(
        function_id, auto_improve=False, prompts=["Answer, please.", "Answer!"]
    )
    assert [v["version"] for v in report.versions] == ["v0", "v0.1", "v0.2"]
    assert report.best_prompt == "Answer, please."
    scores = {v["prompt"]: v["score"] for v in storage.get_prompt_versions(function_id)}
    assert scores["Answer, please."] == 1.0 and scores["Answer!"] < 1.0
    with pytest.raises(ValueError, match="prompts"):
        test_runner.run(function_id, prompts="Answer")


# Insights -----------------------------------------------------------------------


def saved_run(number, score=0.9, passed=(True, True), prompt="P", seconds=0.1, best=None, **other):
    results = [
        {
            "test_name": f"case_{i}", "prompt_version": "v0", "input": i, "expected_output": i,
            "actual_output": i, "score": float(ok), "success": True, "passed": ok, "error": None,
            "duration": seconds, "metadata": {},
        }
        for i, ok in enumerate(passed)
    ]  # fmt: skip
    storage.save_run(
        {
            "run_id": f"r{number}", "function_id": "m.f", "initial_score": score,
            "best_score": 0.95 if best else score, "target_score": 0.8, "case_count": 2,
            "results": results, "initial_prompt": prompt, "best_prompt": best or prompt,
            "improved": bool(best), "passed": score >= 0.8, **other,
        }
    )  # fmt: skip


def kinds():
    return {insight["kind"]: insight for insight in insights.find()}


def test_nothing_is_said_without_enough_runs():
    assert insights.find() == []
    saved_run(1)
    saved_run(2, score=0.1, passed=(False, True), seconds=9)
    assert kinds() == {}


def test_regressions_and_slower_calls():
    for number in range(3):
        saved_run(number)
    saved_run(4, score=0.5, seconds=2.0)
    found = kinds()
    assert set(found) == {"regression", "slower"}
    assert "0.50" in found["regression"]["message"] and "0.90" in found["regression"]["message"]
    assert found["regression"]["run_id"] == "r4"


def test_runs_with_other_cases_are_not_compared():
    for number in range(3):
        saved_run(number)
    saved_run(4, score=0.2, passed=(True, True, True))
    assert kinds() == {}


def test_failing_and_unstable_cases():
    for number, second in enumerate((True, False, True)):
        saved_run(number, passed=(False, second))
    found = kinds()
    assert "case_0" in found["always_failing"]["message"]
    assert "case_1" in found["unstable"]["message"]
    saved_run(9, passed=(False, False), prompt="Changed")  # Another prompt, another story.
    assert "unstable" not in kinds()


def test_better_prompts_are_pointed_out():
    saved_run(1, best="Better")
    assert kinds()["better_prompt"]["severity"] == "info"


def test_what_helped_is_learned(reports):
    """The rules that helped before come first in later searches."""
    for _ in range(3):
        prompt_improver.learn("m.f", "Answer.", "Answer.\n\nNever guess.", 0.4)
        prompt_improver.learn("m.f", "Answer.", "You are a poet. Answer.", -0.2)
        prompt_improver.learn("m.f", "Answer.", "Answer!", 0.0)
    patterns = {p["change"]: p for p in prompt_improver.patterns()}
    assert patterns["constraints"]["average_gain"] > 0
    assert patterns["constraints"]["helped"] == patterns["constraints"]["tried"] >= 3
    assert patterns["another wording"]["average_gain"] == 0
    assert "constraints" in kinds()["pattern"]["message"]

    improvement = prompt_improver.improve_prompt("m.g", "Say hello.")
    assert "Never guess" in improvement.improved_prompt


def test_the_llm_is_told_what_helped(fake_llm):
    seen = []

    def reply(system, data):
        seen.append(data)
        return '{"improved_prompt": "New"}'

    fake_llm(reply)
    prompt_improver.improve_prompt("m.g", "Say hello.")
    for _ in range(3):
        prompt_improver.learn("m.f", "Answer.", "Answer.\n\nNever guess.", 0.4)
    prompt_improver.improve_prompt("m.g", "Say hello.")
    assert '"constraints": 0.4' not in seen[0] and '"constraints": 0.4' in seen[1]


def test_timeline():
    saved_run(1, score=0.5)
    saved_run(2, score=0.9)
    saved_run(3)
    storage.backend.update("test_runs", {"run_id": "r3"}, {"timestamp": "2000-01-01 00:00:00"})
    today = insights.timeline()
    assert len(today) == 1
    assert (today[0]["date"], today[0]["runs"]) == (timestamp()[:10], 2)
    assert today[0]["average_score"] == pytest.approx(0.7)
    assert today[0]["success_rate"] == 0.5
    assert [day["date"] for day in insights.timeline(days=20_000)][0] == "2000-01-01"
    assert insights.timeline("other") == []
    assert timestamp(timedelta(days=1)) < timestamp()


# Many at once -------------------------------------------------------------------


def test_optimizing_several_requests(fake_llm):
    def reply(system, user):
        if user == "bad" or '"bad"' in user:
            raise RuntimeError("wrong key")
        return "{}"

    fake_llm(reply)
    requests = [{"user_input": "first"}, {"user_input": "bad"}, {"user_input": "third"}]
    first, bad, third = asyncio.run(optimize_many(requests, concurrency=2))
    assert first["best_prompt"].startswith("User request: first")
    assert third["best_prompt"].startswith("User request: third")
    assert "wrong key" in bad["error"]
    for wrong in ([], [{}], ["text"], [{"user_input": "x", "other": 1}], None):
        with pytest.raises(ValueError):
            asyncio.run(optimize_many(wrong))


# Cases from other places ----------------------------------------------------------


@pytest.mark.parametrize(
    "name, text",
    [
        ("cases.csv", "input,expected_output,weight,tags,id\na,1,2,x;y,first\nb,,,,\n"),
        ("cases.json", '[{"input": "a", "expected_output": "1", "weight": 2}, "b"]'),
        ("cases.jsonl", '{"input": "a", "expected_output": "1", "weight": 2}\n\n"b"\n'),
        ("cases.yaml", "- {input: a, expected_output: '1', weight: 2}\n- b\n"),
    ],
)
def test_cases_from_files(tmp_path, name, text):
    (tmp_path / name).write_text(text, encoding="utf-8")

    @register(test_cases=str(tmp_path / name), auto_improve=False, scorer=lambda *_: 1.0)
    def echo(text):
        return text

    first, second = test_runner.run(echo._autopromptix_id).results
    assert (first.input, first.expected_output, first.weight) == ("a", "1", 2)
    assert (second.input, second.expected_output, second.weight) == ("b", None, 1.0)


def test_cases_from_a_function():
    @register(test_cases=lambda: ((str(n), str(n)) for n in range(3)))
    def echo(text):
        return text

    assert test_runner.run(echo._autopromptix_id).case_count == 3


def test_unusable_case_sources(tmp_path):
    files = {"a.txt": "x", "b.json": "{}", "c.csv": "question\nx\n", "d.yaml": "["}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
        with pytest.raises(ValueError):
            load_cases(str(tmp_path / name))
    with pytest.raises(FileNotFoundError):
        load_cases(str(tmp_path / "missing.csv"))
    with pytest.raises(ValueError, match="list"):
        load_cases(5)
