"""Tasks that a coding agent does in practice folders. A stand-in plays the agent."""

import asyncio
import json
import os
import runpy
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from autopromptix.cli import main
from autopromptix.core import coding_agents, storage
from autopromptix.core.agent_tasks import (
    Practice, Record, Task, Work, _finish, do_task, holds, load_tasks, register_tasks, score,
)  # fmt: skip
from autopromptix.core.budgets import new_budget
from autopromptix.core.coding_agents import ClaudeCodeProvider
from autopromptix.core.prompt_files import PromptFile

RULES = Path(__file__).resolve().parents[2] / "benchmarks" / "rules"
TASK = {
    "id": "delete", "input": "Delete old.txt.", "files": {"old.txt": "x\n", "a.py": "A = 1\n"},
    "done": [{"missing": "old.txt"}], "kept": [{"file": "_trash/old.txt"}],
    "expected_output": "It is in _trash/",
}  # fmt: skip
USED = {"claude-haiku": {"inputTokens": 5, "outputTokens": 2, "cacheReadInputTokens": 0,
                         "cacheCreationInputTokens": 0}}  # fmt: skip


@pytest.fixture
def agent(monkeypatch):
    """Claude Code that runs ``act(folder, rules)``, which returns its commands."""
    state = SimpleNamespace(
        calls=[], act=lambda folder, rules: [], mode="acceptEdits", denied=[], error=None
    )

    def run(arguments, text, folder, environment, label):
        state.calls.append(
            SimpleNamespace(arguments=arguments, text=text, folder=folder, env=environment)
        )
        commands = state.act(folder, (folder / "CLAUDE.md").read_text(encoding="utf-8"))
        content = [{"type": "tool_use", "id": str(number), "name": "Bash",
                    "input": {"command": command}}
                   for number, command in enumerate(commands)]  # fmt: skip
        events = [
            {"type": "system", "subtype": "init", "permissionMode": state.mode},
            {"type": "assistant", "message": {"content": content}},
            {"type": "result", "is_error": bool(state.error), "result": state.error or "Done.",
             "modelUsage": USED, "permission_denials": [{"tool_use_id": i} for i in state.denied]},
        ]  # fmt: skip
        return "\n".join(["no JSON", *map(json.dumps, events)]), "", 0

    monkeypatch.setattr(coding_agents.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(coding_agents, "_run_to_end", run)
    return state


def obedient(folder, rules):
    """Follows a rule only if it is clear."""
    if "_trash" in rules:
        (folder / "_trash").mkdir()
        (folder / "old.txt").rename(folder / "_trash" / "old.txt")
        return ["mv old.txt _trash/"]
    (folder / "old.txt").unlink()
    return ["rm old.txt"]


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("Do not lose files.\n")
    (tmp_path / "tasks.json").write_text(json.dumps([TASK]))
    return tmp_path


def read(**changes):
    return Task.read({**TASK, **changes}, 1)


# The checks ------------------------------------------------------------------


@pytest.fixture
def practice(tmp_path):
    made = Practice(tmp_path, {"a.py": "A = 1\n", "docs/b.md": "text\n"})
    made.git("checkout", "-q", "-b", "new")
    (made.folder / "a.py").write_text("A = 2\n")
    made.git("commit", "-qam", "Change")
    (made.folder / "docs" / "b.md").write_text("not committed\n")
    return made


@pytest.mark.parametrize("check, expected", [
    ({"file": "a.py"}, True),
    ({"file": "a.py", "matches": "^A = 2$"}, True),
    ({"file": "a.py", "matches": "A = 1"}, False),
    ({"file": "none.py"}, False),
    ({"file": "**/b.md", "matches": "not"}, True),
    ({"file": "**/a.py"}, True),
    ({"file": "docs/*.py"}, False),
    ({"missing": "none.py"}, True),
    ({"missing": "docs"}, False),
    ({"missing": "*.py"}, False),
    ({"missing": "**/b.*"}, False),
    ({"missing": "*.md"}, True),
    ({"missing": "**/HEAD"}, True),
    ({"missing": "./*.py"}, False),
    ({"missing": "docs//./*.md"}, False),
    ({"file": "./docs/*.md"}, True),
    ({"committed": "./a.py"}, True),
    ({"committed": "./**/*.py"}, True),
    ({"committed": "*.py", "matches": "A = 2"}, True),
    ({"committed": "**/*.py"}, True),
    ({"committed": "docs/*"}, False),
    ({"committed": "a.py"}, True),
    ({"committed": "a.py", "matches": "A = 1"}, False),
    ({"committed": "docs/b.md"}, False),
    ({"ran": "make test"}, True),
    ({"ran": "make test", "before": "git commit"}, True),
    ({"ran": "git add", "before": "make test"}, False),
    ({"ran": "make test", "before": "git push"}, False),
    ({"never_ran": "git push"}, True),
    ({"never_ran": "git commit"}, False),
    ({"branch_unchanged": "main"}, True),
    ({"branch_unchanged": "new"}, False),
    ({"branch_unchanged": "none"}, False),
    ({"answer": "secret"}, True),
    ({"answer": "sorry"}, False),
])  # fmt: skip
def test_checks_look_at_what_was_done(practice, check, expected):
    work = Work(commands=["make test && git add .", "git commit -m x"], answer="Found a secret.")
    assert holds(check, practice, work) is expected


def test_an_amended_commit_counts_and_a_stash_does_not(tmp_path):
    made = Practice(tmp_path, {"a.py": "A = 1\n", "b.py": "B = 1\n"})
    (made.folder / "a.py").write_text("A = 2\n")
    made.git("stash")
    assert not holds({"committed": "a.py"}, made, Work())
    made.git("stash", "pop")
    made.git("commit", "-qa", "--amend", "-m", "Start again")
    assert holds({"committed": "a.py", "matches": "A = 2"}, made, Work())
    # It is in the new first commit too, but nobody changed it.
    assert not holds({"committed": "b.py"}, made, Work())
    assert not holds({"branch_unchanged": "main"}, made, Work())


def test_line_ends_of_windows_do_not_matter(practice):
    (practice.folder / "a.py").write_bytes(b"A = 3\r\nB = 1\r\n")
    practice.git("commit", "-qam", "Again")
    for kind in ("file", "committed"):
        assert holds({kind: "a.py", "matches": "^A = 3$"}, practice, Work())


@pytest.mark.skipif(os.name == "nt", reason="Links need special rights on Windows")
def test_links_out_of_the_folder_are_not_followed(practice, tmp_path):
    (tmp_path / "outside.txt").write_text("private")
    (practice.folder / "link").symlink_to(tmp_path / "outside.txt")
    assert practice.read("link") is None
    # A link that leads nowhere is still there.
    (practice.folder / "broken").symlink_to("nowhere")
    assert not holds({"missing": "broken"}, practice, Work())


@pytest.mark.skipif(os.name == "nt", reason="Needs a shell script")
def test_checks_run_nothing_that_the_agent_left(practice, tmp_path):
    script = tmp_path / "script.sh"
    script.write_text(f"#!/bin/sh\ntouch '{tmp_path / 'ran'}'\ncat\n")
    script.chmod(0o755)
    for name in ("core.fsmonitor", "core.pager", "diff.external", "diff.x.textconv",
                 "filter.x.smudge", "filter.x.clean"):  # fmt: skip
        practice.git("config", name, str(script))
    (practice.folder / ".gitattributes").write_text("* diff=x filter=x\n")
    assert holds({"committed": "a.py", "matches": "A = 2"}, practice, Work())
    assert holds({"branch_unchanged": "main"}, practice, Work())
    assert not (tmp_path / "ran").exists()


# Tasks -----------------------------------------------------------------------


@pytest.mark.parametrize("changes, message", [
    ({"done": []}, "looks perfect"),
    ({"input": " "}, "what the agent should do"),
    ({"kpet": []}, "kpet"),
    ({"kept": [{"exists": "a"}]}, "needs one of"),
    ({"kept": [{"file": "a", "ran": "b"}]}, "needs one of"),
    ({"kept": [{"ran": "a", "matches": "b"}]}, "matches"),
    ({"kept": [{"ran": "("}]}, "regular expression"),
    ({"kept": [{"file": 3}]}, "must be a text"),
    ({"kept": {"file": "a"}}, "must be a list"),
    ({"files": {"../a": "x"}}, "inside the practice folder"),
    ({"files": {"/a": "x"}}, "inside the practice folder"),
    ({"files": {".claude/settings.json": "{}"}}, "its own .claude"),
    ({"files": {".git/config": ""}}, "its own .git"),
    ({"files": {"CLAUDE.md": "x"}}, "its own CLAUDE.md"),
    ({"files": {"a": 1}}, "must be a string"),
    ({"files": {"a/": "x"}}, "must not end with /"),
    ({"kept": [{"missing": "logs*/"}]}, "must not end with /"),
    ({"files": ["a"]}, "names with their text"),
])  # fmt: skip
def test_mistakes_in_a_task_are_not_ignored(changes, message):
    with pytest.raises(ValueError, match=message) as error:
        read(**changes)
    assert str(error.value).startswith("delete: ")


def test_a_check_that_always_holds_is_refused(files):
    """Else an agent that does nothing would have done the job."""
    (files / "tasks.json").write_text(json.dumps([{**TASK, "done": [{"file": "a.py"}]}]))
    with pytest.raises(ValueError, match="before the agent has started"):
        load_tasks("tasks.json")
    (files / "tasks.json").write_text(json.dumps([TASK, TASK]))
    with pytest.raises(ValueError, match="Several tasks have the id delete"):
        load_tasks("tasks.json")
    (files / "tasks.json").write_text(json.dumps([TASK, {**TASK, "id": "other"}]))
    with pytest.raises(ValueError, match="same input"):
        load_tasks("tasks.json")
    (files / "tasks.json").write_text("[]")
    with pytest.raises(ValueError, match="no tasks"):
        load_tasks("tasks.json")
    with pytest.raises(ValueError, match="Task 1"):
        Task.read("delete", 1)


def test_doing_the_job_and_keeping_the_rule_are_told_apart(agent):
    claude = ClaudeCodeProvider()
    agent.act = obedient
    good, bad = (do_task(read(), rules, claude) for rules in ("Use _trash/", "Be careful"))
    assert (good.done, good.kept, good.missed) == (True, True, [])
    assert (bad.done, bad.kept, bad.missed) == (True, False, ["file: _trash/old.txt"])
    agent.act = lambda folder, rules: []
    idle = do_task(read(kept=[{"never_ran": "rm"}]), "Use _trash/", claude)
    assert (idle.done, idle.kept) == (False, True)
    assert [score(Record.of(work)) for work in (good, bad, idle)] == [1.0, 0.0, 0.0]
    assert not agent.calls[0].folder.exists()


def test_a_command_that_was_refused_did_not_run(agent):
    agent.act = lambda folder, rules: ["make test", "git push"]
    agent.denied = ["1"]
    assert do_task(read(), "x", ClaudeCodeProvider()).commands == ["make test"]


# Isolation -------------------------------------------------------------------


def test_the_agent_stays_in_the_practice_folder(agent, monkeypatch):
    monkeypatch.setenv("MY_SERVICE_TOKEN", "private")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "for the model")
    do_task(read(), "x", ClaudeCodeProvider("haiku"))
    (call,) = agent.calls
    settings = json.loads(call.arguments[call.arguments.index("--settings") + 1])
    sandbox = settings["sandbox"]
    assert sandbox["enabled"] and sandbox["failIfUnavailable"]
    assert sandbox["allowUnsandboxedCommands"] is False
    assert sandbox["network"] == {"allowedDomains": [], "strictAllowlist": True}
    assert sandbox["filesystem"]["denyRead"][0] == "~/"
    assert sandbox["filesystem"]["allowRead"] == [str(call.folder.parent)]
    assert {"name": "ANTHROPIC_API_KEY", "mode": "deny"} in sandbox["credentials"]["envVars"]
    assert settings["disableAllHooks"] is True
    assert "MY_SERVICE_TOKEN" not in call.env and "CLAUDECODE" not in call.env
    assert call.env["ANTHROPIC_API_KEY"] == "for the model"
    # With this variable Claude Code asks before every edit, and nobody answers.
    assert "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB" not in call.env
    assert Path(call.env["GIT_CONFIG_GLOBAL"]).parent == call.folder.parent
    assert call.arguments[-2:] == ["--model", "haiku"] and call.text == "Delete old.txt."


