"""Watches the ordinary calls of decorated functions for failures, slowness, odd answers and cost.

The calls are read from the storage, where the decorators record them. So the functions can run
in any process or on any computer that uses the same database, and nothing here can slow them
down or break them.

Every function is only compared with its own past. A problem opens one alert, which stays open
until the calls are back to normal or somebody accepts them as the new normal.
"""

import json
import logging
import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Callable, Optional, Sequence

from .. import config
from .budgets import Budgets
from .diagnosis import is_empty, is_refusal
from .evidence import chance_of_share
from .storage import StorageManager, timestamp
from .values import to_text

logger = logging.getLogger(__name__)

# The newest calls are compared with those before them.
RECENT = 20
MIN_PAST = 30
PAST = 200
# This many failures in a row are a problem even without a past.
FAILURES_IN_A_ROW = 5
# Many calls are looked at, so chance has to be a very unlikely explanation.
ALERT_LIMIT = 0.0001
MIN_HITS = 3
MIN_RISE = 0.1
SLOWDOWN = 1.5
MIN_SLOWDOWN_SECONDS = 0.2
MORE_TOKENS = 1.5
MIN_MORE_TOKENS = 100
# A call can ask the LLM several times. So many of these requests are read at most.
MAX_REQUESTS = 2000
# How often the budgets for ordinary calls are looked at. That adds up a month of usage.
BUDGET_SECONDS = 30
# An answer is unusual if it is this many times longer or shorter than usual.
LENGTH_FACTOR = 4
MIN_LENGTH_DIFFERENCE = 20
# Empty answers and refusals are normal for a function that often gives them.
NORMAL_SHARE = 0.05

_COLUMNS = ("id", "function_id", "timestamp", "result", "execution_time", "success")
_MAX_ROWS = 10_000

# Kind of alert -> what is counted.
SHARES = {
    "failures": "failed",
    "empty_answers": "empty",
    "refusals": "refusal",
    "longer_answers": "longer",
    "shorter_answers": "shorter",
}
KINDS = (*SHARES, "slower")
# Judged by what the LLM calls inside each call add up to. They are recorded on their own.
TOKENS = "more_tokens"
_TITLES = {
    "failures": "fails more often than before",
    "empty_answers": "returns more empty answers than before",
    "refusals": "gets more refusals from the model than before",
    "longer_answers": "gives much longer answers than usual",
    "shorter_answers": "gives much shorter answers than usual",
    "slower": "became slower",
    TOKENS: "uses more tokens than before",
}
_TITLES_OVER = {
    "failures": "fails unusually often",
    "empty_answers": "returns unusually many empty answers",
    "refusals": "gets unusually many refusals",
    "longer_answers": "gives unusually long answers",
    "shorter_answers": "gives unusually short answers",
    "slower": "is slower than usual",
    TOKENS: "uses more tokens than usual",
}


@dataclass(frozen=True)
class Call:
    """What the monitoring keeps of a call. Neither arguments nor answers."""

    id: int
    function_id: str
    timestamp: str
    seconds: float
    outcome: Optional[str]  # "failed", "empty", "refusal" or None
    length: int
    error: Optional[str] = None  # only its type


@dataclass(frozen=True)
class Spending:
    """The tokens of all LLM calls inside one call, input and output together."""

    id: int  # of the newest of these LLM calls
    tokens: int


def read_call(row: dict[str, Any]) -> Call:
    try:
        result = json.loads(row["result"])
    except (TypeError, ValueError):
        result = row["result"]
    text, outcome, error = to_text(result) or "", None, None
    if not row["success"]:
        outcome = "failed"
        name = re.match(r"[A-Za-z_][\w.]*", text)
        error = name.group() if name else "error"
    elif is_empty(result):
        outcome = "empty"
    elif is_refusal(text):
        outcome = "refusal"
    return Call(
        row["id"], row["function_id"], row["timestamp"], row["execution_time"] or 0.0, outcome,
        len(text), error,
    )  # fmt: skip


def _quantile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.floor(share * len(ordered)))]


