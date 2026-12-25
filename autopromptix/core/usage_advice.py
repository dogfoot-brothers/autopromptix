"""Ways to spend less and to answer faster, found in the numbers of recorded test runs.

Nothing here calls an LLM or guesses: each suggestion names the measurements behind it.
"""

from statistics import median
from typing import Any, Iterator, Optional

from .storage import StorageManager
from .test_runner import BASELINE
from .tokens import format_money

Report = dict[str, Any]

# Scores closer than this count as the same.
SAME_SCORE = 0.02
# Differences below these are not worth a change.
MIN_SAVING = 0.2
MIN_SECONDS = 0.5
# How many cases it takes before their durations say something.
MIN_CASES = 3
SLOW_FACTOR = 3
JUDGE_SHARE = 0.5
MANY_CASES = 5


def suggest(storage: StorageManager, function_id: Optional[str] = None) -> list[dict[str, Any]]:
    """What the newest complete run of each function shows."""
    found = []
    for name in [function_id] if function_id else storage.get_all_functions():
        runs = storage.get_run_reports(name, limit=10)
        run = next((run for run in runs if not run.get("incomplete")), None)
        if run is not None:
            found += [
                {"function_id": name, "run_id": run["run_id"], "kind": kind, "message": message}
                for kind, message in _about(run)
            ]
    return found


def _tokens(version: dict[str, Any]) -> Optional[int]:
    used = [version.get("input_tokens"), version.get("output_tokens")]
    return None if None in used else sum(used)


def _label(version: dict[str, Any]) -> str:
    settings = ", ".join(f"{name}={value}" for name, value in version["parameters"].items())
    return version["version"] if settings in ("", version["version"]) else (
        f"{version['version']} ({settings})"
    )  # fmt: skip


def _about(run: Report) -> Iterator[tuple[str, str]]:
    versions = [
        v for v in run["versions"] if not v["scoring_errors"] and not v.get("incomplete")
    ]
    now = next((v for v in versions if v["version"] == BASELINE), None)
    if now is None:
        return
    # A version that answers worse than now is no way to save.
    others = [
        v
        for v in versions
        if v is not now
        and v["score"] >= now["score"] - SAME_SCORE
        and not v.get("overfitted")
    ]
    yield from _cheaper(now, others)
    yield from _expensive_gain(run, now, versions)
    yield from _faster(run, now, others)
    yield from _slow_cases(run)
    yield from _judge(run)


def _cheaper(now: dict[str, Any], others: list[dict[str, Any]]):
    used = _tokens(now)
    measured = [v for v in others if _tokens(v) is not None]
    if not used or not measured:
        return
    best = min(measured, key=lambda v: (_tokens(v), -v["score"]))
    saving = 1 - _tokens(best) / used
    if saving >= MIN_SAVING:
        cost = ""
        if now.get("cost") and best.get("cost") is not None:
            cost = f", {format_money(best['cost'])} instead of {format_money(now['cost'])}"
        yield "fewer_tokens", (
            f"{_label(best)} scores {best['score']:.2f} (now {now['score']:.2f}) with {saving:.0%} "
            f"fewer tokens: {_tokens(best):,} instead of {used:,} for the same cases{cost}."
        )


def _expensive_gain(run: Report, now: dict[str, Any], versions: list[dict[str, Any]]):
    """The best version is hardly better, but uses many more tokens."""
    best = max(versions, key=lambda v: v["score"])
    used, more = _tokens(now), _tokens(best)
    gain = best["score"] - now["score"]
    if used and more and 0 < gain <= SAME_SCORE and more >= used * (1 + MIN_SAVING):
        yield "expensive_gain", (
            f"{_label(best)} gains only {gain:.3f} points but uses {more / used - 1:.0%} more "
            f"tokens ({more:,} instead of {used:,}). It may not be worth it."
        )


def _seconds(run: Report, version: str) -> Optional[float]:
    """The usual duration of a case. None if the cache answered or there are too few."""
    results = [r for r in run["results"] if r["prompt_version"] == version and r["success"]]
    if len(results) < MIN_CASES or any(r.get("cached") for r in results):
        return None
    return median(r["duration"] for r in results)


def _faster(run: Report, now: dict[str, Any], others: list[dict[str, Any]]):
    usual = _seconds(run, now["version"])
    timed = [(s, v) for v in others if (s := _seconds(run, v["version"])) is not None]
    if usual is None or not timed:
        return
    seconds, best = min(timed, key=lambda entry: entry[0])
    if usual - seconds >= MIN_SECONDS and seconds <= usual * (1 - MIN_SAVING):
        yield "faster", (
            f"{_label(best)} scores {best['score']:.2f} (now {now['score']:.2f}) and answers in "
            f"{seconds:.1f} s instead of {usual:.1f} s (median)."
        )


def _slow_cases(run: Report):
    usual = _seconds(run, BASELINE)
    results = [r for r in run["results"] if r["prompt_version"] == BASELINE]
    if usual is None or len(results) < MANY_CASES:
        return
    slow = [
        r for r in results
        if r["duration"] >= usual * SLOW_FACTOR and r["duration"] - usual >= MIN_SECONDS
    ]  # fmt: skip
    if not slow:
        return
    slow.sort(key=lambda r: -r["duration"])
    names = ", ".join(f"{r['test_name']} ({r['duration']:.1f} s)" for r in slow[:5])
    more = f" and {len(slow) - 5} more" if len(slow) > 5 else ""
    text = f"Unusually slow: {names}{more}. The median is {usual:.1f} s."
    outputs = [r["output_tokens"] for r in results if r.get("output_tokens") is not None]
    longest = slow[0].get("output_tokens")
    if longest and len(outputs) == len(results) and longest >= 2 * median(outputs):
        text += (
            f" The slowest wrote {longest:,} tokens, the median is {median(outputs):,.0f}: asking "
            "for a shorter answer can help."
        )
    yield "slow_cases", text


def _judge(run: Report):
    usage = run.get("usage") or {}
    judge = next((p for p in usage.get("by_purpose", []) if p["purpose"] == "judge"), None)
    if judge and judge["tokens"] and usage["tokens"]:
        share = judge["tokens"] / usage["tokens"]
        if share >= JUDGE_SHARE:
            yield "costly_judge", (
                f"Scoring used {share:.0%} of the run's tokens ({judge['tokens']:,} of "
                f"{usage['tokens']:,}). A scorer function or expected outputs that can be compared "
                "as text need none."
            )