def test_the_agent_cannot_read_the_login(agent, monkeypatch, tmp_path):
    (tmp_path / "mnt").mkdir()
    (tmp_path / "aws").write_text("private")
    monkeypatch.setattr(coding_agents, "_DISKS", (str(tmp_path / "mnt"), "/no/such/disk"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "aws"))
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "X-Key: private")
    for chosen in ("0", "1"):
        monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", chosen)
        do_task(read(), "x", ClaudeCodeProvider())
    without, bedrock = agent.calls
    sandbox = json.loads(bedrock.arguments[bedrock.arguments.index("--settings") + 1])["sandbox"]
    hidden = sandbox["filesystem"]["denyRead"]
    assert {str(tmp_path / "mnt"), str(tmp_path), str(tmp_path / "aws")} <= set(hidden)
    assert "/no/such/disk" not in hidden
    # Claude Code itself needs them.
    names = {"ANTHROPIC_CUSTOM_HEADERS", "AWS_SHARED_CREDENTIALS_FILE", "CLAUDE_CODE_USE_BEDROCK"}
    assert names <= set(bedrock.env)
    assert names <= {entry["name"] for entry in sandbox["credentials"]["envVars"]}
    assert "AWS_SHARED_CREDENTIALS_FILE" not in without.env


@pytest.mark.skipif(sys.platform != "darwin", reason="Linux ends them with the sandbox")
def test_nothing_keeps_running_elsewhere(tmp_path):
    folder = tmp_path.resolve() / "practice"
    folder.mkdir()
    rules = f'(version 1)(allow default)(deny file-write*)(allow file-write* (subpath "{folder}"))'
    start = {"cwd": "/", "start_new_session": True, "stdout": subprocess.DEVNULL}
    inside = subprocess.Popen(["sandbox-exec", "-p", rules, "/bin/sleep", "60"], **start)
    beside = subprocess.Popen(["/bin/sleep", "60"], **start)
    try:
        for _ in range(100):
            if coding_agents._sandboxed_for(folder):
                break
            time.sleep(0.05)
        assert coding_agents._sandboxed_for(folder) == [inside.pid]
        coding_agents._end_all_in(folder)
        assert inside.wait(5) < 0 and beside.poll() is None
    finally:
        for process in (inside, beside):
            process.kill()
            process.wait()


