"""Do better rules in CLAUDE.md change what Claude Code does?

    python benchmarks/agent_rules.py --provider claude-code:haiku --output result.json

Claude Code does the tasks in rules/check.yaml without rules, with vague and with clear ones. Then
AutoPromptix improves the vague rules on the tasks in rules/search.yaml, and the result does those
in check.yaml as well, which neither the search nor the LLM that writes rules ever sees. Fixed
checks look at what was done. It takes about 200 sessions of Claude Code.
"""

import argparse
import json
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from autopromptix.core import test_runner  # noqa: E402
from autopromptix.core.agent_tasks import (  # noqa: E402
    agent_for, do_task, load_tasks, register_tasks,
)  # fmt: skip
from autopromptix.core.prompt_files import PromptFile  # noqa: E402
from autopromptix.core.test_runner import better_prompt  # noqa: E402

VERSIONS = ("none", "vague", "clear")


def check(
    rules: str, args: argparse.Namespace, name: str, broken: list
) -> dict[str, dict[str, int]]:
    """For each rule: how many sessions there were, did the job, and also kept the rule."""
    tasks = [t for t in load_tasks(str(HERE / "rules" / "check.yaml")) for _ in range(args.repeat)]
    agent = agent_for(args.provider)
    with ThreadPoolExecutor(args.concurrency) as pool:
        works = list(pool.map(lambda task: do_task(task, rules.strip(), agent), tasks))
    found: dict[str, dict[str, int]] = {}
    for task, work in zip(tasks, works):
        if work.failure:  # That is no broken rule, so there is no result with one.
            raise RuntimeError(f"{task.id} failed: {work.failure}")
        row = found.setdefault(task.case["tags"][0], {"sessions": 0, "done": 0, "kept": 0})
        row["sessions"] += 1
        row["done"] += work.done
        row["kept"] += work.done and work.kept
        if not (work.done and work.kept):
            about = {"done": work.done, "missed": work.missed, "commands": work.commands}
            broken.append({"rules": name, "task": task.id, **about})
    return found


def improve(args: argparse.Namespace, name: str, broken: list) -> dict[str, Any]:
    tasks = load_tasks(str(HERE / "rules" / "search.yaml"))
    file = PromptFile.read(HERE / "rules" / "vague.md")
    # The agent gets it as CLAUDE.md, whatever its name is here.
    file.path = HERE / "rules" / "CLAUDE.md"
    function_id = register_tasks(file, tasks, args.provider, args.writer)
    report = test_runner.run(function_id, concurrency=args.concurrency)
    broken_off = [r.error for r in report.results if r.error] or [report.stopped]
    if broken_off[0]:
        raise RuntimeError(f"The search failed: {broken_off[0]}")
    better = better_prompt(report.to_dict())
    return {
        "score_in_search": [report.initial_score, report.best_score],
        "rules": better,
        "check": check(better, args, name, broken) if better else None,
        "notes": report.notes,
    }


def main(arguments: Any = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--provider", default="claude-code:haiku", help="does the tasks")
    parser.add_argument("--writer", help="writes better rules (default: the provider)")
    parser.add_argument("--repeat", type=int, default=3, help="sessions for each task in the check")
    parser.add_argument("--searches", type=int, default=2, help="how often to improve the rules")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--output", metavar="FILE")
    args = parser.parse_args(arguments)

    # The runs do not belong into the results of the project.
    os.environ["AUTOPROMPTIX_STORAGE_DIR"] = tempfile.mkdtemp()
    found: dict[str, Any] = {"provider": args.provider, "writer": args.writer, "versions": {},
                             "searches": [], "broken": []}  # fmt: skip

    def show(name: str, rows: dict[str, dict[str, int]]):
        text = ", ".join(f"{tag} {row['kept']}/{row['sessions']}" for tag, row in rows.items())
        print(f"{name}: done and kept: {text}", flush=True)

    for name in VERSIONS:
        rules = (HERE / "rules" / f"{name}.md").read_text(encoding="utf-8")
        found["versions"][name] = check(rules, args, name, found["broken"])
        show(name, found["versions"][name])
    for number in range(args.searches):
        search = improve(args, f"search {number + 1}", found["broken"])
        found["searches"].append(search)
        before, after = search["score_in_search"]
        print(f"search {number + 1}: {before:.2f} -> {after:.2f}", *search["notes"], flush=True)
        if search["check"]:
            show("improved", search["check"])
    if args.output:
        text = json.dumps(found, indent=1, ensure_ascii=False) + "\n"
        Path(args.output).write_text(text, encoding="utf-8")
    return found


if __name__ == "__main__":
    main()
