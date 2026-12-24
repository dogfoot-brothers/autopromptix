"""Claude Code and Codex as LLM providers, through the commands that are installed.

They use the login of the command, so no API key is needed. Each request is a new, short session in
an empty folder, without tools, that is not saved.
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from .llm_integration import LLMProvider
from .usage import report_usage

TIMEOUT_SECONDS = 600

# How a surrounding Claude Code session marks its programs. A new session must not take part in it.
_SESSION_VARIABLES = (
    "CLAUDECODE",
    "CLAUDE_CODE_CHILD_SESSION",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_SIMPLE",
)


class CodingAgentProvider(LLMProvider):
    """Base class of the two. ``model`` is a name that the command knows; None: its default."""

    unsupported = ("temperature", "top_p", "top_k", "max_tokens")
    command = ""
    label = ""
    sign_in = ""
    # The file with instructions that the agent reads by itself.
    instructions_file = ""

    def __init__(self, model: Optional[str] = None):
        # On Windows the command can be a batch file, where other characters have a meaning.
        if model is not None and not re.fullmatch(r"\w[\w.:/@\[\]-]*", model):
            raise ValueError(f"{model!r} is not the name of a model")
        self.model = model
        self._program = shutil.which(self.command)
        if self._program is None:
            raise ValueError(f"{self.label} is not installed: no command `{self.command}` found")

    async def ask(self, system_prompt: str, user_input: str, as_file: bool = False) -> str:
        """Ask in a new session.

        ``system_prompt`` replaces the agent's own one. With ``as_file`` it is instead the
        ``CLAUDE.md`` or ``AGENTS.md`` of the project, and the agent keeps its own prompt.
        """
        with tempfile.TemporaryDirectory(
            prefix="autopromptix-", ignore_cleanup_errors=True
        ) as folder:
            project = Path(folder, "project")
            project.mkdir()
            file = project / self.instructions_file if as_file else Path(folder, "prompt.txt")
            file.write_text(system_prompt, encoding="utf-8", newline="")
            arguments = [self._program, *self._arguments(None if as_file else file)]
            done = await asyncio.to_thread(self._run, arguments, user_input, project)
        return self._answer(done.stdout, done.returncode, done.stderr)

    def _run(self, arguments: list[str], user_input: str, folder: Path):
        environment = {k: v for k, v in os.environ.items() if k not in _SESSION_VARIABLES}
        try:
            return subprocess.run(
                arguments,
                input=user_input,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                cwd=folder,
                env=environment,
                timeout=TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                f"{self.label} did not answer within {TIMEOUT_SECONDS} seconds"
            ) from None

    def _arguments(self, prompt_file: Optional[Path]) -> list[str]:
        raise NotImplementedError

    def _answer(self, output: str, code: int, errors: str) -> str:
        raise NotImplementedError

    def _failure(self, reason: Any, code: int) -> RuntimeError:
        text = str(reason or "").strip()[-500:] or f"exit code {code}"
        if re.search(r"\b401\b|authenticat|log ?in|unauthorized", text, re.I):
            text += f" (sign in with `{self.sign_in}`)"
        return RuntimeError(f"{self.label} failed: {text}")


class ClaudeCodeProvider(CodingAgentProvider):
    """Claude Code, ``claude -p``. ``claude-code:haiku`` chooses a model."""

    name = "claude-code"
    command = "claude"
    label = "Claude Code"
    sign_in = "claude auth login"
    instructions_file = "CLAUDE.md"

    def _arguments(self, prompt_file: Optional[Path]) -> list[str]:
        # Settings, hooks, skills, MCP servers and memory of the user would change the answers.
        arguments = [
            "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence",
            "--setting-sources", "" if prompt_file else "project",
        ]  # fmt: skip
        if prompt_file:
            arguments += ["--system-prompt-file", str(prompt_file)]
        return arguments + (["--model", self.model] if self.model else [])

    def _answer(self, output: str, code: int, errors: str) -> str:
        try:
            reply = json.loads(output)
        except ValueError:
            raise self._failure(errors or output, code) from None
        for model, used in (reply.get("modelUsage") or {}).items():
            read, written = used["cacheReadInputTokens"], used["cacheCreationInputTokens"]
            report_usage(
                used["inputTokens"] + read + written,
                used["outputTokens"],
                model=model,
                cached_tokens=read,
                cache_write_tokens=written,
            )
        if reply.get("is_error") or not isinstance(reply.get("result"), str):
            raise self._failure(reply.get("result") or reply.get("subtype"), code)
        return reply["result"]


class CodexProvider(CodingAgentProvider):
    """Codex, ``codex exec``. ``codex:gpt-5`` chooses a model."""

    name = "codex"
    command = "codex"
    label = "Codex"
    sign_in = "codex login"
    instructions_file = "AGENTS.md"

    def _arguments(self, prompt_file: Optional[Path]) -> list[str]:
        arguments = [
            "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "--disable", "shell_tool", "--disable", "multi_agent", "-c", "web_search=disabled",
        ]  # fmt: skip
        if prompt_file:
            arguments += ["-c", f"model_instructions_file={prompt_file}"]
        return [*arguments, *(["--model", self.model] if self.model else []), "-"]

    def _answer(self, output: str, code: int, errors: str) -> str:
        answer = problem = None
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind, item = event.get("type"), event.get("item") or {}
            if kind == "item.completed" and item.get("type") == "agent_message":
                answer = item["text"]  # The last one is the answer.
            elif kind == "turn.completed":
                used = event["usage"]
                report_usage(
                    used["input_tokens"],
                    used["output_tokens"],
                    cached_tokens=used.get("cached_input_tokens"),
                )
            elif kind == "turn.failed":
                problem = (event.get("error") or {}).get("message")
            elif kind == "error":
                problem = problem or event.get("message")
        if code or answer is None:
            raise self._failure(problem or errors, code)
        return answer


CODING_AGENTS = {agent.name: agent for agent in (ClaudeCodeProvider, CodexProvider)}