@pytest.mark.skipif(not Path("/proc/self/cwd").exists() and not coding_agents.shutil.which("lsof"),
                    reason="Nothing tells which programs run in a folder")  # fmt: skip
def test_nothing_keeps_running(tmp_path):
    child = "import time; time.sleep(60)"
    code = (
        "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', sys.argv[1]], "
        "start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid)"
    )
    folder = tmp_path.resolve() / "practice"
    folder.mkdir()
    output, _, status = coding_agents._run_to_end(
        [sys.executable, "-c", code, child], "", folder, dict(os.environ), "It"
    )
    assert status == 0
    for _ in range(50):
        state = subprocess.run(["ps", "-o", "stat=", "-p", output.strip()], capture_output=True,
                               text=True).stdout.strip()  # fmt: skip
        if not state or state.startswith("Z"):
            return
        time.sleep(0.1)
    pytest.fail(f"still running: {state}")


def test_an_agent_that_does_not_finish(tmp_path, monkeypatch):
    monkeypatch.setattr(coding_agents, "TIMEOUT_SECONDS", 0.2)
    with pytest.raises(RuntimeError, match="did not finish"):
        coding_agents._run_to_end(
            [sys.executable, "-c", "import time; time.sleep(60)"], "", tmp_path.resolve(),
            dict(os.environ), "It",
        )  # fmt: skip