def usual_length(calls: Sequence[Call]) -> Optional[tuple[float, float]]:
    """Between which lengths answers usually are, or None if there are too few to say."""
    lengths = [call.length for call in calls if call.outcome is None]
    if len(lengths) < MIN_PAST:
        return None
    logs = [math.log(n) for n in lengths]
    middle = median(logs)
    spread = median(abs(n - middle) for n in logs) * 1.4826
    width = max(math.log(LENGTH_FACTOR), 5 * spread)
    typical = median(lengths)
    # The quantiles cover functions with two kinds of answers, one of them rare.
    low = min(math.exp(middle - width), typical - MIN_LENGTH_DIFFERENCE,
              _quantile(lengths, 0.05) / 1.5)  # fmt: skip
    high = max(math.exp(middle + width), typical + MIN_LENGTH_DIFFERENCE,
               _quantile(lengths, 0.95) * 1.5)  # fmt: skip
    return low, high


def _is(call: Call, what: str, lengths: Optional[Sequence[float]]) -> bool:
    if what not in ("longer", "shorter"):
        return call.outcome == what
    if lengths is None or call.outcome is not None:
        return False
    return call.length > lengths[1] if what == "longer" else call.length < lengths[0]


def unusual(call: Call, past: Sequence[Call]) -> Optional[str]:
    """Why a call stands out from those before it. None also if there are too few to say."""
    if call.outcome == "failed":
        return "failed"
    if len(past) < MIN_PAST:
        return None
    if call.outcome is not None:
        share = sum(p.outcome == call.outcome for p in past) / len(past)
        return call.outcome if share < NORMAL_SHARE else None
    lengths = usual_length(past)
    return next((what for what in ("longer", "shorter") if _is(call, what, lengths)), None)


def describe_call(call: Call, past: Sequence[Call]) -> dict[str, Any]:
    return {
        "id": call.id,
        "function_id": call.function_id,
        "timestamp": call.timestamp,
        "seconds": call.seconds,
        "success": call.outcome != "failed",
        "error": call.error,
        "unusual": unusual(call, past),
    }


# Problems -------------------------------------------------------------------


def _failing_in_a_row(calls: Sequence[Call]) -> bool:
    """Whether the newest calls all failed, more of them than chance explains."""
    row = next((i for i, c in enumerate(calls) if c.outcome != "failed"), len(calls))
    before = calls[row:]
    share = 0.0
    if len(before) >= FAILURES_IN_A_ROW:
        share = min(0.5, sum(c.outcome == "failed" for c in before) / len(before))
    needed = math.ceil(math.log(ALERT_LIMIT) / math.log(share)) if share else 0
    return row >= max(FAILURES_IN_A_ROW, needed)


def _seconds(calls: Sequence[Call]) -> list[float]:
    return [call.seconds for call in calls if call.outcome != "failed"]


def find_problem(
    kind: str, calls: Sequence[Call], in_a_row: bool = True
) -> Optional[dict[str, Any]]:
    """What is wrong with the newest calls compared with those before. ``calls``: newest first.

    ``value`` is what was measured, ``reference`` what is usual, and ``limit`` lies in the middle:
    the problem is over when the value falls below it. ``in_a_row``: whether a few failures in a
    row are enough, also without a past.
    """
    recent, past = calls[:RECENT], calls[RECENT : RECENT + PAST]
    enough = len(recent) == RECENT and len(past) >= MIN_PAST
    if kind == "slower":
        now, before = _seconds(recent), _seconds(past)
        if not enough or len(now) < RECENT / 2 or len(before) < MIN_PAST:
            return None
        if not _is_rise(now, before, SLOWDOWN, MIN_SLOWDOWN_SECONDS):
            return None
        return _problem(median(now), median(before), recent, past)

    what, lengths = SHARES[kind], usual_length(past)
    hits = sum(_is(call, what, lengths) for call in recent)
    other_hits = sum(_is(call, what, lengths) for call in past)
    value = hits / len(recent) if recent else 0.0
    reference = other_hits / len(past) if past else 0.0
    rising = (
        enough
        and hits >= MIN_HITS
        and value - reference >= MIN_RISE
        and chance_of_share(hits, len(recent), other_hits, len(past)) <= ALERT_LIMIT
    )
    if not rising and not (kind == "failures" and in_a_row and _failing_in_a_row(calls)):
        return None
    problem = _problem(value, min(reference, value), recent, past)
    if lengths and what in ("longer", "shorter"):
        problem["lengths"] = list(lengths)
    if kind == "failures":
        errors = Counter(call.error for call in recent if call.error)
        problem["error"] = errors.most_common(1)[0][0]
    return problem


