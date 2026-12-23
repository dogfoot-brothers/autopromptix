import io
import json
import sys

import pytest

from autopromptix import cli_pool
from autopromptix.cli import main
from autopromptix.core import test_data_manager as manager


@pytest.fixture
def pool(monkeypatch, capsys):
    """Run ``autopromptix pool ...`` and return the exit code and what it printed."""
    monkeypatch.setattr(cli_pool.getpass, "getuser", lambda: "ann")

    def run(*arguments, typed=""):
        monkeypatch.setattr(sys, "stdin", io.StringIO(typed))
        code = main(["pool", *arguments])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run


def test_working_with_a_pool(pool, tmp_path):
    assert "safety" in pool("templates")[1]
    code, output, _ = pool("create", "p", "--template", "classification")
    assert code == 0 and "version 1 with 8 cases" in output
    assert pool("create", "p")[0] == 2

    options = "--input hi --expected 5 --id mine --priority high --tag a --tag b --type edge"
    pool("add", "p", *options.split(), "--weight", "2", "--category", "c")
    case = manager.get_test_case("p", "mine")
    assert (case.expected_output, case.priority, case.weight) == ("5", "high", 2)
    assert case.tags == ["a", "b"]
    pool("edit-case", "p", "mine", "--expected", "5", "--json-values", "--note", "a number")
    assert manager.get_test_case("p", "mine").expected_output == 5
    assert pool("edit-case", "p", "mine")[0] == 2
    assert "Not valid JSON" in pool("edit-case", "p", "mine", "--input", "{", "--json-values")[2]
    pool("edit", "p", "--description", "New", "--category", "reviews")
    assert pool("edit", "p")[0] == 2
    assert "hi -> 5  [edge, high, c, #a, #b]" in pool("show", "p")[1]
    assert "mine" not in pool("show", "p", "--version", "1")[1]
    assert json.loads(pool("show", "p", "--json")[1])["description"] == "New"
    assert pool("show", "p", "--version", "99")[0] == 2
    assert pool("remove-case", "p", "mine", "p_001")[0] == 0
    assert "p  7 cases, version 5" in pool("list")[1]

    history = pool("versions", "p")[1].splitlines()
    assert len(history) == 5
    assert "7 cases  ann  Deleted mine, p_001  <- now" in history[0]
    assert "a number" in history[2]
    changes = pool("diff", "p", "3")[1]
    assert "~ description: Sort texts" in changes and "- mine  hi -> 5" in changes
    assert "~ mine  expected_output: 5 => 5" in pool("diff", "p", "2", "3")[1]
    assert "the same" in pool("diff", "p", "5")[1]
    assert "version 6" in pool("restore", "p", "1", "--author", "bob")[1]
    assert manager.get_versions("p")[0]["author"] == "bob"

    path = manager.pools_dir / "p_test_cases.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Irony", "Sarcasm"), "utf-8")
    assert "edited by hand" in pool("list")[1]
    assert "edited by hand" in pool("show", "p")[1]
    assert "edited by hand" in pool("versions", "p")[1]


def test_deleting(pool):
    pool("create", "p")
    assert 'pool restore "p" 1' in pool("delete", "p")[1]
    assert "can be restored" in pool("show", "p")[2]
    assert pool("restore", "p", "1")[0] == 0
    assert "all its versions" in pool("delete", "p", "--purge")[1]
    assert pool("delete", "p")[0] == pool("versions", "p")[0] == 2
    assert "letters, digits" in pool("delete", "../p")[2]


@pytest.mark.parametrize("ending", ["json", "jsonl", "yml", "csv"])
def test_files(pool, tmp_path, ending):
    pool("create", "p", "--template", "translation")
    path = tmp_path / f"cases.{ending}"
    assert pool("export", "p", "--output", str(path))[0] == 0
    assert "6 added, 0 updated" in pool("import", "copy", str(path))[1]
    copy, original = manager.load_pool("copy"), manager.load_pool("p")
    assert copy.cases_by_id() == original.cases_by_id()
    assert "6 unchanged" in pool("import", "copy", str(path), "--replace")[1]
    assert "번역" in pool("export", "p", "--format", "csv")[1]


def test_importing_what_is_not_there(pool, tmp_path):
    assert pool("import", "p", "missing.csv")[0] == 2
    (tmp_path / "cases.txt").write_text("x")
    assert "Unknown format" in pool("import", "p", "cases.txt")[2]


