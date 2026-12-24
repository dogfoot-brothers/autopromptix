"""How often does the search adopt a prompt that is no better? A simulation without an LLM.

    python benchmarks/adoption.py

A made-up function answers right with a known probability, so here, unlike in real use, it is known
which prompt is better. The real search of AutoPromptix runs on it a few hundred times. This says
how good its decisions are, not how good the prompts of a real LLM are.
"""

import argparse
import json
import os
import random
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autopromptix.core import LLMProvider, set_provider, test, test_runner, use_prompt  # noqa: E402

CASES = 12
# The chance of a right answer: with the old prompt, and with a new one on the kinds of cases that
# it was written from and on all others.
SCENARIOS = {
    "only fits the cases it was written from": (0.4, 0.95, 0.1),
    "exactly as good as the old one": (0.6, 0.6, 0.6),
    "really better": (0.4, 0.8, 0.8),
}


class Writer(LLMProvider):
    """Writes a new prompt each time. What it is worth is in SCENARIOS."""

    name = "simulation"
    is_mock = False

    async def ask(self, system_prompt: str, user_input: str, **options) -> str:
        return json.dumps({"improved_prompt": f"New {random.random()}.", "reason": "-"})


def simulate(scenario: str, holdout: float, runs: int) -> tuple[float, float]:
    """The share of runs that adopt a new prompt: by the first score alone, and by our search."""
    os.environ["AUTOPROMPTIX_STORAGE_DIR"] = tempfile.mkdtemp()
    old, fitted, other = SCENARIOS[scenario]
    chance = random.Random(5)
    items = [f"item {number}" for number in range(CASES)]
    seen: set[str] = set()
    set_provider(Writer())

    @test(test_cases=[(item, "yes") for item in items], target_score=0.95)
    def answer(item: str) -> str:
        new = fitted if item in seen else other
        return "yes" if chance.random() < (old if use_prompt("Old.") == "Old." else new) else "no"

    # The new prompt fits the cases that the LLM was shown. Without held-out cases that is all of
    # them, and what it does not fit are kinds of cases that nobody thought of.
    hold_out = test_runner._hold_out

    def watch(run, share):
        hidden = hold_out(run, share)
        missed = hidden or set(chance.sample(range(CASES), CASES // 4))
        seen.clear()
        seen.update(item for number, item in enumerate(items) if number not in missed)
        return hidden

    test_runner._hold_out = watch
    first = ours = 0
    try:
        for _ in range(runs):
            report = test_runner.run(answer._autopromptix_id, max_iterations=2, holdout=holdout)
            # Only a version that leads at first is measured again, and then has an answer here.
            first += any(v["confirmed"] is not None for v in report.versions)
            ours += report.improved
    finally:
        test_runner._hold_out = hold_out
    return first / runs, ours / runs


def main(arguments: Optional[list[str]] = None):
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--runs", type=int, default=400, help="for each number")
    args = parser.parse_args(arguments)
    print("| The new prompt | Highest score wins | Measured twice | With held-out cases |")
    print("|---|---|---|---|")
    with ProcessPoolExecutor(3) as pool:
        jobs = {
            (name, share): pool.submit(simulate, name, share, args.runs)
            for name in SCENARIOS
            for share in (0, 0.25)
        }
        for name in SCENARIOS:
            first, twice = jobs[name, 0].result()
            _, both = jobs[name, 0.25].result()
            print(f"| {name} | {first:.0%} | {twice:.0%} | {both:.0%} |", flush=True)


if __name__ == "__main__":
    main()