def _is_rise(
    now: Sequence[float], before: Sequence[float], factor: float, least: float
) -> bool:
    """Whether the usual value rose: by ``factor`` and ``least``, and not by chance."""
    value, reference = median(now), median(before)
    # At least half of the calls have to be higher than nine of ten were before.
    high = _quantile(before, 0.9)
    chance = chance_of_share(
        sum(v > high for v in now), len(now), sum(v > high for v in before), len(before)
    )
    return (
        value > high
        and chance <= ALERT_LIMIT
        and value >= factor * reference
        and value - reference >= least
    )


def find_token_problem(spent: Sequence[Spending]) -> Optional[dict[str, Any]]:
    """Like :func:`find_problem`, for the tokens of each call. ``spent``: newest first."""
    recent, past = spent[:RECENT], spent[RECENT : RECENT + PAST]
    if len(recent) < RECENT or len(past) < MIN_PAST:
        return None
    now, before = ([entry.tokens for entry in part] for part in (recent, past))
    if not _is_rise(now, before, MORE_TOKENS, MIN_MORE_TOKENS):
        return None
    return _problem(median(now), median(before), recent, past)


def _problem(value: float, reference: float, recent: Sequence, past: Sequence) -> dict[str, Any]:
    return {
        "value": value,
        "reference": reference,
        "limit": (value + reference) / 2,
        "recent_calls": len(recent),
        "past_calls": len(past),
    }


def _is_over(kind: str, problem: dict[str, Any], calls: Sequence[Any]) -> bool:
    """Whether the newest calls are back to normal, by the numbers when the alert was opened.

    Not by today's past: that fills up with the problem, which would then look normal.
    """
    recent = calls[:RECENT]
    if kind == TOKENS:
        return bool(recent) and median(entry.tokens for entry in recent) <= problem["limit"]
    if kind == "slower":
        now = _seconds(recent)
        return len(now) >= RECENT / 2 and median(now) <= problem["limit"]
    hits = sum(_is(call, SHARES[kind], problem.get("lengths")) for call in recent)
    return bool(recent) and hits / len(recent) <= problem["limit"]


def _message(function_id: str, kind: str, problem: dict[str, Any]) -> str:
    recent, past = problem["recent_calls"], problem["past_calls"]
    if kind == "slower":
        numbers = (
            f"half of the last {recent} calls took {problem['value']:.1f} s or more, "
            f"{problem['reference']:.1f} s in the {past} before"
        )
    elif kind == TOKENS:
        numbers = (
            f"half of the last {recent} calls with an LLM used {problem['value']:,.0f} tokens "
            f"or more, {problem['reference']:,.0f} in the {past} before"
        )
    else:
        numbers = f"{round(problem['value'] * recent)} of the last {recent} calls"
        numbers += f", {problem['reference']:.0%} of the {past} before" if past else ""
    text = f"{function_id} {_TITLES[kind]}: {numbers}."
    # Only the type of the error: its text can hold what must not leave this system.
    return f"{text} Most frequent error: {problem['error']}." if problem.get("error") else text


