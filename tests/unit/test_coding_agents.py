"""Claude Code and Codex as providers. The outputs are those of the real commands."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from autopromptix.core import ask_llm, coding_agents, get_provider, usage
from autopromptix.core.runtime import run_sync

CLAUDE = {
    "type": "result", "subtype": "success", "is_error": False, "result": "positive 답",
    "modelUsage": {"claude-haiku-4-5": {
        "inputTokens": 11, "outputTokens": 7, "cacheReadInputTokens": 3,
        "cacheCreationInputTokens": 2,
    }},
}  # fmt: skip
CODEX = [
    {"type": "thread.started", "thread_id": "1"},
    {"type": "turn.started"},
    {"type": "item.completed", "item": {"type": "reasoning", "text": "Hm."}},
    {"type": "item.completed", "item": {"type": "agent_message", "text": "First I look."}},
    {"type": "item.completed", "item": {"type": "agent_message", "text": "positive 답"}},
    {"type": "turn.completed",
     "usage": {"input_tokens": 16, "cached_input_tokens": 3, "output_tokens": 7}},
]  # fmt: skip


@pytest.fixture
def command(monkeypatch):
    """Stands in for both commands. ``output`` is what it prints; ``calls`` what it was given."""
    calls = []
    state = SimpleNamespace(output="", code=0, errors="", calls=calls)

    def run(arguments, *, input, cwd, env, **options):
        folder = Path(cwd)
        files = {
            path.name: path.read_text(encoding="utf-8")
            for path in [*folder.iterdir(), *folder.parent.glob("*.txt")]
        }
        calls.append(SimpleNamespace(arguments=arguments, input=input, files=files, env=env,
                                     folder=folder, options=options))  # fmt: skip
        if isinstance(state.output, Exception):
            raise state.output
        return SimpleNamespace(stdout=state.output, stderr=state.errors, returncode=state.code)

    monkeypatch.setattr(coding_agents.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(coding_agents.subprocess, "run", run)
    return state


def output_of(provider):
    return json.dumps(CLAUDE) if provider == "claude-code" else "\n".join(map(json.dumps, CODEX))


def ask(provider, **options):
    return run_sync(ask_llm("Be brief.\n한국어", "좋았어요", provider, **options))


@pytest.mark.parametrize("provider", ["claude-code", "codex"])
def test_it_asks_in_a_new_session(provider, command, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "kept")
    command.output = output_of(provider)
    assert ask(provider) == "positive 답"
    call = command.calls[0]
    assert call.input == "좋았어요" and call.files == {"prompt.txt": "Be brief.\n한국어"}
    assert any("prompt.txt" in argument for argument in call.arguments)
    assert "Be brief." not in " ".join(call.arguments)
    assert "CLAUDECODE" not in call.env and call.env["CLAUDE_CODE_OAUTH_TOKEN"] == "kept"
    assert not call.folder.exists()


@pytest.mark.parametrize("provider, name", [("claude-code", "CLAUDE.md"), ("codex", "AGENTS.md")])
def test_a_prompt_can_be_the_file_of_the_project(provider, name, command):
    command.output = output_of(provider)
    ask(provider, as_file=True)
    call = command.calls[0]
    assert call.files == {name: "Be brief.\n한국어"}
    assert not any("prompt.txt" in argument for argument in call.arguments)


@pytest.mark.parametrize("provider", ["claude-code", "codex"])
def test_a_model_can_be_chosen(provider, command):
    command.output = output_of(provider)
    ask(f"{provider}:some-model[1m]")
    arguments = command.calls[0].arguments
    assert arguments[arguments.index("--model") + 1] == "some-model[1m]"
    ask(provider)
    assert "--model" not in command.calls[1].arguments
    for bad in ("a&calc", "--help", "a b", '"'):
        with pytest.raises(ValueError, match="not the name of a model"):
            get_provider(f"{provider}:{bad}")


def test_the_default_can_have_a_model(command, monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_PROVIDER", "Claude-Code:Opus")
    provider = get_provider()
    assert (provider.name, provider.model) == ("claude-code", "Opus")


@pytest.mark.parametrize("provider", ["claude-code", "codex"])
def test_it_tells_its_tokens(provider, command):
    command.output = output_of(provider)
    ask(provider)
    total = usage.statistics()["totals"]
    assert (total["input_tokens"], total["output_tokens"]) == (16, 7)


@pytest.mark.parametrize("provider, output, errors, message", [
    ("claude-code", json.dumps({**CLAUDE, "is_error": True, "modelUsage": {},
     "result": "Failed to authenticate. API Error: 401"}), "", "claude auth login"),
    ("claude-code", "", "unknown option --tools", "unknown option"),
    ("claude-code", json.dumps({"subtype": "error_during_execution", "is_error": True}), "",
     "error_during_execution"),
    ("codex", json.dumps({"type": "turn.failed", "error": {"message": "401 Unauthorized"}}), "",
     "codex login"),
    ("codex", "not json", "", "exit code 1"),
])  # fmt: skip
def test_failures_say_what_to_do(provider, output, errors, message, command):
    command.output, command.errors, command.code = output, errors, 1
    with pytest.raises(RuntimeError, match=message):
        ask(provider)


def test_an_answer_that_takes_too_long_is_an_error(command):
    command.output = subprocess.TimeoutExpired("claude", 600)
    with pytest.raises(RuntimeError, match="did not answer"):
        ask("claude-code")


def test_a_missing_command_is_explained(monkeypatch):
    monkeypatch.setattr(coding_agents.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="Codex is not installed"):
        get_provider("codex")
