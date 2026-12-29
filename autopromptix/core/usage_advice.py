"""Ways to spend less and to answer faster, found in recorded test runs, calls and comparisons.

Nothing here calls an LLM or guesses: each suggestion names the measurements behind it.
"""

from collections import Counter
from datetime import datetime, timedelta
from statistics import median
from typing import Any, Iterator, Optional

from .. import config
from .budgets import ORDINARY
from .storage import StorageManager, timestamp
from .test_runner import BASELINE
from .tokens import CACHED, COUNTED, FAILED, format_money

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

# Ordinary calls: the newest ones of this time, and how many it takes to say something.
CALL_DAYS = 30
MAX_CALLS = 1000
MIN_CALLS = 50
# Providers do not cache prompts that are much shorter.
LONG_INPUT = 2000
FEW_CACHED = 0.1
MIN_CALL_SECONDS = 1.0
# Requests one after the other, and nearly nothing else, take about as long as the function.
IN_TURN = (0.9, 1.05)


def suggest(storage: StorageManager, function_id: Optional[str] = None) -> list[dict[str, Any]]:
    """What the newest complete run, the newest comparison and the calls of each function show.

    ``run_id`` is None for what does not come from a run.
    """
    names = [function_id] if function_id else sorted(
        {*storage.get_all_functions(), *storage.backend.distinct("comparisons", "function_id")}
    )  # fmt: skip
    found = []
    for name in names:
        runs = storage.get_run_reports(name, limit=10)
        counts = (r for r in runs if not r.get("incomplete") and not r.get("is_mock"))
        run = next(counts, None)
        advice = [(run["run_id"], *entry) for entry in _about(run)] if run else []
        advice += [(None, *entry) for entry in _about_calls(storage, name)]
        advice += [(None, *entry) for entry in _about_comparison(storage, name)]
        found += [
            {"function_id": name, "run_id": run_id, "kind": kind, "message": message}
            for run_id, kind, message in advice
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


# Ordinary calls ---------------------------------------------------------------


def _about_calls(storage: StorageManager, function_id: str) -> Iterator[tuple[str, str]]:
    since = timestamp(timedelta(days=CALL_DAYS))
    if not _spent(storage, function_id, since)["calls"]:
        return  # It asks no LLM, or only the mock.
    columns = ("timestamp", "args", "kwargs", "converted", "execution_time", "success")
    calls = [
        call for call in storage.get_calls(function_id, MAX_CALLS, columns)
        if call["timestamp"] >= since
    ]  # fmt: skip
    if len(calls) < MIN_CALLS:
        return
    # The tokens have to belong to the same calls.
    used = _spent(storage, function_id, calls[-1]["timestamp"])
    if not used["calls"]:
        return
    yield from _repeated(calls, used)
    yield from _long_input(storage, function_id, calls[-1]["timestamp"])
    yield from _waiting(calls, used)


def _spent(storage: StorageManager, function_id: str, since: str) -> Counter:
    """What the LLM calls inside ordinary calls add up to.

    ``saved``: replies from the cache, ``failed``: requests without an answer, ``own``: requests
    that the function made itself, without ask_llm().
    """
    total: Counter = Counter()
    for row in storage.get_usage(("purpose", "status", "provider"), since, function_id):
        if row["purpose"] != ORDINARY:
            continue
        if row["status"] == CACHED:
            total["saved"] += row["calls"]
        elif row["status"] == FAILED:
            total["failed"] += row["calls"]
        elif row["status"] == "ok":
            total.update({name: row[name] for name in COUNTED})
            total["own"] += 0 if row["provider"] else row["calls"]
    return total


def _repeated(calls: list[dict[str, Any]], used: Counter):
    """Calls that the cache of LLM replies could have answered."""
    # The cache works in ask_llm() only.
    if used["saved"] or used["own"] or config.cache_url():
        return
    kept: dict[tuple, datetime] = {}
    repeated = 0
    for call in reversed(calls):
        # Different objects can have the same text.
        if not call["success"] or call["converted"] not in (None, "[]"):
            continue
        key = (call["args"], call["kwargs"])
        when = datetime.fromisoformat(call["timestamp"])
        if key in kept and (when - kept[key]).total_seconds() < config.cache_seconds():
            repeated += 1
        else:
            kept[key] = when
    share = repeated / len(calls)
    if share < MIN_SAVING:
        return
    saving = ""
    if not used["unknown"]:
        tokens = (used["input_tokens"] + used["output_tokens"]) * share
        saving = f", which is about {tokens:,.0f} tokens"
    yield "repeated_calls", (
        f"{share:.0%} of the last {len(calls):,} calls had the same input as one shortly before"
        f"{saving}. If the same answer is fine for them, AUTOPROMPTIX_CACHE saves these LLM calls."
    )


def _long_input(storage: StorageManager, function_id: str, since: str):
    """Long prompts of which the provider's cache holds next to nothing."""
    rows = [
        row for row in storage.get_call_tokens(function_id, MAX_CALLS) if row["timestamp"] >= since
    ]  # fmt: skip
    asked = sum(row["calls"] for row in rows)
    # Not every provider tells what came from its cache.
    if not asked or any(row["unknown"] or row["cached_tokens"] is None for row in rows):
        return
    read = sum(row["input_tokens"] for row in rows)
    usual = read / asked
    cached = sum(row["cached_tokens"] for row in rows) / read if read else 1
    if usual >= LONG_INPUT and cached < FEW_CACHED:
        yield "long_input", (
            f"An LLM call reads {usual:,.0f} tokens on average, and {cached:.0%} of them came from "
            "the provider's prompt cache, which is cheaper and faster. If the calls share a long "
            "text, put it first and what changes last. Some providers also have to be told to "
            "cache it."
        )


def _waiting(calls: list[dict[str, Any]], used: Counter):
    """Where the time of a slow function goes."""
    seconds = [call["execution_time"] or 0.0 for call in calls if call["success"]]
    # Failed calls may have asked the LLM too, so with many of them nothing fits together.
    if len(seconds) < 0.9 * len(calls) or used["timed"] < used["calls"] or used["saved"]:
        return
    # How long failed requests took is not known. And fewer requests than calls can mean that
    # others belong to a function that calls this one.
    if used["failed"] or used["calls"] < len(calls):
        return
    usual, waiting = sum(seconds) / len(seconds), used["duration"] / len(seconds)
    asked = used["calls"] / len(seconds)
    if usual < MIN_CALL_SECONDS:
        return
    if waiting < usual / 2 and usual - waiting >= MIN_SECONDS:
        yield "slow_code", (
            f"A call takes {usual:.1f} s on average, but only {waiting:.1f} s of it is spent "
            "waiting for the LLM. A faster model or a shorter prompt helps little: look at the "
            "rest of the function."
        )
    # Requests at the same time usually add up to more than the function takes.
    elif asked >= 1.5 and usual * IN_TURN[0] <= waiting <= usual * IN_TURN[1]:
        yield "calls_in_turn", (
            f"A call asks the LLM {asked:.1f} times on average. These requests take {waiting:.1f} "
            f"of its {usual:.1f} s, so they seem to run one after the other. Those that do not "
            "need each other's answer can run at the same time, for example with asyncio.gather()."
        )


# Comparisons ------------------------------------------------------------------


def _about_comparison(storage: StorageManager, function_id: str) -> Iterator[tuple[str, str]]:
    """A prompt or model that did as well as the best of the newest comparison for less."""
    newest = storage.get_comparisons(1, function_id=function_id)
    if not newest or newest[0]["is_mock"] or newest[0]["case_count"] < MANY_CASES:
        return
    variants = [v for v in newest[0]["variants"] if not v["errors"] and not v["scoring_errors"]]
    if len(variants) < 2:
        return
    best = max(variants, key=lambda v: v["score"])
    others = [v for v in variants if v is not best and v["score"] >= best["score"] - SAME_SCORE]

    def in_use(variant: dict[str, Any]) -> bool:
        """The prompt in the code with the usual model: there is nothing to change."""
        return bool(variant.get("in_code")) and not variant.get("model")

    def compared(other: dict[str, Any], numbers: str) -> str:
        return (
            f"In the newest comparison ({newest[0]['case_count']} cases), \"{other['label']}\" "
            f"scores {other['score']:.2f} and \"{best['label']}\" {best['score']:.2f}, {numbers}."
        )

    # Tokens of different models have different prices, so only the cost counts here.
    priced = [v for v in others if v.get("cost") is not None]
    if priced and best.get("cost"):
        cheap = min(priced, key=lambda v: v["cost"])
        if not in_use(cheap) and cheap["cost"] <= best["cost"] * (1 - MIN_SAVING):
            yield "cheaper_variant", compared(
                cheap, f"for {format_money(cheap['cost'])} instead of {format_money(best['cost'])}"
            )
    # Old comparisons do not know whether the cache answered.
    timed = [v for v in others if v.get("cached") is False]
    if timed and best.get("cached") is False:
        fast = min(timed, key=lambda v: v["average_seconds"])
        seconds, usual = fast["average_seconds"], best["average_seconds"]
        faster = usual - seconds >= MIN_SECONDS and seconds <= usual * (1 - MIN_SAVING)
        if faster and not in_use(fast):
            yield "faster_variant", compared(fast, f"in {seconds:.1f} s instead of {usual:.1f} s")
