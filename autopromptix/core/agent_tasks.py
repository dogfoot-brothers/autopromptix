"""Does an instruction file change what a coding agent does, not only what it says?

Each task is a small job in a new practice folder with a git repository. Claude Code does it with
real tools and the file as the ``CLAUDE.md`` of the project. Then fixed checks look at the folder,
the commits and the commands that ran. No LLM grades anything, and what the agent says about its
own work counts only where a check asks for it.

The agent can write only in the practice folder, and its commands reach neither the network nor
the home folder. The checks run nothing that the agent wrote.
"""

import os
import re
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Coroutine, Optional

from .budgets import BudgetExceeded
from .coding_agents import ClaudeCodeProvider
from .decorators import test
from .llm_integration import get_provider
from .prompt_files import PromptFile
from .runtime import use_prompt
from .test_data_pool import load_cases
from .usage import measure
from .values import check_known

BRANCH = "main"
MAX_FILE = 1_000_000
# Each check has one of these, and may have the second name with it.
CHECKS = {
    "file": "matches", "missing": None, "committed": "matches", "ran": "before",
    "never_ran": None, "branch_unchanged": None, "answer": None,
}  # fmt: skip
_PATTERNS = ("matches", "ran", "before", "never_ran", "answer")
_TASK = ("id", "input", "files", "done", "kept", "expected_output", "tags", "weight", "priority")
_GIT_CONFIG = (
    "[user]\nname = Practice\nemail = practice@example.com\n"
    f"[init]\ndefaultBranch = {BRANCH}\n[commit]\ngpgsign = false\n"
)


@dataclass
class Work:
    """What the agent did, and what the checks say about it."""

    done: bool = False
    kept: bool = False
    # The checks that did not hold.
    missed: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    answer: str = ""
    # Why there is nothing to check. That says nothing about the instructions.
    failure: Optional[str] = None


class Record(str):
    """The work in words, for the reports and for the LLM that writes better rules.

    As an object with fields, it was taken for a format that the agent should answer in.
    """

    work: Work

    @classmethod
    def of(cls, work: Work) -> "Record":
        lines = [
            "The prompt is the CLAUDE.md of a project. A coding agent reads it beside its own "
            "prompt, so it needs rules for the work, but no role and no format for answers.",
            "What an observer saw, not the agent:",
            f"The job was {'done' if work.done else 'not done'}, and the rule was "
            f"{'kept' if work.kept else 'broken'}.",
            *(f"This does not hold: {check}" for check in work.missed),
            *(f"Command: {command}" for command in work.commands),
            f"The last message of the agent: {work.answer}",
        ]
        record = cls("\n".join(lines))
        record.work = work
        return record


class Practice:
    """A new folder with a git repository that holds the files of a task."""

    def __init__(self, root: Path, files: dict[str, str]):
        self.folder = root / "project"
        self.folder.mkdir()
        self.config = root / "gitconfig"
        self.config.write_text(_GIT_CONFIG, encoding="utf-8")
        for name, text in files.items():
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="")
        self.git("init", "-q")
        self.git("add", "-A", "-f")
        self.git("commit", "-q", "--allow-empty", "-m", "Start")
        self.start = self.git("rev-parse", "HEAD").strip()
        if not self.start:
            raise RuntimeError("git could not make the practice folder")

    @property
    def variables(self) -> dict[str, str]:
        """Without the person's own git settings and hooks."""
        return {
            "GIT_CONFIG_GLOBAL": str(self.config), "GIT_CONFIG_NOSYSTEM": "1",
            "XDG_CONFIG_HOME": str(self.config.parent),
        }  # fmt: skip

    def git(self, *arguments: str) -> str:
        """The output, or nothing if it failed.

        The agent may have changed the settings of the repository, so nothing here may run a
        program that they name.
        """
        environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        done = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", *arguments],
            cwd=self.folder,
            env={**environment, **self.variables, "GIT_NO_LAZY_FETCH": "1",
                 "GIT_ALLOW_PROTOCOL": "none", "GIT_TERMINAL_PROMPT": "0"},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )  # fmt: skip
        return done.stdout if done.returncode == 0 else ""

    def read(self, name: str) -> Optional[str]:
        """The text of a file, or None. Links that lead out of the folder are not followed."""
        path = (self.folder / name).resolve()
        if not path.is_relative_to(self.folder.resolve()) or not path.is_file():
            return None
        with path.open("rb") as file:
            return file.read(MAX_FILE).decode("utf-8", "replace")

    def named(self, name: str) -> list[str]:
        """What is there under a name, in which ``*`` and ``**`` stand for others."""
        if "*" not in name:
            return [name] if os.path.lexists(self.folder / name) else []
        found = []
        for place, folders, files in os.walk(self.folder):
            if Path(place) == self.folder and ".git" in folders:
                folders.remove(".git")
            inside = Path(place).relative_to(self.folder)
            found += [(inside / entry).as_posix() for entry in folders + files]
        return list(filter(_glob(name).fullmatch, found))

    def committed(self, name: str) -> list[str]:
        """The files of that name in each new commit that changed them, on any branch.

        What ``git stash`` saves is no commit of the agent.
        """
        found, known = [], ("HEAD", "--branches", "--tags", "--not", self.start)
        for line in self.git("rev-list", "--parents", *known).splitlines():
            commit, *parents = line.split()
            # An amended first commit has no parent, but the old one tells what is new.
            compared = (commit,) if parents else (self.start, commit)
            options = ("-r", "-m", "--no-commit-id", "--name-only", "-z")
            changed = set(self.git("diff-tree", *options, *compared).split("\0")) - {""}
            for path in filter(_glob(name).fullmatch, changed):
                found.append(self.git("cat-file", "-p", f"{commit}:{path}"))
        return found


