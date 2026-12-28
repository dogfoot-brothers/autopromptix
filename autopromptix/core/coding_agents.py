"""Claude Code and Codex as LLM providers, through the commands that are installed.

They use the login of the command, so no API key is needed. Each request is a new, short session in
an empty folder, without tools, that is not saved. Only the tasks of agent_tasks.py get tools.
"""

import asyncio
import ctypes
import json
import os
import re
import shutil
import signal
import subprocess
import sys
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

_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
# What a session with tools gets of the environment: no keys but those for the model itself.
_KEPT_VARIABLES = re.compile(
    r"HOME|PATH|USER|LOGNAME|LANG|LC_\w+|SHELL|TERM|TMPDIR|TEMP|TMP|SYSTEMROOT|USERPROFILE|APPDATA"
    r"|LOCALAPPDATA|COMSPEC|PATHEXT|HTTPS?_PROXY|NO_PROXY|NODE_EXTRA_CA_CERTS",
    re.IGNORECASE,
)
# How Claude Code reaches the model. The commands of the agent do not get these.
_ACCESS = (
    r"ANTHROPIC_\w+|CLAUDE_CONFIG_DIR|CLAUDE_CODE_(OAUTH_TOKEN|USE_(?!POWERSHELL)\w+|SKIP_\w+_AUTH"
    r"|CLIENT_(CERT|KEY\w*))|CLAUDE_GATEWAY_KEY_EXCHANGES"
)
# The accounts of a cloud, only for who uses Claude there.
_CLOUDS = {
    r"BEDROCK|MANTLE|ANTHROPIC_AWS": r"AWS_\w+",
    r"VERTEX|ANTHROPIC_GOOGLE_CLOUD": (
        r"GOOGLE_\w+|GCLOUD_PROJECT|CLOUD_ML_REGION|VERTEX_REGION_\w+"
    ),
    r"FOUNDRY": r"AZURE_\w+",
}
# Where other disks are, on WSL also those of Windows.
_DISKS = ("/mnt", "/media", "/Volumes")


def _access() -> dict[str, str]:
    """The variables that Claude Code needs to reach the model."""
    wanted = [_ACCESS]
    for cloud, account in _CLOUDS.items():
        used = (v for k, v in os.environ.items() if re.fullmatch(f"CLAUDE_CODE_USE_({cloud})", k))
        if any(value.lower() not in ("", "0", "false", "no", "off") for value in used):
            wanted.append(account)
    return {k: v for k, v in os.environ.items() if re.fullmatch("|".join(wanted), k)}