def test_check_for_ci(pool):
    assert pool("check")[0] == 2
    pool("create", "good", "--template", "classification")
    pool("create", "bad")
    pool("add", "bad", "--input", "x")
    assert pool("check", "good") == (0, "OK       good\n", "")
    code, output, _ = pool("check")
    assert code == 0 and "WARNING  bad: Only 1 of at least 5" in output
    assert pool("check", "--fail-on", "warning")[0] == 1
    assert pool("check", "good", "--fail-on", "info")[0] == 0
    pool("add", "bad", "--input", "x", "--expected", "1")
    pool("add", "bad", "--input", "x", "--expected", "2")
    code, output, _ = pool("check", "--json", "--min-cases", "2")
    assert code == 1 and json.loads(output)["bad"][0]["kind"] == "contradiction"
    assert pool("check", "--fail-on", "never")[0] == 0
    assert pool("check", "unknown")[0] == 2


def test_generating(pool, fake_llm, tmp_path):
    pool("create", "greeting")
    code, _, error = pool("generate", "greeting")
    assert code == 2 and "nothing was generated" in error

    names = ["Ann", "Bob", "Cid", "Dee"]
    fake_llm(lambda *_: json.dumps({"cases": [{"input": name} for name in names]}))
    code, output, error = pool("generate", "greeting")
    assert [json.loads(line)["input"] for line in output.splitlines()] == names
    assert "Nothing was stored" in error
    assert pool("generate", "greeting", "--review")[1].endswith("Nothing was accepted\n")
    assert manager.load_pool("greeting").version == 1

    assert "Added 1 cases" in pool("generate", "greeting", "--review", typed="n\nwhat\ny\nq\n")[1]
    pool("generate", "greeting", "--review", typed="n\na\n")
    stored = [case.input for case in manager.load_pool("greeting").all_cases]
    assert stored == ["Bob", "Cid", "Dee"]

    path = tmp_path / "new.jsonl"
    assert "pool import" in pool("generate", "greeting", "--output", str(path))[2]
    pool("import", "greeting", str(path))
    assert manager.load_pool("greeting").all_cases[-1].tags == ["generated"]


def test_generating_for_a_function(pool, fake_llm, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    (tmp_path / "pool_app.py").write_text(
        "from autopromptix import autopromptix\n\n"
        "@autopromptix.test(test_data_pool='names')\ndef greet(name):\n    '''Greets.'''\n"
    )
    asked = []
    fake_llm(lambda prompt, material: asked.append(material) or '{"cases": []}')
    pool("create", "names")
    assert pool("generate", "names", "--load", "pool_app.py", "--count", "2")[0] == 0
    assert json.loads(asked[0])["function"]["description"] == "Greets."
    del sys.modules["pool_app"]


def test_classifying(pool):
    pool("create", "p")
    pool("add", "p", "--input", "Who are you?")
    pool("add", "p", "--input", "12")
    code, output, error = pool("classify", "p")
    assert code == 0 and "p_001  Who are you?  =>  question #short" in output
    assert "By rules" in error
    assert pool("classify", "p", "--review")[1].endswith("Nothing was accepted\n")
    assert pool("classify", "p", "--method", "llm")[0] == 2
    assert manager.load_pool("p").version == 3
    pool("classify", "p", "--review", typed="n\ny\n")
    assert [case.category for case in manager.load_pool("p").all_cases] == [
        "", "numbers and symbols",
    ]  # fmt: skip


def test_running_only_important_cases(pool, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "path", list(sys.path))
    (tmp_path / "priority_app.py").write_text(
        "from autopromptix import autopromptix\n\n"
        "@autopromptix.test()\ndef names(name):\n    return name\n\n"
        "@autopromptix.test(test_cases=[('a', 'b')])\ndef other(name):\n    return name\n"
    )
    pool("create", "names")
    pool("add", "names", "--input", "a", "--expected", "a", "--priority", "high")
    pool("add", "names", "--input", "b", "--expected", "wrong")
    assert main(["test", "priority_app.py", "--priority", "high"]) == 0
    captured = capsys.readouterr()
    assert "(target 0.85, 1 cases, pool names, version 3)" in captured.out
    assert "SKIP  priority_app.other has no test cases" in captured.err
    del sys.modules["priority_app"]
    assert main(["test", "priority_app.py", "--priority", "high", "--function", "other"]) == 2
    assert "Nothing was tested" in capsys.readouterr().err
    del sys.modules["priority_app"]
