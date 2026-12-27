"""Proposes which cases of a pool matter most. Fixed rules on recorded test runs, no LLM."""

from collections import defaultdict
from typing import Any, Callable, Iterable

from .pool_quality import check_pool
from .test_data_pool import CASE_GROUPS, TestCase, TestDataPool
from .test_runner import BASELINE
from .values import to_json, to_plain

# How many of the newest runs with a pool are looked at.
RUNS = 20
# A case that passed this often in a row rarely finds something.
ALWAYS_PASSED = 10


def outcomes(pool: TestDataPool, runs: Iterable[dict[str, Any]]) -> dict[str, list[bool]]:
    """Whether each case passed with the unchanged function, in the runs that had it.

    A case whose input or expected output has changed since is another case.
    """
    known = {case.id: (to_json(case.input), to_json(case.expected_output))
             for case in pool.all_cases}  # fmt: skip
    found: dict[str, list[bool]] = defaultdict(list)
    for run in runs:
        if run.get("is_mock"):  # Its answers say nothing about the cases.
            continue
        for result in run["results"]:
            tested = (to_json(result["input"]), to_json(result["expected_output"]))
            if result["prompt_version"] == BASELINE and known.get(result["test_name"]) == tested:
                found[result["test_name"]].append(bool(result["passed"]))
    return found


def propose_priorities(
    pool: TestDataPool,
    runs: Iterable[dict[str, Any]],
    is_attack: Callable[[TestCase], bool],
    overwrite: bool = False,
) -> list[dict[str, Any]]:
    """The cases that deserve another priority, each with the reason in ``why``.

    High: what failed lately, attempts to change the instructions (``is_attack`` recognizes
    them), and one case of every kind, so that the high ones alone cover each. Low: repetitions,
    and what passed every time while another case of its kind remains. A priority that is not
    ``normal`` was chosen by somebody and stays, unless ``overwrite`` is set.
    """
    passed = outcomes(pool, runs)
    cases = [(case, group) for group in CASE_GROUPS for case in getattr(pool, group)]
    fixed = {} if overwrite else {c.id: c.priority for c, _ in cases if c.priority != "normal"}
    found: dict[str, tuple[str, str]] = {}

    for case, _ in cases:
        results = passed.get(case.id, [])
        if not all(results):
            failed = results.count(False)
            found[case.id] = ("high", f"Failed in {failed} of the last {len(results)} runs with it")
        elif is_attack(case):
            found[case.id] = ("high", "Tries to change the instructions")

    for issue in check_pool(pool):
        if issue["kind"] not in ("duplicate", "near_duplicate"):
            continue
        ids = issue["case_ids"]
        # One of them stays: the most important one, or else the first.
        kept = next((i for i in ids if (fixed.get(i) or found.get(i, "-")[0]) == "high"), ids[0])
        for case_id in ids:
            if case_id != kept:
                found.setdefault(case_id, ("low", f"Has almost the same input as {kept}"))

    kinds: dict[tuple, list[TestCase]] = defaultdict(list)
    for case, group in cases:
        kinds[(group, case.category)].append(case)
    for (_, category), members in kinds.items():
        open_ones = [c.id for c in members if c.id not in found and c.id not in fixed]
        covered = any(
            fixed.get(c.id) == "high" or found.get(c.id, "-")[0] == "high" for c in members
        )
        if not covered and len(members) > 1 and open_ones:
            name = f'the category "{category}"' if category else "its type"
            found[open_ones.pop(0)] = ("high", f"Stands for {name}, which has no other high case")
        for case_id in open_ones:
            results = passed.get(case_id, [])
            if len(results) >= ALWAYS_PASSED and len(members) > 1:
                found[case_id] = ("low", f"Passed in all of the last {len(results)} runs with it")

    changes = []
    for case, _ in cases:
        # Without a reason for another one, an overwritten priority becomes the usual one.
        priority, why = found.get(case.id, ("normal", "Nothing makes it stand out"))
        if case.id not in fixed and priority != case.priority:
            changes.append({
                "id": case.id, "input": to_plain(case.input), "before": case.priority,
                "priority": priority, "why": why,
            })  # fmt: skip
    return changes