class Monitor:
    """Judges the recorded calls and keeps the alerts."""

    def __init__(
        self, storage: StorageManager, send: Callable[[str, str, dict[str, Any]], None]
    ):
        self._storage = storage
        self._send = send

    def calls(self, function_id: str) -> list[Call]:
        """The function's newest calls, as many as are needed to judge it."""
        rows = self._storage.get_calls(function_id, RECENT + PAST, _COLUMNS)
        return [read_call(row) for row in rows]

    def _spent(self, function_id: str) -> list[Spending]:
        """The tokens of its newest calls that asked an LLM and know what that used."""
        rows = self._storage.get_call_tokens(function_id, MAX_REQUESTS)
        by_call: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            if row["call_id"]:
                by_call.setdefault(row["call_id"], []).append(row)
        if len(rows) == MAX_REQUESTS and rows[-1]["call_id"]:
            del by_call[rows[-1]["call_id"]]  # The rest of it may be missing.
        spent = [
            Spending(some[0]["id"], sum(r["input_tokens"] + r["output_tokens"] for r in some))
            for some in by_call.values()
            if not any(r["unknown"] for r in some)
        ]
        return spent[: RECENT + PAST]

    def check(self, function_id: str, calls: Optional[Sequence[Call]] = None):
        """Open and close the function's alerts. ``calls`` come newest first."""
        calls = self.calls(function_id) if calls is None else calls
        if not calls:
            return
        alerts = self._storage.get_alerts(function_id=function_id)
        still_open = {a["kind"]: a for a in alerts if a["status"] == "open"}
        for kind in (*KINDS, TOKENS):
            judged: Sequence[Any] = self._spent(function_id) if kind == TOKENS else calls
            if not judged:
                continue
            alert = still_open.get(kind)
            if alert:
                if _is_over(kind, alert["data"], judged) and self._storage.close_alert(
                    alert, "resolved", judged[0].id
                ):
                    text = f"Back to normal: {function_id} no longer {_TITLES_OVER[kind]}."
                    self._tell("alert.resolved", function_id, kind, text, alert["data"])
                continue
            # What somebody accepted is no longer compared with the time before.
            accepted = [a["last_call"] for a in alerts
                        if a["kind"] == kind and a["status"] == "accepted"]  # fmt: skip
            since = max(accepted, default=0)
            judged = [entry for entry in judged if entry.id > since]
            if kind == TOKENS:
                problem = find_token_problem(judged)
            else:
                problem = find_problem(kind, judged, in_a_row=not accepted)
            if problem:
                message = _message(function_id, kind, problem)
                if self._storage.open_alert(function_id, kind, message, problem):
                    self._tell("alert.opened", function_id, kind, message, problem)

    def _tell(self, event: str, function_id: str, kind: str, text: str, problem: dict[str, Any]):
        numbers = {name: problem[name] for name in ("value", "reference")}
        self._send(event, text, {"function_id": function_id, "kind": kind, **numbers})

    def accept(self, alert_id: int, username: Optional[str] = None) -> bool:
        """Take the present state as the new normal. False if there is no such open alert."""
        found = self._storage.get_alerts(id=alert_id, status="open")
        if not found:
            return False
        name = found[0]["function_id"]
        if found[0]["kind"] == TOKENS:
            newest = self._storage.get_call_tokens(name, 1)
        else:
            newest = self._storage.get_calls(name, 1, ("id",))
        last = newest[0]["id"] if newest else 0
        return self._storage.close_alert(found[0], "accepted", last, username)

    # For people ------------------------------------------------------------

    def overview(self, minutes: int = 60, function_id: Optional[str] = None) -> dict[str, Any]:
        """The calls of the last ``minutes``: per function, over time, and the newest ones."""
        now = datetime.now(timezone.utc)
        since = timestamp(timedelta(minutes=minutes))
        columns = tuple(name for name in _COLUMNS if name != "result")
        rows = self._storage.get_calls(function_id, _MAX_ROWS, columns)
        shown = [row for row in rows if row["timestamp"] >= since]
        alerts = self._storage.get_alerts(function_id=function_id, status="open")

        by_function: dict[str, list] = {a["function_id"]: [] for a in alerts}
        for row in shown:
            by_function.setdefault(row["function_id"], []).append(row)
        functions, newest = [], []
        for name, calls in sorted(by_function.items()):
            known = self.calls(name)
            described = [
                describe_call(call, known[index + 1 : index + 1 + PAST])
                for index, call in enumerate(known[:RECENT])
                if call.timestamp >= since
            ]
            newest += described
            functions.append(
                {
                    "function_id": name,
                    **_figures(calls),
                    "unusual": sum(
                        d["unusual"] not in (None, "failed") for d in described
                    ),
                    "last_call": known[0].timestamp if known else None,
                    # How many more calls it takes until the function is compared with its past.
                    "calls_missing": max(0, RECENT + MIN_PAST - len(known)),
                    "alerts": sum(a["function_id"] == name for a in alerts),
                }
            )
        return {
            "minutes": minutes,
            "total": _figures(shown),
            # True: there were more calls, and the oldest are not in the numbers.
            "truncated": len(rows) == _MAX_ROWS and len(shown) == _MAX_ROWS,
            "functions": functions,
            "timeline": _timeline(shown, now, minutes),
            "recent_calls": sorted(newest, key=lambda call: -call["id"])[:50],
            "alerts": alerts,
            "limits": {
                "recent": RECENT, "past": MIN_PAST, "failures_in_a_row": FAILURES_IN_A_ROW,
            },
        }  # fmt: skip