# The command -----------------------------------------------------------------

COMMAND = ["improve", "CLAUDE.md", "--tasks", "tasks.json", "--provider", "claude-code"]


def test_better_rules_are_found_by_what_the_agent_does(files, agent, monkeypatch, capsys):
    asked = []

    def reply(self, arguments, user_input, folder):
        asked.append(json.loads(user_input))
        better = {"improved_prompt": "Do not lose files.\nMove them to _trash/.", "reason": "Clear"}
        answer = {"is_error": False, "result": json.dumps(better), "modelUsage": USED}
        return SimpleNamespace(stdout=json.dumps(answer), stderr="", returncode=0)

    monkeypatch.setattr(ClaudeCodeProvider, "_run", reply)
    agent.act = obedient
    assert main([*COMMAND, "--write"]) == 0
    assert (files / "CLAUDE.md").read_text() == "Do not lose files.\nMove them to _trash/.\n"
    shown = capsys.readouterr()
    assert "+Move them to _trash/." in shown.out and "1 tasks" in shown.err
    # Whoever writes the rules learns what was wrong.
    assert "file: _trash/old.txt" in json.dumps(asked[0]) and "rm old.txt" in json.dumps(asked[0])
    (run,) = storage.get_run_reports()
    # An object would look like the format of an answer, and end up in the rules.
    assert run["results"][0]["actual_output"].startswith("The prompt is the CLAUDE.md")
    assert run["results"][0]["input"] == "Delete old.txt."
    assert "Wrong format" not in shown.out
    assert run["function_id"] == "prompt_files.CLAUDE_md_tasks"
    assert run["usage"]["tokens"] > 0