def _private_places(access: dict[str, str]) -> list[str]:
    """What the agent must not read: the home folder, other disks, and files with a login."""
    named = [value for value in access.values() if os.path.isabs(value) and os.path.exists(value)]
    disks = [disk for disk in _DISKS if os.path.isdir(disk)]
    return ["~/", *disks, *sorted({place for n in named for place in (n, os.path.realpath(n))})]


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

    def work(
        self, request: str, folder: Path, variables: dict[str, str]
    ) -> tuple[list[str], str]:
        """Do a job in ``folder`` with real tools. Returns the commands that ran and the answer.

        Files can be changed only in the folder. Commands run in the sandbox of Claude Code, which
        must be available. They reach no network and cannot read the home folder, other disks or
        the login. Raises RuntimeError if the session did not end by itself.
        """
        environment = {k: v for k, v in os.environ.items() if _KEPT_VARIABLES.fullmatch(k)}
        access = _access()
        environment.update(access, **variables, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        settings = {
            "sandbox": {
                "enabled": True,
                "failIfUnavailable": True,
                "autoAllowBashIfSandboxed": True,
                "allowUnsandboxedCommands": False,
                "network": {"allowedDomains": [], "strictAllowlist": True},
                "filesystem": {
                    "denyRead": _private_places(access), "allowRead": [str(folder.parent)],
                },
                "credentials": {
                    "envVars": [
                        {"name": name, "mode": "deny"} for name in sorted({*_KEYS, *access})
                    ],
                },
            },
            # Every command, since the sandbox holds them all. A question that nobody answers
            # would stop the work.
            "permissions": {"allow": ["Bash"]},
            # The agent could write hooks into the project, and those run outside the sandbox.
            "disableAllHooks": True,
            "autoMemoryEnabled": False,
        }
        arguments = [
            self._program, "-p", "--output-format", "stream-json", "--verbose",
            "--tools", "Bash,Read,Edit,Write,Glob,Grep", "--permission-mode", "acceptEdits",
            "--setting-sources", "project", "--settings", json.dumps(settings),
            "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
            *(["--model", self.model] if self.model else []),
        ]  # fmt: skip
        output, errors, code = _run_to_end(arguments, request, folder, environment, self.label)
        commands, denied, last = {}, set(), None
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "assistant":
                for block in event["message"].get("content") or []:
                    if block.get("type") == "tool_use" and block.get("name") == "Bash":
                        commands[block["id"]] = str(block["input"].get("command", ""))
            elif event.get("type") == "result":
                last = line
                denied = {entry.get("tool_use_id") for entry in event.get("permission_denials", [])}
            elif event.get("subtype") == "init" and event.get("permissionMode") != "acceptEdits":
                # Then it may change nothing, and that would look like bad instructions.
                raise RuntimeError(
                    f"{self.label} does not let the agent edit files here: its permission mode is "
                    f"{event.get('permissionMode')}"
                )
        answer = self._answer(last or "", code, errors or output)
        return [text for key, text in commands.items() if key not in denied], answer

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


def _end_all_in(folder: Path):
    """End the programs that the agent started there and left running."""
    if Path("/proc/self/cwd").exists():
        found = []
        for entry in Path("/proc").glob("[0-9]*/cwd"):
            try:
                if Path(os.readlink(entry)).is_relative_to(folder):
                    found.append(entry.parent.name)
            except OSError:  # It has ended, or belongs to somebody else.
                continue
    elif shutil.which("lsof"):
        arguments = ["lsof", "-a", "-d", "cwd", "-t", "+D", str(folder)]
        found = subprocess.run(arguments, capture_output=True, text=True).stdout.split()
    else:
        found = []
    for number in {*map(int, found), *_sandboxed_for(folder)} - {os.getpid()}:
        try:
            os.kill(number, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def _sandboxed_for(folder: Path) -> list[int]:
    """The programs of macOS whose sandbox lets them write in the folder, but not beside it.

    That holds for what the agent started, also if it went to another folder or left its process
    group. On Linux the sandbox ends with everything in it.
    """
    check = getattr(ctypes.CDLL(None), "sandbox_check", None) if sys.platform == "darwin" else None
    if check is None:
        return []
    check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]  # And more, as in printf().
    by_path = 1 | 0x40000000  # The second part: do not log it.

    def may_write(number: int, path: Path) -> bool:
        name = ctypes.c_char_p(os.fsencode(path))
        return check(number, b"file-write-data", by_path, name) == 0

    listed = subprocess.run(["ps", "-Ao", "pid="], capture_output=True, text=True).stdout.split()
    return [
        number for number in map(int, listed)
        if check(number, None, 0) == 1 and may_write(number, folder)
        and not may_write(number, folder.parent)
    ]  # fmt: skip


def _run_to_end(
    arguments: list[str], text: str, folder: Path, environment: dict[str, str], label: str
) -> tuple[str, str, int]:
    """Run a program, and afterwards end everything that it started and left running."""
    process = subprocess.Popen(
        arguments,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        cwd=folder,
        env=environment,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        output, errors = process.communicate(text, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{label} did not finish within {TIMEOUT_SECONDS} seconds") from None
    finally:
        process.kill()
        process.wait()
        _end_all_in(folder)
    return output, errors, process.returncode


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
