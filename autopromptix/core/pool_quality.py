"""Finds weaknesses in the test cases of a pool. Fixed rules, no LLM."""

import json
import re
from collections import Counter, defaultdict
from typing import Any

from rapidfuzz import fuzz

from .test_data_pool import TestCase, TestDataPool
from .values import to_json, to_text

# The most serious first.
SEVERITIES = ("error", "warning", "info")

MIN_CASES = 5
# Inputs that share this much of their text count as almost the same.
NEAR_DUPLICATE = 90
# Expected outputs up to this length can be labels, such as "positive".
MAX_LABEL_LENGTH = 40
ONE_SIDED = 0.8


def _key(value: Any) -> str:
    """Equal for equal values, whatever the order of the keys in a dict."""
    return json.dumps(json.loads(to_json(value)), sort_keys=True)


def check_pool(pool: TestDataPool, min_cases: int = MIN_CASES) -> list[dict[str, Any]]:
    """What deserves attention: ``kind``, ``severity``, ``message`` and ``case_ids``."""
    issues = [
        {"kind": kind, "severity": severity, "message": message, "case_ids": ids}
        for check in (_ids, _repeated, nearly_repeated, _missing, _one_sided)
        for kind, severity, message, ids in check(pool.all_cases)
    ]
    if not pool.total_cases:
        issues.append(_about_pool("empty", "error", "The pool has no test cases"))
    elif pool.total_cases < min_cases:
        issues.append(
            _about_pool(
                "too_few",
                "warning",
                f"Only {pool.total_cases} of at least {min_cases} cases. A single answer changes "
                "the score a lot.",
            )
        )
    if pool.total_cases and not pool.edge_cases and not pool.negative_cases:
        issues.append(
            _about_pool("only_usual", "info", "There are no edge cases and no negative cases")
        )
    return sorted(issues, key=lambda issue: SEVERITIES.index(issue["severity"]))


def _about_pool(kind: str, severity: str, message: str) -> dict[str, Any]:
    return {"kind": kind, "severity": severity, "message": message, "case_ids": []}


def _ids(cases: list[TestCase]):
    for case_id, count in Counter(case.id for case in cases).items():
        if count > 1:
            yield "same_id", "error", f"{count} cases have the id {case_id}", [case_id]


def same_inputs(cases: list[TestCase]) -> list[list[TestCase]]:
    """Groups of cases with exactly the same input."""
    by_input = defaultdict(list)
    for case in cases:
        by_input[_key(case.input)].append(case)
    return [same for same in by_input.values() if len(same) > 1]


def _repeated(cases: list[TestCase]):
    for same in same_inputs(cases):
        ids = [case.id for case in same]
        expected = {_key(c.expected_output) for c in same if c.expected_output is not None}
        if len(expected) > 1:
            yield (
                "contradiction",
                "error",
                f"{_names(ids)} have the same input but expect different outputs, so at least one "
                "of them has to fail",
                ids,
            )
        else:
            yield (
                "duplicate",
                "warning",
                f"{_names(ids)} have the same input, which therefore counts {len(ids)} times",
                ids,
            )


def nearly_repeated(cases: list[TestCase]):
    """Groups of cases whose inputs differ in a few letters only."""
    texts = {}
    for case in cases:
        text = " ".join((to_text(case.input) or "").lower().split())
        # Exact duplicates have an issue of their own, so one of them is enough here.
        texts.setdefault(_key(case.input), (text, re.findall(r"\d+", text), case.id))
    items = sorted((item for item in texts.values() if item[0]), key=lambda item: len(item[0]))

    group_of: dict[str, list[str]] = {}
    for index, (text, numbers, case_id) in enumerate(items):
        for other, other_numbers, other_id in items[index + 1 :]:
            # From here on the texts are too long to be this similar.
            if 2 * len(text) / (len(text) + len(other)) * 100 < NEAR_DUPLICATE:
                break
            # "2 + 2" and "2 + 3" are different questions.
            if numbers == other_numbers and fuzz.ratio(text, other) >= NEAR_DUPLICATE:
                mine = group_of.setdefault(case_id, [case_id])
                theirs = group_of.setdefault(other_id, [other_id])
                if mine is not theirs:
                    mine.extend(theirs)
                    group_of.update(dict.fromkeys(theirs, mine))
    for ids in {id(group): group for group in group_of.values()}.values():
        yield (
            "near_duplicate",
            "info",
            f"{_names(ids)} have almost the same input. Different inputs test more.",
            ids,
        )


def _missing(cases: list[TestCase]):
    ids = [case.id for case in cases if case.expected_output is None]
    if ids:
        yield (
            "no_expected_output",
            "warning",
            f"{_names(ids)}: no expected output. Without a scorer or an expected_output in the "
            "decorator, any answer counts as right.",
            ids,
        )


def _one_sided(cases: list[TestCase]):
    """Labels of which nearly all are the same."""
    expected = [to_text(c.expected_output) for c in cases if c.expected_output is not None]
    counts = Counter(" ".join(text.lower().split()) for text in expected)
    are_labels = all(len(text) <= MAX_LABEL_LENGTH for text in counts)
    # Fewer say nothing, and if most outputs are different they are not labels.
    if len(expected) < MIN_CASES or not are_labels or len(counts) > len(expected) / 2:
        return
    label, count = counts.most_common(1)[0]
    if count / len(expected) >= ONE_SIDED:
        ids = [
            c.id for c in cases if c.expected_output is not None
            and " ".join(to_text(c.expected_output).lower().split()) == label
        ]  # fmt: skip
        yield (
            "one_sided",
            "warning",
            f"{count} of {len(expected)} cases expect {label!r}. A function that always answers "
            "this would score well.",
            ids,
        )


def _names(ids: list[str]) -> str:
    shown = ", ".join(ids[:5])
    return shown if len(ids) <= 5 else f"{shown} and {len(ids) - 5} more"