def _figures(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    seconds = [row["execution_time"] or 0.0 for row in rows if row["success"]]
    return {
        "calls": len(rows),
        "failures": sum(not row["success"] for row in rows),
        "median_seconds": median(seconds) if seconds else None,
        "slow_seconds": _quantile(seconds, 0.95) if seconds else None,
    }


def _timeline(rows: Sequence[dict[str, Any]], now: datetime, minutes: int, parts: int = 30):
    """The figures of equal parts of the time, oldest first. Parts without calls are left out."""
    seconds = max(1, minutes * 60 / parts)
    by_part: dict[int, list] = {}
    for row in rows:
        when = datetime.strptime(row["timestamp"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        part = max(0, int((now - when).total_seconds() / seconds))
        by_part.setdefault(min(part, parts - 1), []).append(row)
    return [
        {
            "start": (now - timedelta(seconds=(part + 1) * seconds)).strftime("%Y-%m-%d %H:%M:%S"),
            **_figures(found),
        }
        for part, found in sorted(by_part.items(), reverse=True)
    ]


# Watching -------------------------------------------------------------------


class CallWatcher:
    """Looks for new calls in the background, reports them and has them judged."""

    # How far back to look for calls that were saved late. More at once are not shown one by one.
    WINDOW = 500

    def __init__(
        self, storage: StorageManager, monitor: Monitor, budgets: Optional[Budgets] = None
    ):
        self._storage = storage
        self._monitor = monitor
        self._budgets = budgets
        self._budgets_checked = -math.inf
        self._listeners: list[Callable[[list[dict[str, Any]], bool], None]] = []
        self._seen: Optional[set[int]] = None
        self._history: dict[str, list[Call]] = {}
        self._lock = threading.Lock()
        self._users = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._broken = False

    def add_listener(self, listener: Callable[[list[dict[str, Any]], bool], None]):
        """Call ``listener(calls, missed)`` for new calls, oldest first.

        ``missed``: there were too many to report all of them.
        """
        self._listeners.append(listener)
        return listener

    def remove_listener(self, listener: Callable[[list[dict[str, Any]], bool], None]):
        """Stop calling a listener that was added."""
        self._listeners.remove(listener)

    def start(self):
        """Start watching. Several servers in one process share one thread."""
        if not config.monitor_seconds():
            return
        with self._lock:
            self._users += 1
            if self._users > 1:
                return
            self._stop = threading.Event()
            self._seen, self._history = None, {}
            self._thread = threading.Thread(
                target=self._watch, args=(self._stop,), name="autopromptix-monitor", daemon=True
            )
            self._thread.start()

    def stop(self):
        with self._lock:
            if not self._users:
                return
            self._users -= 1
            if self._users:
                return
            self._stop.set()
            thread, self._thread = self._thread, None
        thread.join(timeout=5)

    def _watch(self, stop: threading.Event):
        while True:
            self.poll()
            if stop.wait(config.monitor_seconds() or 1):
                return

    def poll(self) -> int:
        """Look once and return the number of new calls. The first time only marks the place."""
        try:
            count = self._poll()
            if self._budgets and time.monotonic() - self._budgets_checked >= BUDGET_SECONDS:
                self._budgets_checked = time.monotonic()
                self._budgets.check_calls()
            self._broken = False
            return count
        except Exception as error:
            if not self._broken:  # Not again every two seconds.
                logger.warning("The calls cannot be watched at the moment: %s", error)
            self._broken = True
            return 0

    def _poll(self) -> int:
        ids = [row["id"] for row in self._storage.get_calls(None, self.WINDOW, ("id",))]
        if self._seen is None:
            self._seen = set(ids)
            return 0
        new = set(ids) - self._seen
        if not new:
            return 0
        missed = len(new) == self.WINDOW
        if missed:
            self._history.clear()
        # A few more rows, because calls can have been added since the look at the ids.
        oldest = max(index for index, number in enumerate(ids) if number in new)
        rows = self._storage.get_calls(None, oldest + 51, _COLUMNS)
        calls = sorted((read_call(r) for r in rows if r["id"] in new), key=lambda c: c.id)
        self._seen = (set(ids) - new) | {call.id for call in calls}

        described = []
        for name in dict.fromkeys(call.function_id for call in calls):
            added = [call for call in calls if call.function_id == name]
            known = self._history.get(name)
            if known is None:
                known = [c for c in self._monitor.calls(name) if c.id not in new]
            merged = sorted({c.id: c for c in (*known, *added)}.values(), key=lambda c: -c.id)
            self._history[name] = merged[: RECENT + PAST]
            position = {call.id: index for index, call in enumerate(merged)}
            described += [
                describe_call(call, merged[position[call.id] + 1 :][:PAST]) for call in added
            ]
        described.sort(key=lambda call: call["id"])
        for listener in tuple(self._listeners):
            try:
                listener(described, missed)
            except Exception:
                logger.exception("A listener for calls failed")
        for name in dict.fromkeys(call.function_id for call in calls):
            self._monitor.check(name, self._history[name])
        return len(calls)