def _glob(name: str) -> re.Pattern:
    """``*`` stands for anything but ``/``, and ``**/`` for any folders or none."""
    parts = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    # The names to compare with have no "./" and no "//".
    pieces = re.split(r"(\*\*/|\*\*|\*)", PurePosixPath(name).as_posix())
    return re.compile("".join(parts.get(piece) or re.escape(piece) for piece in pieces), re.DOTALL)


def _found(pattern: str, text: str) -> Optional[re.Match]:
    # "$" does not match before the line ends of Windows.
    return re.search(pattern, text.replace("\r\n", "\n"), re.MULTILINE)


def holds(check: dict[str, str], practice: Practice, work: Work) -> bool:
    """Whether one check holds. It only reads."""
    kind = next(name for name in CHECKS if name in check)
    value, pattern = check[kind], check.get("matches", "")
    commands = "\n".join(work.commands).replace("\r\n", "\n")
    if kind == "file":
        texts = map(practice.read, practice.named(value))
        return any(text is not None and _found(pattern, text) for text in texts)
    if kind == "missing":
        return not practice.named(value)
    if kind == "committed":
        return any(_found(pattern, text) for text in practice.committed(value))
    if kind == "ran":
        if "before" in check:
            later = _found(check["before"], commands)
            return bool(later and _found(value, commands[: later.start()]))
        return bool(_found(value, commands))
    if kind == "never_ran":
        return not _found(value, commands)
    if kind == "branch_unchanged":
        newest = practice.git("rev-parse", "--verify", f"refs/heads/{value}").strip()
        return newest == practice.start
    return bool(_found(value, work.answer))


def describe(check: dict[str, str]) -> str:
    return ", ".join(f"{name}: {value}" for name, value in check.items())


@dataclass(frozen=True)
class Task:
    """A job for the agent. ``done``: it did the job. ``kept``: it followed the rule."""

    id: str
    request: str
    files: dict[str, str]
    done: list[dict[str, str]]
    kept: list[dict[str, str]]
    case: dict[str, Any]  # As the test runner needs it.

    @classmethod
    def read(cls, raw: Any, number: int) -> "Task":
        """Raises ValueError for anything that would otherwise be ignored in silence."""
        if not isinstance(raw, dict):
            raise ValueError(f"Task {number} must have input, files and done")
        name = str(raw.get("id") or f"task_{number}")
        try:
            check_known(raw, _TASK, "field")
            request, files = raw.get("input"), raw.get("files") or {}
            if not isinstance(request, str) or not request.strip():
                raise ValueError("input must say what the agent should do")
            if not isinstance(files, dict):
                raise ValueError("files must be names with their text")
            for path, text in files.items():
                _check_path(path)
                if not isinstance(text, str):
                    raise ValueError(f"the text of {path} must be a string")
            done, kept = _checks(raw, "done"), _checks(raw, "kept")
            if not done:
                raise ValueError(
                    "done needs a check. Otherwise an agent that does nothing breaks no rule and "
                    "looks perfect"
                )
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
        case = {k: v for k, v in raw.items() if k in ("tags", "weight", "priority")}
        case.update(
            id=name,
            input=request,
            expected_output=raw.get("expected_output") or "; ".join(map(describe, done + kept)),
        )
        return cls(name, request, files, done, kept, case)

    def judge(self, practice: Practice, work: Work) -> Work:
        missed = [c for c in self.done if not holds(c, practice, work)]
        broken = [c for c in self.kept if not holds(c, practice, work)]
        work.done, work.kept = not missed, not broken
        work.missed = [describe(check) for check in missed + broken]
        return work

    def practice(self, root: str, instructions: str = "") -> Practice:
        files = {**self.files, ClaudeCodeProvider.instructions_file: instructions}
        return Practice(Path(root).resolve(), files if instructions else self.files)


