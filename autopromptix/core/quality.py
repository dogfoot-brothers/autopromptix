"""How far the score of a test run can be trusted.

This does not judge the function or its prompt, only the evidence: how many cases there are,
whether they compare anything, and how much the results vary.
"""

from collections import defaultdict
from statistics import mean, pstdev
from typing import Any, Iterable, Optional

from .diagnosis import FREE_TEXT_WORDS
from .evidence import share_interval
from .scorer import tokenize
from .test_runner import BASELINE
from .values import to_text

HIGH, MEDIUM = 0.75, 0.5
# Without repeated runs nobody knows how much is chance.
UNKNOWN_SPREAD = 0.8
FEW_CASES = 10


def _baseline(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in report["results"] if r["prompt_version"] == BASELINE]


def _attempts(result: dict[str, Any]) -> list[dict[str, Any]]:
    return (result.get("metadata") or {}).get("attempts") or [result]


def _key(result: dict[str, Any]) -> tuple:
    return result["test_name"], repr(result["input"]), repr(result["expected_output"])


def _same_test(report: dict[str, Any], other: dict[str, Any]) -> bool:
    return report["initial_prompt"] == other["initial_prompt"] and (
        sorted(map(_key, _baseline(report))) == sorted(map(_key, _baseline(other)))
    )


def assess(report: dict[str, Any], others: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """Rate the evidence behind ``report["initial_score"]``.

    ``others`` are further runs of the function. Those with the same prompt and cases show, like
    repeated cases, how much the results vary.

    ``trust`` is 0 to 1: the width of the 95% interval around the share of passed cases, lowered
    by cases that were not judged and by the spread. ``level`` is high, medium, low or none.
    """
    results = _baseline(report)
    reasons: list[dict[str, str]] = []

    def reason(kind: str, message: str, severity: str = "warning"):
        reasons.append({"kind": kind, "severity": severity, "message": message})

    count = len(results)
    weights = [r["weight"] for r in results if r["weight"] > 0]
    # Repeated inputs and one dominating weight make many cases count like few.
    even = sum(weights) ** 2 / sum(w * w for w in weights) if weights else 0
    different = len({repr(r["input"]) for r in results})
    effective = min(even, different)
    passed = sum(r["passed"] for r in results)
    low, high = share_interval(passed / count * effective if count else 0, effective)
    if effective < FEW_CASES:
        reason(
            "few_cases",
            f"{_count(count, 'case')}: with so few, the share of passed cases in real use "
            f"can be anywhere from {low:.0%} to {high:.0%}.",
        )
    else:
        reason(
            "interval",
            f"{_count(count, 'case')}: the share of passed cases in real use is probably between "
            f"{low:.0%} and {high:.0%}. More cases narrow this down.",
            "info",
        )
    if different < count:
        reason("repeated_inputs", f"{count - different} of {count} cases repeat another input.")
    if even < 0.5 * count:
        reason("uneven_weights", "A few heavy cases decide the score.")

    scoring = [(r.get("metadata") or {}).get("scoring") for r in results]
    unjudged = sum(s == "ran" for s in scoring)
    if unjudged:
        reason(
            "not_judged",
            f"{unjudged} of {count} cases have no expected output and no scorer. They count as 1 "
            "whatever the function answers.",
        )
    unscored = sum(r["success"] and r["error"] is not None for r in results)
    if unscored:
        reason("scoring_errors", f"{unscored} of {count} answers could not be scored.")
    failed = sum(not r["success"] for r in results)
    if failed:
        reason(
            "errors", f"The function raised an error in {failed} of {count} cases. "
            "Their score of 0 says nothing about the prompt.",
        )  # fmt: skip
    free_text = sum(
        s == "similarity" and len(tokenize(to_text(r["expected_output"]) or "")) >= FREE_TEXT_WORDS
        for s, r in zip(scoring, results)
    )
    if free_text:
        reason(
            "words_only",
            f"{free_text} of {count} cases compare free text by its words, not its meaning. "
            'scorer="llm" judges the meaning.',
        )

    attempts = defaultdict(list)
    earlier = [o for o in others if o["run_id"] != report["run_id"] and _same_test(report, o)]
    for run in (report, *earlier):
        for result in _baseline(run):
            attempts[_key(result)] += _attempts(result)
    repeats = min((len(a) for a in attempts.values()), default=0)
    spread: Optional[float] = None
    unstable: list[str] = []
    if repeats > 1:
        spread = mean(pstdev(a["score"] for a in tries) for tries in attempts.values())
        unstable = [
            key[0] for key, tries in attempts.items() if len({bool(a["passed"]) for a in tries}) > 1
        ]
        if unstable:
            reason(
                "unstable",
                f"{len(unstable)} of {count} cases both passed and failed in {repeats} attempts "
                f"with the same prompt: {', '.join(unstable[:5])}"
                + (" and more." if len(unstable) > 5 else "."),
            )
        else:
            reason("stable", f"Each case had the same outcome in {repeats} attempts.", "info")
    elif count:
        reason(
            "not_repeated",
            "Each case ran once, so it is unknown how much is chance. Use repeat to find out.",
            "info",
        )

    judged = 1 - (unjudged + unscored + failed + 0.5 * free_text) / count if count else 0
    steady = UNKNOWN_SPREAD if spread is None else 1 - 2 * spread
    trust = max(0.0, 1 - (high - low)) * max(0.0, judged) * max(0.0, steady)
    if report.get("is_mock"):
        trust = 0.0
        reasons.insert(
            0,
            {
                "kind": "mock",
                "severity": "warning",
                "message": "The mock provider answered, not a real LLM. The score means nothing.",
            },
        )
    return {
        "trust": round(trust, 2),
        "level": "none" if trust == 0
        else "high" if trust >= HIGH else "medium" if trust >= MEDIUM else "low",
        "cases": count,
        "passed_cases": passed,
        "pass_interval": [round(low, 2), round(high, 2)],
        "attempts": repeats,
        "spread": None if spread is None else round(spread, 3),
        "unstable_cases": unstable,
        "reasons": reasons,
    }  # fmt: skip


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"
