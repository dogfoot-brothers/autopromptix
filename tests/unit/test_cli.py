import itertools
import json
import sys

import pytest

from autopromptix import __version__, cli
from autopromptix.cli import main

MODULE = """
from helper_{n} import VALUE
from autopromptix import autopromptix, use_prompt

@autopromptix.test(test_cases=[("a", "a")])
def good(text):
    return text

@autopromptix.test(test_cases=[("q", "good")])
def improvable(text):
    return "good" if "Never guess" in use_prompt("Answer.") else "bad"
"""

numbers = itertools.count()


@pytest.fixture
def module(tmp_path, monkeypatch):
    """A file with two functions and a neighbour it imports, under a unique name."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    number = next(numbers)
    (tmp_path / f"helper_{number}.py").write_text("VALUE = 1\n")
    path = tmp_path / f"sample_{number}.py"
    path.write_text(MODULE.replace("{n}", str(number)))
    return path


def test_failures_set_the_exit_code(module, capsys):
    assert main(["test", str(module)]) == 1
    output = capsys.readouterr().out
    assert "PASS" in output and "FAIL" in output
    assert "1 passed, 1 failed" in output


def test_one_function_of_a_module(module, capsys):
    assert main(["test", module.stem, "--function", "good"]) == 0
    assert "1 passed, 0 failed" in capsys.readouterr().out


def test_fail_under(module):
    assert main(["test", str(module), "--fail-under", "0"]) == 0


def test_improve_prints_the_prompt(module, capsys):
    # A better prompt was found, but the function itself still fails.
    assert main(["test", str(module), "--function", "improvable", "--improve"]) == 1
    output = capsys.readouterr().out
    assert "Best version found: 1.00" in output
    assert "Never guess" in output


def test_json_output(module, capsys):
    assert main(["test", str(module), "--json"]) == 1
    reports = json.loads(capsys.readouterr().out)
    assert [report["passed"] for report in reports] == [True, False]


def test_errors_exit_with_2(module, capsys):
    assert main(["test", "missing.py"]) == 2
    assert main(["test", "no_such_module"]) == 2
    assert main(["test", str(module), "--function", "nope"]) == 2
    assert main(["test", str(module)]) == 2  # The file was loaded already.
    assert "File not found: missing.py" in capsys.readouterr().err


def test_optimize(capsys):
    assert main(["optimize", "Write a plan", "--product", "Acme", "--require", "Be kind"]) == 0
    captured = capsys.readouterr()
    assert "Write a plan" in captured.out
    assert "mock provider" in captured.err

    assert main(["optimize", "Write a plan", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["is_mock"] is True
    assert main(["optimize", " "]) == 2


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


@pytest.fixture
def stop_at_once(monkeypatch):
    """Press Ctrl+C as soon as the servers run."""

    def interrupt(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_wait", interrupt, raising=True)


def test_serve(module, stop_at_once, capsys):
    arguments = ["serve", "--api-port", "0", "--dashboard-port", "0", "--load", str(module)]
    assert main(arguments) == 0
    output = capsys.readouterr().out
    assert "API: http://127.0.0.1:" in output and "Dashboard: http://127.0.0.1:" in output
    assert "Functions loaded: 2" in output
    assert "Warning" not in output


def test_serve_warns_when_it_is_reachable_from_outside(stop_at_once, capsys):
    assert main(["serve", "--mode", "api", "--host", "0.0.0.0", "--api-port", "0"]) == 0
    assert "there is no login" in capsys.readouterr().out


@pytest.mark.parametrize(
    "source, message",
    [
        ("def broken(:\n", "SyntaxError"),
        ("undefined_name\n", "NameError"),
        ("raise SystemExit(0)\n", "SystemExit"),
    ],
)
def test_a_file_that_cannot_be_loaded_exits_with_2(module, capsys, source, message):
    path = module.with_name(f"broken_{next(numbers)}.py")
    path.write_text(source)
    assert main(["test", str(path)]) == 2
    error = capsys.readouterr().err
    assert f"Cannot load {path}" in error and message in error
    assert path.stem not in sys.modules


def test_a_function_that_cannot_run_does_not_hide_the_others(module, capsys):
    with module.open("a") as file:
        file.write("\n@autopromptix.test()\ndef no_cases(text):\n    return text\n")
    assert main(["test", str(module)]) == 2
    output = capsys.readouterr().out
    assert "PASS" in output and "FAIL" in output
    assert "ERROR" in output and "no test cases" in output
    assert "1 passed, 1 failed, 1 could not run" in output


def test_json_output_with_a_function_that_cannot_run(module, capsys):
    with module.open("a") as file:
        file.write("\n@autopromptix.test()\ndef no_cases(text):\n    return text\n")
    assert main(["test", str(module), "--json"]) == 2
    reports = json.loads(capsys.readouterr().out)
    assert [report["passed"] for report in reports] == [True, False, False]
    assert "no test cases" in reports[2]["error"]


def test_methods_are_chosen_by_class(module, capsys):
    path = module.with_name(f"methods_{next(numbers)}.py")
    method = """
class {name}:
    @staticmethod
    @autopromptix.test(test_cases=[("a", "a")])
    def echo(text):
        return text
"""
    path.write_text(
        "from autopromptix import autopromptix\n"
        + method.format(name="First")
        + method.format(name="Second")
    )
    assert main(["test", str(path), "--function", "Second.echo"]) == 0
    output = capsys.readouterr().out
    assert f"{path.stem}.Second.echo" in output and "1 passed" in output
