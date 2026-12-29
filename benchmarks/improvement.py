"""Does a better score on the test cases mean better answers to new questions?

    python benchmarks/improvement.py --provider claude-code:haiku --output result.json
    python benchmarks/improvement.py banking snarks causality --provider claude-code:haiku

For each task, AutoPromptix improves the prompt on the search cases. Then the old and the new
prompt answer the check cases, which neither the search nor the LLM that writes prompts ever sees.
Only this second result counts. It needs a real LLM and a few hundred requests for each task.

The cases of tickets and reviews are here, in search.csv and check.csv. Those of banking, snarks and
causality are from public datasets, which public_data.py downloads.
"""

import argparse
import json
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import public_data  # noqa: E402
from autopromptix.core import get_provider, test_runner  # noqa: E402
from autopromptix.core.evidence import chance_of_lead, share_interval  # noqa: E402
from autopromptix.core.prompt_files import PromptFile  # noqa: E402
from autopromptix.core.test_data_pool import load_cases  # noqa: E402
from autopromptix.core.test_runner import better_prompt  # noqa: E402

TASKS = ("tickets", "reviews")
PUBLIC_TASKS = tuple(public_data.DATASETS)


def _cases(task: str) -> tuple[list, list]:
    """The cases to search with, and others to check the result with."""
    if task in PUBLIC_TASKS:
        return public_data.load(task)
    search, check = (load_cases(str(HERE / task / f"{part}.csv")) for part in ("search", "check"))
    return search, check


def _complete(report):
    """A failed request is no wrong answer, so there is no result with one."""
    broken = [r.error for r in report.results if r.error]
    if broken or report.stopped:
        raise RuntimeError(f"{len(broken)} requests failed: {(broken or [report.stopped])[0]}")
    return report


def _answers(file: PromptFile, cases: list, args: argparse.Namespace):
    """The report on a prompt that stays as it is."""
    function_id = file.register(cases, args.provider, args.writer, "exact")
    return _complete(
        test_runner.run(function_id, auto_improve=False, concurrency=args.concurrency)
    )


def _right(report) -> list[bool]:
    """Which cases were answered right."""
    return [result.passed for result in report.results]


def _side(right: list[bool]) -> dict[str, Any]:
    low, high = share_interval(sum(right), len(right))
    return {"right": sum(right), "of": len(right), "from": round(low, 2), "to": round(high, 2)}


def measure(task: str, args: argparse.Namespace) -> dict[str, Any]:
    file = PromptFile.read(HERE / task / "prompt.md")
    search, check = _cases(task)

    # A label is right or wrong, so nobody can argue about the score.
    function_id = file.register(search, args.provider, args.writer, "exact")
    found = test_runner.run(
        function_id, target_score=1.0, max_iterations=args.max_iterations,
        concurrency=args.concurrency,
    )  # fmt: skip
    better = better_prompt(_complete(found).to_dict())
    result = {
        "task": task,
        "search_cases": found.case_count,
        "search_before": round(found.initial_score, 2),
        "search_after": round(found.best_score, 2),
        "prompts_tried": len(found.versions) - 1,
        # Also those that were not adopted, and why. "confirmed" is null if one did not lead at all.
        "versions": [
            {key: version[key] for key in ("version", "score", "confirmed", "prompt")}
            for version in found.versions[1:]
        ],
        "notes": found.notes,
        "old_prompt": file.prompt,
        "new_prompt": better,
    }

    reports = [found, _answers(file, check, args)]
    before = _right(reports[1])
    result["check_before"] = _side(before)
    if better:
        reports.append(_answers(replace(file, prompt=better), check, args))
        after = _right(reports[2])
        result["check_after"] = _side(after)
        result["chance"] = round(chance_of_lead([a - b for a, b in zip(after, before)]), 3)
    result["requests"] = sum(report.usage["calls"] for report in reports)
    # Names such as "haiku" mean another model after a while.
    used = {row["model"] for report in reports for row in report.usage["by_model"]}
    result["models"] = sorted(model for model in used if model)
    return result


def describe(result: dict[str, Any]) -> str:
    def share(side):
        return f"{side['right']}/{side['of']} ({side['from']:.0%} to {side['to']:.0%})"

    after = share(result["check_after"]) if result["new_prompt"] else "no better prompt found"
    chance = f"{result['chance']:.3f}" if result["new_prompt"] else ""
    return (
        f"| {result['task']} | {result['search_before']:.2f} → {result['search_after']:.2f} "
        f"| {share(result['check_before'])} | {after} | {chance} |"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument(
        "tasks", nargs="*",
        help=f"{', '.join(TASKS)} (default: these), or with a download {', '.join(PUBLIC_TASKS)}",
    )  # fmt: skip
    parser.add_argument("--provider", help="who answers, as in claude-code:haiku or openai:MODEL")
    parser.add_argument("--writer", help="who writes prompts (default: the provider)")
    parser.add_argument("--max-iterations", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--output", type=Path, help="write everything, with the prompts, as JSON")
    args = parser.parse_args()
    unknown = set(args.tasks) - {*TASKS, *PUBLIC_TASKS}
    if unknown:
        parser.error(f"unknown task: {', '.join(sorted(unknown))}")
    if get_provider(args.provider).is_mock:
        parser.error("this needs a real LLM: set an API key or name a provider")

    os.environ["AUTOPROMPTIX_STORAGE_DIR"] = tempfile.mkdtemp()
    results = []
    print("| Task | Score in the search | Old prompt, new cases | New prompt, new cases | Chance |")
    print("|---|---|---|---|---|")
    for task in args.tasks or TASKS:
        results.append(measure(task, args))
        print(describe(results[-1]), flush=True)
        if args.output:
            args.output.write_text(
                json.dumps(
                    {"provider": args.provider, "writer": args.writer, "results": results},
                    indent=2, ensure_ascii=False,
                ) + "\n",
                encoding="utf-8",
            )  # fmt: skip


if __name__ == "__main__":
    main()