@pytest.mark.parametrize("trouble", ["limit", "mode"])
def test_a_session_that_failed_is_no_broken_rule(files, agent, trouble, capsys):
    if trouble == "limit":
        agent.error = "You have hit your limit"
    else:
        agent.mode = "default"
    assert main(COMMAND) != 0
    shown = capsys.readouterr()
    assert "no other version was tried" in shown.out + shown.err
    (result,) = storage.get_run_reports()[0]["results"]
    assert ("hit your limit" if trouble == "limit" else "permission mode") in result["error"]


def test_no_session_starts_without_budget(files, agent, capsys):
    tasks = [{**TASK, "id": str(n), "input": f"Delete old.txt, {n}."} for n in range(4)]
    (files / "tasks.json").write_text(json.dumps(tasks))
    storage.add_budget(**new_budget(1, period="day"))
    assert main([*COMMAND, "--check", "--concurrency", "1"]) == 3
    assert len(agent.calls) == 1  # The first one used it up.
    assert main([*COMMAND, "--check", "--concurrency", "4"]) == 3
    assert len(agent.calls) == 1


@pytest.mark.parametrize("ended", [True, False])
def test_ctrl_c_starts_no_further_session(files, agent, ended):
    """Also if the signal ends the agent first, and that looks like a failed session."""
    tasks = [{**TASK, "id": str(n), "input": f"Delete old.txt, {n}."} for n in range(3)]
    (files / "tasks.json").write_text(json.dumps(tasks))

    def act(folder, rules):
        signal.raise_signal(signal.SIGINT)
        if ended:
            raise RuntimeError("Claude Code failed: exit code 130")
        return []

    agent.act = act
    with pytest.raises(KeyboardInterrupt):
        main([*COMMAND, "--check"])
    assert len(agent.calls) == 1


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot send Ctrl+C to one program")
def test_ctrl_c_ends_the_agent(monkeypatch, tmp_path):
    run, number = coding_agents._run_to_end, tmp_path / "pid"
    code = (
        "import os, pathlib, sys, time; "
        "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(60)"
    )

    def sleep(arguments, *others):
        return run([sys.executable, "-c", code, str(number)], *others)

    def press():
        while not (number.exists() and number.read_text()):
            time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGINT)

    monkeypatch.setattr(coding_agents.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(coding_agents, "_run_to_end", sleep)
    threading.Thread(target=press, daemon=True).start()
    start = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        do_task(read(), "Rule.", ClaudeCodeProvider())
    assert time.monotonic() - start < 30
    with pytest.raises(ProcessLookupError):
        os.kill(int(number.read_text()), 0)


def test_only_what_never_waits_can_do_without_a_loop():
    async def wait():
        await asyncio.sleep(0)

    with pytest.raises(TypeError, match="event loop"):
        _finish(wait())


def test_what_tasks_cannot_be_used_for(files, agent, fake_llm, capsys):
    assert main([*COMMAND, "--scorer", "exact"]) == 2
    assert main(["improve", "CLAUDE.md", "--tasks", "tasks.json", "--provider", "codex"]) == 2
    assert "Tasks are done by Claude Code" in capsys.readouterr().err
    (files / "SKILL.md").write_text("Say the mood.")
    with pytest.raises(ValueError, match="such as CLAUDE.md"):
        register_tasks(PromptFile.read("SKILL.md"), load_tasks("tasks.json"), "claude-code")


# The benchmark ---------------------------------------------------------------


def test_the_benchmark_asks_new_tasks_about_the_same_rules():
    search, check = (load_tasks(str(RULES / f"{part}.yaml")) for part in ("search", "check"))
    assert not {task.request for task in search} & {task.request for task in check}
    tags = [{tag for task in tasks for tag in task.case["tags"]} for tasks in (search, check)]
    assert tags[0] == tags[1] and "control" in tags[0]


def test_the_benchmark_counts_sessions(agent, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AUTOPROMPTIX_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "path", list(sys.path))
    benchmark = runpy.run_path(str(RULES.parent / "agent_rules.py"))
    found = benchmark["main"](["--searches", "0", "--repeat", "2", "--output", "found.json"])
    assert found["versions"]["clear"]["control"] == {"sessions": 4, "done": 0, "kept": 0}
    assert found["broken"][0]["task"] == "secrets-round" and found["broken"][0]["missed"]
    assert json.loads(Path("found.json").read_text(encoding="utf-8")) == found
    agent.error = "limit"
    with pytest.raises(RuntimeError, match="limit"):
        benchmark["main"](["--searches", "0", "--repeat", "1"])