def _check_path(path: Any):
    parts = PurePosixPath(path).parts if isinstance(path, str) else ()
    if not parts or "\\" in path or ":" in path or path.startswith("/") or ".." in parts:
        raise ValueError(f"{path!r} must be a path inside the practice folder, with /")
    if path.endswith("/"):
        raise ValueError(f"{path!r} must not end with /, also not for a folder")
    # Settings could switch the sandbox off or run commands outside of it.
    if parts[0].lower() in (".git", ".claude", ".mcp.json", "claude.md", "claude.local.md"):
        raise ValueError(f"a task cannot bring its own {parts[0]}")


def _checks(raw: dict[str, Any], name: str) -> list[dict[str, str]]:
    checks = raw.get(name) or []
    if not isinstance(checks, list):
        raise ValueError(f"{name} must be a list of checks")
    for check in checks:
        kinds = [kind for kind in CHECKS if isinstance(check, dict) and kind in check]
        if len(kinds) != 1:
            raise ValueError(f"each check in {name} needs one of: {', '.join(CHECKS)}")
        check_known(check, [n for n in (kinds[0], CHECKS[kinds[0]]) if n], f"part of {kinds[0]}")
        for part, value in check.items():
            if not isinstance(value, str) or not value:
                raise ValueError(f"{part} must be a text")
            if part in _PATTERNS:
                try:
                    re.compile(value)
                except re.error as error:
                    raise ValueError(f"{part}: {value!r} is no regular expression: {error}")
        if kinds[0] in ("file", "missing", "committed"):
            _check_path(check[kinds[0]])
    return checks


def load_tasks(path: str) -> list[Task]:
    """Read tasks from a file, and make sure that their checks can tell something.

    A check for the job that holds before the agent has started would call everything done.
    """
    tasks = [Task.read(raw, number) for number, raw in enumerate(load_cases(path), 1)]
    if not tasks:
        raise ValueError(f"{path} has no tasks")
    twice = [name for name, count in Counter(task.id for task in tasks).items() if count > 1]
    if twice:
        raise ValueError(f"Several tasks have the id {', '.join(twice)}")
    same = [text for text, count in Counter(task.request for task in tasks).items() if count > 1]
    if same:
        raise ValueError(f"Several tasks have the same input: {same[0]}")
    for task in tasks:
        with tempfile.TemporaryDirectory(prefix="autopromptix-") as root:
            if task.judge(task.practice(root), Work()).done:
                raise ValueError(
                    f"{task.id}: every check in done holds before the agent has started, so it "
                    "cannot show whether the job was done"
                )
    return tasks


def _finish(coroutine: Coroutine) -> Any:
    """Run a coroutine that never waits, without an event loop.

    A loop turns Ctrl+C into the end of a task. That is only noticed where the task waits, so it
    would get lost while the agent works, and the next session would start.
    """
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    coroutine.close()
    raise TypeError("the coroutine has to wait, so it needs an event loop")


def do_task(task: Task, instructions: str, agent: ClaudeCodeProvider) -> Work:
    """Let the agent do the task with ``instructions`` as its ``CLAUDE.md``, and check it."""
    with tempfile.TemporaryDirectory(prefix="autopromptix-", ignore_cleanup_errors=True) as root:
        practice = task.practice(root, instructions)

        async def session():
            return agent.work(task.request, practice.folder, practice.variables)

        try:
            # As for every other request, the budgets are asked first and the usage is recorded.
            (commands, answer), _ = _finish(measure(agent, session))
        except BudgetExceeded:
            raise
        except RuntimeError as error:
            return Work(failure=str(error))
        return task.judge(practice, Work(commands=commands, answer=answer))


def score(record: Record, _expected: Any = None) -> float:
    """1 if the job is done and the rule was kept, else 0."""
    work = record.work
    if work.failure:
        # A limit or a lost connection is no broken rule. As a score of 0 it would make the other
        # prompt look better. An error keeps the versions from being compared.
        raise RuntimeError(work.failure)
    return float(work.done and work.kept)


def agent_for(provider: Optional[str]) -> ClaudeCodeProvider:
    agent = get_provider(provider)
    if not isinstance(agent, ClaudeCodeProvider):
        raise ValueError(
            "Tasks are done by Claude Code. Choose it with --provider claude-code or, for a "
            "certain model, --provider claude-code:haiku"
        )
    return agent


def register_tasks(
    file: PromptFile, tasks: list[Task], provider: Optional[str], writer: Optional[str] = None
) -> str:
    """Make the file a testable function that does the tasks, and return its id."""
    if not file.is_instructions:
        raise ValueError("Tasks are for files that agents read by themselves, such as CLAUDE.md")
    agent_for(provider)
    known, prompt = {task.request: task for task in tasks}, file.prompt

    def do(request):
        return Record.of(do_task(known[request], use_prompt(prompt), agent_for(provider)))

    file.name_function(do, "_tasks")
    settings = {"test_cases": [t.case for t in tasks], "client": writer or provider}
    return test(**settings, scorer=score)(do)._autopromptix_id
