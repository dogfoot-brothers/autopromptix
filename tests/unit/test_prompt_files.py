"""Improving prompts that are files, with the command and over MCP."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from autopromptix.cli import main
from autopromptix.core import coding_agents, get_test_registry, test_runner
from autopromptix.core.prompt_files import PromptFile, fitting_scorer

# For a new Python, also where the package is not installed.
ENVIRONMENT = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[2])}
SKILL = "---\nname: mood\ndescription: Finds the mood\n---\n\nSay the mood.\n"


@pytest.fixture
def llm(fake_llm):
    """Answers well only if the prompt says "One word", and proposes that."""

    def reply(system_prompt, user_input):
        if "improve system prompts" in system_prompt:
            old = json.loads(user_input)["current_prompt"]
            return json.dumps({"improved_prompt": f"{old}\nOne word.", "reason": "Shorter."})
        return "good" if "One word" in system_prompt else "I would say that it is quite good."

    return fake_llm(reply)


@pytest.fixture
def files(tmp_path):
    """A skill and ten cases for it, in the current folder."""
    (tmp_path / "SKILL.md").write_bytes(SKILL.encode())
    cases = [{"id": f"c{i}", "input": f"text {i}", "expected_output": "good"} for i in range(10)]
    (tmp_path / "cases.json").write_text(json.dumps(cases))
    return tmp_path


# The file --------------------------------------------------------------------


@pytest.mark.parametrize("mark, end", [("", "\n"), ("\ufeff", "\r\n")])
def test_writing_keeps_everything_around_the_prompt(tmp_path, mark, end):
    path = tmp_path / "SKILL.md"
    path.write_bytes((mark + SKILL.replace("\n", end)).encode())
    file = PromptFile.read(path)
    assert file.prompt == "Say the mood."
    file.write("Say it.\nTwo lines.")
    changed = SKILL.replace("Say the mood.", "Say it.\nTwo lines.").replace("\n", end)
    assert path.read_bytes().decode() == mark + changed


def test_a_rule_in_the_text_is_not_front_matter(tmp_path):
    path = tmp_path / "prompt.md"
    path.write_text("Rules\n\n---\n\nMore rules\n")
    assert PromptFile.read(path).prompt == "Rules\n\n---\n\nMore rules"


def test_a_file_that_changed_is_not_overwritten(files):
    file = PromptFile.read("SKILL.md")
    (files / "SKILL.md").write_text("Mine.")
    with pytest.raises(ValueError, match="was changed"):
        file.write("Better.")
    assert (files / "SKILL.md").read_text() == "Mine."


@pytest.mark.parametrize("content", [b"", b"---\nname: x\n---\n", b"\xff\xfe\x00"])
def test_a_file_without_a_prompt_is_refused(tmp_path, content):
    (tmp_path / "bad.md").write_bytes(content)
    with pytest.raises(ValueError):
        PromptFile.read(tmp_path / "bad.md")


def test_ids_tell_files_of_the_same_name_apart(files, llm):
    ids = set()
    for folder in ("a", "b"):
        (files / folder).mkdir()
        (files / folder / "SKILL.md").write_text("Say it.")
        ids.add(PromptFile.read(f"{folder}/SKILL.md").register([("a", "b")]))
    assert ids == {"prompt_files.a_SKILL_md", "prompt_files.b_SKILL_md"}


@pytest.mark.parametrize("name, as_file", [("CLAUDE.md", True), ("AGENTS.md", True),
                                           ("SKILL.md", False)])  # fmt: skip
def test_only_coding_agents_get_instructions_as_a_file(files, monkeypatch, name, as_file):
    asked = []

    async def ask(self, system_prompt, user_input, **options):
        asked.append(options)
        return "good"

    monkeypatch.setattr(coding_agents.shutil, "which", lambda name: name)
    monkeypatch.setattr(coding_agents.CodingAgentProvider, "ask", ask)
    (files / name).write_text("Say the mood.")
    function_id = PromptFile.read(name).register([("a", "good")], "claude-code")
    assert test_runner.run(function_id, auto_improve=False).passed
    assert asked == [{"as_file": True} if as_file else {}]


@pytest.mark.parametrize("expected, scorer", [
    (["good", "bad"], "similarity"),
    (["Say sorry, and offer a refund within the next five days.", "good"], "llm"),
    ([{"name": "Ann"}, {"name": "Bo"}], "json"),
    ([None, None], "similarity"),
])  # fmt: skip
def test_the_expected_outputs_choose_the_scorer(expected, scorer):
    assert fitting_scorer([(f"text {i}", value) for i, value in enumerate(expected)]) == scorer


def test_improve_grades_free_text_by_its_meaning(files, fake_llm, capsys):
    fake_llm(lambda system, user: '{"score": 90}' if "You grade" in system else "It was superb.")
    case = {"input": "a", "expected_output": "The guest was very happy with the room."}
    (files / "free.json").write_text(json.dumps([case]))
    command = ["improve", "SKILL.md", "--cases", "free.json", "--check"]
    assert main(command) == 0
    assert "an LLM grades" in capsys.readouterr().err
    assert main([*command, "--scorer", "similarity"]) == 1
    assert "an LLM grades" not in capsys.readouterr().err


# The command -----------------------------------------------------------------


def test_improve_shows_the_difference_and_leaves_the_file(files, llm, capsys):
    assert main(["improve", "SKILL.md", "--cases", "cases.json"]) == 0
    shown = capsys.readouterr()
    assert "+One word." in shown.out and "2 cases that the LLM did not see" in shown.out
    assert "--write" in shown.err
    assert (files / "SKILL.md").read_bytes() == SKILL.encode()


def test_improve_writes_when_told_to(files, llm):
    assert main(["improve", "SKILL.md", "--cases", "cases.json", "--write"]) == 0
    text = (files / "SKILL.md").read_text()
    assert text == SKILL.replace("mood.\n", "mood.\nOne word.\n")
    # Now the file itself reaches the target.
    assert main(["improve", "SKILL.md", "--cases", "cases.json", "--check"]) == 0


def test_check_only_measures(files, llm, capsys):
    assert main(["improve", "SKILL.md", "--cases", "cases.json", "--check", "--json"]) == 1
    (report,) = json.loads(capsys.readouterr().out)
    assert len(report["versions"]) == 1


def test_improve_needs_an_llm(files, capsys):
    assert main(["improve", "SKILL.md", "--cases", "cases.json"]) == 2
    assert "--provider claude-code" in capsys.readouterr().err


# MCP -------------------------------------------------------------------------


def call(name, **arguments):
    """The result of a tool, or the text of its error."""
    pytest.importorskip("mcp")
    from mcp import Client

    from autopromptix.core.runtime import run_sync
    from autopromptix.mcp_server import create_server

    async def ask():
        async with Client(create_server()) as client:
            return await client.call_tool(name, arguments)

    result = run_sync(ask())
    text = result.content[0].text if result.content else "null"
    return text if result.is_error else json.loads(text)


def test_an_agent_can_improve_a_file(files, llm):
    found = call("improve_prompt", file="SKILL.md", cases="cases.json")
    assert found["better_prompt"] == "Say the mood.\nOne word."
    assert "+One word." in found["difference"] and "did not see" in found["held_out"]
    assert found["failed_count"] == 10 and len(found["failed_cases"]) == 8
    assert found["scored_by"] == ["similarity"]
    assert (files / "SKILL.md").read_bytes() == SKILL.encode()


def test_an_agent_can_measure_its_own_versions(files, llm):
    cases = [{"input": "a", "expected_output": "good"}]
    found = call("measure_prompt", file="SKILL.md", cases=cases, prompts=["One word.", "Hm."])
    assert found["better_prompt"] == "One word."
    assert [v["confirmed"] for v in found["versions"]] == [None, True, None]


def test_an_agent_can_test_functions(llm):
    from autopromptix.core import test as register
    from autopromptix.core import use_prompt

    @register(test_cases=[("a", "a")])
    def echo(text):
        use_prompt("Echo.")
        return text

    assert [f["prompt"] for f in [call("list_functions")] if isinstance(f, dict)] == ["Echo."]
    assert call("test_function", function_id=echo._autopromptix_id)["passed"]
    assert "No such function" in call("test_function", function_id="nothing")


def test_an_agent_reads_why_something_failed(files, llm):
    for file in ("../secret.md", str(files.parent / "secret.md")):
        assert "is not in" in call("measure_prompt", file=file, cases="cases.json")
    assert "is not in" in call("measure_prompt", file="SKILL.md", cases="../cases.json")
    assert "File not found" in call("measure_prompt", file="none.md", cases="cases.json")
    assert not get_test_registry()


def test_an_agent_learns_that_no_llm_is_configured(files):
    assert "No LLM is configured" in call("measure_prompt", file="SKILL.md", cases="cases.json")


def test_the_server_speaks_over_standard_output(files):
    """Whatever the loaded code prints must not get between the messages."""
    pytest.importorskip("mcp")
    from mcp import Client, StdioServerParameters

    from autopromptix.core.runtime import run_sync

    (files / "noisy_app.py").write_text(
        "from autopromptix import autopromptix\nprint('loading')\n"
        "@autopromptix.test(test_cases=[('a', 'a')])\n"
        "def echo(text):\n    print('running')\n    return text\n"
    )
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "autopromptix", "mcp", "noisy_app.py"], cwd=files,
        env=ENVIRONMENT,
    )  # fmt: skip

    async def ask():
        async with Client(server) as client:
            names = {tool.name for tool in (await client.list_tools()).tools}
            result = await client.call_tool("test_function", {"function_id": "noisy_app.echo"})
            return names, json.loads(result.content[0].text)

    names, found = run_sync(ask())
    assert names == {"measure_prompt", "improve_prompt", "list_functions", "test_function"}
    assert found["passed"]


def test_the_extra_is_named_when_it_is_missing(files):
    code = "import sys; sys.modules['mcp'] = None; from autopromptix.cli import main; main(['mcp'])"
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=ENVIRONMENT
    )
    assert "autopromptix[mcp]" in done.stderr
