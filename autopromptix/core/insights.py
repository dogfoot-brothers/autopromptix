"""What the recorded runs show over time: trends, regressions and what tends to help."""

from collections import defaultdict
from datetime import timedelta
from statistics import mean
from typing import Any, Optional

from .prompt_improver import PromptImprover
from .storage import StorageManager, timestamp
from .test_runner import BASELINE, better_prompt

# How many runs of a function are looked at, and how many it takes to say something.
RECENT_RUNS = 10
MIN_RUNS = 3
SCORE_DROP = 0.1
SLOWDOWN = 2.0
MIN_SLOWDOWN_SECONDS = 0.5


def _baseline(run: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The unchanged function's results by case."""
    return {r["test_name"]: r for r in run["results"] if r["prompt_version"] == BASELINE}


def cases_of(run: dict[str, Any]) -> list[tuple]:
    """What was tested. Scores can only be compared between runs with the same."""
    return sorted((name, repr(r["input"]), repr(r["expected_output"]))
                  for name, r in _baseline(run).items())  # fmt: skip


class Insights:
    """Reads the runs in the storage. Nothing here calls an LLM.

    Runs with the mock provider say nothing about a prompt, so :meth:`find` leaves them out.
    """

    def __init__(self, storage: StorageManager, improver: PromptImprover):
        self._storage = storage
        self._improver = improver

    def timeline(self, function_id: Optional[str] = None, days: int = 30) -> list[dict[str, Any]]:
        """Runs and scores per day (UTC), oldest first. Days without runs are left out."""
        since = timestamp(timedelta(days=days))
        by_day = defaultdict(list)
        for run in self._storage.get_runs(function_id, limit=10_000):
            if run["timestamp"] >= since and not run["incomplete"]:
                by_day[run["timestamp"][:10]].append(run)
        return [
            {
                "date": day,
                "runs": len(runs),
                "average_score": mean(run["initial_score"] for run in runs),
                "average_best_score": mean(run["best_score"] for run in runs),
                "success_rate": mean(run["initial_score"] >= run["target_score"] for run in runs),
            }
            for day, runs in sorted(by_day.items())
        ]

    def find(self, function_id: Optional[str] = None) -> list[dict[str, Any]]:
        """What deserves attention, warnings first."""
        names = [function_id] if function_id else self._storage.get_all_functions()
        found = []
        for name in names:
            runs = self._storage.get_run_reports(name, limit=RECENT_RUNS)
            runs = [r for r in runs if not r.get("incomplete") and not r.get("is_mock")]
            if runs:
                found += [{"function_id": name, **insight} for insight in self._about(runs)]
        if function_id is None:
            found += self._patterns()
        return sorted(found, key=lambda insight: insight["severity"] != "warning")

    def _about(self, runs: list[dict[str, Any]]):
        latest = runs[0]
        # Scores only say something about each other if they come from the same cases.
        cases = cases_of(latest)
        runs = [run for run in runs if cases_of(run) == cases]
        earlier = runs[1:]

        def insight(kind: str, severity: str, message: str) -> dict[str, Any]:
            return {
                "kind": kind, "severity": severity, "message": message, "run_id": latest["run_id"],
            }  # fmt: skip

        if len(earlier) >= MIN_RUNS:
            usual = mean(run["initial_score"] for run in earlier)
            if latest["initial_score"] <= usual - SCORE_DROP:
                yield insight(
                    "regression",
                    "warning",
                    f"The score fell to {latest['initial_score']:.2f}. The {len(earlier)} runs "
                    f"before averaged {usual:.2f}.",
                )
            now, before = self._seconds(latest), mean(map(self._seconds, earlier))
            if now > before * SLOWDOWN and now - before > MIN_SLOWDOWN_SECONDS:
                yield insight(
                    "slower",
                    "warning",
                    f"A call takes {now:.1f} s now. It was {before:.1f} s on average before.",
                )

        same_prompt = [run for run in runs if run["initial_prompt"] == latest["initial_prompt"]]
        if len(same_prompt) >= MIN_RUNS:
            failing, unstable = [], []
            for name in _baseline(latest):
                passed = [_baseline(run)[name]["passed"] for run in same_prompt]
                if not any(passed):
                    failing.append(name)
                elif not all(passed):
                    unstable.append(name)
            if failing:
                yield insight(
                    "always_failing",
                    "warning",
                    f"Failed in each of the last {len(same_prompt)} runs: {_names(failing)}",
                )
            if unstable:
                yield insight(
                    "unstable",
                    "warning",
                    f"Passes and fails with the same prompt: {_names(unstable)}. A lower "
                    "temperature or a stricter prompt can help.",
                )

        if better_prompt(latest):
            yield insight(
                "better_prompt",
                "info",
                f"The last run found a better prompt: {latest['best_score']:.2f} instead of "
                f"{latest['initial_score']:.2f}. The code still uses the old one.",
            )

    @staticmethod
    def _seconds(run: dict[str, Any]) -> float:
        return mean(result["duration"] for result in _baseline(run).values())

    def _patterns(self):
        for pattern in self._improver.patterns():
            if pattern["tried"] >= MIN_RUNS and pattern["average_gain"] > 0:
                yield {
                    "kind": "pattern",
                    "severity": "info",
                    "function_id": None,
                    "run_id": None,
                    "message": f"Prompts with {pattern['change']} scored better in "
                    f"{pattern['helped']} of {pattern['tried']} attempts "
                    f"({pattern['average_gain']:+.2f} on average).",
                }


def _names(names: list[str]) -> str:
    shown = ", ".join(names[:5])
    return shown if len(names) <= 5 else f"{shown} and {len(names) - 5} more"
