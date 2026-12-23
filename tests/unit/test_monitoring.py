import json
import logging
import random
import threading
from collections import Counter, deque
from datetime import timedelta

import pytest

from autopromptix.core import CallWatcher, Monitor, storage
from autopromptix.core import test as register
from autopromptix.core.monitoring import (
    KINDS,
    MIN_PAST,
    PAST,
    RECENT,
    Call,
    _is_over,
    find_problem,
    read_call,
    unusual,
)
from autopromptix.core.storage import timestamp


@pytest.fixture
def sent():
    return []


@pytest.fixture
def monitor(sent):
    return Monitor(storage, lambda event, text, data: sent.append((event, text, data)))


def log(result="a usual answer", count=1, seconds=1.0, success=True, name="app.f"):
    for _ in range(count):
        storage.log_execution(name, ("secret",), {}, result, seconds, success)


def fail(count=1, error="TimeoutError('key=abc')", name="app.f"):
    log(error, count, success=False, name=name)


def kinds(function_id="app.f", status="open"):
    return {a["kind"] for a in storage.get_alerts(function_id=function_id, status=status)}


# Alerts -----------------------------------------------------------------------


def test_one_alert_per_problem_and_a_message_when_it_is_over(monitor, sent):
    log(count=40)
    monitor.check("app.f")
    assert sent == []
    for _ in range(8):  # The problem goes on: still one alert.
        fail()
        monitor.check("app.f")
    [(event, text, data)] = sent
    assert (event, data["function_id"], data["kind"]) == ("alert.opened", "app.f", "failures")
    assert "TimeoutError" in text and "abc" not in text and "secret" not in str(sent)

    log(count=25)
    monitor.check("app.f")
    monitor.check("app.f")
    assert [event for event, _, _ in sent] == ["alert.opened", "alert.resolved"]
    [alert] = storage.get_alerts()
    assert (alert["status"], alert["data"]["error"]) == ("resolved", "TimeoutError")
    # The same problem can come back later.
    fail(20)
    monitor.check("app.f")
    assert len(sent) == 3


def test_failures_in_a_row_need_no_past(monitor):
    fail(4)
    monitor.check("app.f")
    assert kinds() == set()
    fail()
    monitor.check("app.f")
    assert kinds() == {"failures"}


@pytest.mark.parametrize(
    "normal, odd, kind",
    [
        ("a usual answer", "", "empty_answers"),
        ("a usual answer", None, "empty_answers"),
        ("a usual answer", "I'm sorry, but I can't help with that.", "refusals"),
        ("a usual answer", "long " * 50, "longer_answers"),
        ("a longer answer, as always. " * 5, "ok", "shorter_answers"),
    ],
)
def test_unusual_answers(monitor, normal, odd, kind):
    log(normal, 100)
    log(odd, 2)
    monitor.check("app.f")
    assert kinds() == set()  # Two of them are noticed, but no reason for an alert.
    calls = monitor.calls("app.f")
    assert unusual(calls[0], calls[2:]) in ("empty", "refusal", "longer", "shorter")
    assert unusual(calls[5], calls[6:]) is None
    log(odd, 8)
    monitor.check("app.f")
    assert kinds() == {kind}


def test_slower_than_before(monitor):
    log(count=100, seconds=1.0)
    log(count=20, seconds=1.2)
    monitor.check("app.f")
    assert kinds() == set()  # A little slower is no problem.
    log(count=20, seconds=3.0)
    monitor.check("app.f")
    assert kinds() == {"slower"}
    # It stays open although the slow calls are the past by now.
    log(count=PAST + RECENT, seconds=3.0)
    monitor.check("app.f")
    assert kinds() == {"slower"}
    log(count=20, seconds=1.0)
    monitor.check("app.f")
    assert kinds() == set()


def test_milliseconds_do_not_matter(monitor):
    log(count=100, seconds=0.001)
    log(count=20, seconds=0.05)
    monitor.check("app.f")
    assert kinds() == set()


def test_accepting_a_new_normal(monitor, sent):
    log(count=60)
    log("long " * 50, 20)
    monitor.check("app.f")
    [alert] = storage.get_alerts()
    assert monitor.accept(alert["id"], "ann") and not monitor.accept(alert["id"])
    assert storage.get_alerts()[0]["username"] == "ann"
    for _ in range(4):
        log("long " * 50, 20)
        monitor.check("app.f")
    assert kinds() == set() and len(sent) == 1
    log("long " * 1000, 20)
    monitor.check("app.f")
    assert kinds() == {"longer_answers"}


def test_accepted_failures_stay_quiet(monitor):
    fail(10)
    monitor.check("app.f")
    monitor.accept(storage.get_alerts()[0]["id"])
    for _ in range(10):
        fail(10)
        monitor.check("app.f")
    assert kinds() == set()


def test_only_one_server_sends_an_alert(sent):
    log(count=40)
    fail(10)
    servers = [Monitor(storage, lambda *event: sent.append(event)) for _ in range(6)]
    threads = [threading.Thread(target=m.check, args=("app.f",)) for m in servers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(sent) == len(storage.get_alerts()) == 1


# False alarms -----------------------------------------------------------------


def test_too_few_calls_are_not_judged(monitor):
    log(count=RECENT + MIN_PAST - 30, seconds=0.1)
    for answer in ("", "I'm sorry, I can't do that.", "x" * 5000):
        log(answer, 5, seconds=30)
    fail(4)
    monitor.check("app.f")
    assert storage.get_alerts() == []
    monitor.check("unknown")


def test_what_is_usual_for_a_function_is_no_problem(monitor):
    for _ in range(12):  # Returns nothing, declines and fails all the time, long and short.
        log(None, 5)
        log("I'm sorry, but I can't help with that.", 2)
        log("yes", 2)
        log("a long answer " * 40)
        fail(2)
        monitor.check("app.f")
    assert storage.get_alerts() == []
    calls = monitor.calls("app.f")
    assert {unusual(call, calls[60:]) for call in calls[:30]} == {None, "failed"}


@pytest.mark.parametrize("failing, spread", [(0, 0.3), (0.1, 0.5), (0.3, 0.8)])
def test_steady_functions_raise_no_alarm(failing, spread):
    chance = random.Random(7)
    calls, open_problems, opened = deque(maxlen=RECENT + PAST), {}, Counter()
    for number in range(4000):
        calls.appendleft(
            Call(
                number, "f", "", chance.lognormvariate(0.5, spread),
                "failed" if chance.random() < failing else None,
                int(chance.lognormvariate(5, spread)) + 1, "Error",
            )
        )  # fmt: skip
        if number % 4:
            continue
        for kind in KINDS:
            if kind in open_problems:
                if _is_over(kind, open_problems[kind], list(calls)):
                    del open_problems[kind]
            elif problem := find_problem(kind, list(calls)):
                open_problems[kind] = problem
                opened[kind] += 1
    assert not opened


# Watching ---------------------------------------------------------------------


def test_the_watcher_reports_new_calls_once(monitor, sent):
    watcher, reports = CallWatcher(storage, monitor), []
    watcher.add_listener(lambda calls, missed: 1 / 0)  # A broken listener disturbs nobody.
    watcher.add_listener(lambda calls, missed: reports.append((calls, missed)))
    log(count=50)
    assert (watcher.poll(), watcher.poll(), reports) == (0, 0, [])
    log("")
    log(name="app.g")
    assert watcher.poll() == 2 and watcher.poll() == 0
    [(calls, missed)] = reports
    assert [(c["function_id"], c["unusual"], missed) for c in calls] == [
        ("app.f", "empty", False), ("app.g", None, False),
    ]  # fmt: skip
    # Neither arguments nor answers leave the database.
    assert set(calls[0]) == {
        "id", "function_id", "timestamp", "seconds", "success", "error", "unusual",
    }  # fmt: skip
    fail(10)
    watcher.poll()
    assert [event for event, _, _ in sent] == ["alert.opened"]


def test_the_watcher_copes_with_floods_and_failures(monitor, monkeypatch, caplog):
    watcher, reports = CallWatcher(storage, monitor), []
    monkeypatch.setattr(CallWatcher, "WINDOW", 5)
    watcher.add_listener(lambda calls, missed: reports.append(missed))
    watcher.poll()
    log(count=9)
    assert watcher.poll() == 5 and reports == [True]

    def broken(*args, **kwargs):
        raise RuntimeError("database is gone")

    with monkeypatch.context() as patched, caplog.at_level(logging.WARNING):
        patched.setattr(storage, "get_calls", broken)
        assert watcher.poll() == watcher.poll() == 0
    assert caplog.text.count("database is gone") == 1
    log()
    assert watcher.poll() == 1


def test_several_servers_share_one_thread(monitor, monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_MONITOR_SECONDS", "0.01")
    watcher, found = CallWatcher(storage, monitor), threading.Event()
    watcher.add_listener(lambda calls, missed: found.set())

    def running():
        return sum(t.name == "autopromptix-monitor" for t in threading.enumerate())

    before = running()
    watcher.start()
    watcher.start()
    assert running() == before + 1
    watcher.stop()
    while watcher._seen is None:
        pass
    log()
    assert found.wait(10)
    watcher.stop()
    watcher.stop()
    assert running() == before
    monkeypatch.setenv("AUTOPROMPTIX_MONITOR_SECONDS", "0")
    watcher.start()
    assert running() == before


def test_decorated_functions_are_watched_without_noticing(monitor):
    @register()
    def shop(text):
        if text == "bad":
            raise ValueError("bad text")
        return "fine"

    watcher, reports = CallWatcher(storage, monitor), []
    watcher.add_listener(lambda calls, missed: reports.extend(calls))
    watcher.poll()
    shop("good")
    with pytest.raises(ValueError):
        shop("bad")
    watcher.poll()
    assert [(c["success"], c["error"]) for c in reports] == [(True, None), (False, "ValueError")]


# Overview ---------------------------------------------------------------------


def test_overview(monitor):
    storage.backend.insert({"test_executions": [{
        "timestamp": timestamp(timedelta(hours=3)), "function_id": "app.old",
        "result": '"x"', "execution_time": 1.0, "success": 1,
    }]})  # fmt: skip
    log(count=3, seconds=2.0)
    fail()
    found = monitor.overview(60)
    [function] = found["functions"]
    assert (function["function_id"], function["calls"], function["failures"]) == ("app.f", 4, 1)
    assert (function["median_seconds"], function["calls_missing"]) == (2.0, 46)
    assert found["total"]["calls"] == sum(part["calls"] for part in found["timeline"]) == 4
    assert [call["success"] for call in found["recent_calls"]] == [False, True, True, True]
    assert not found["truncated"]
    assert {f["function_id"] for f in monitor.overview(600)["functions"]} == {"app.f", "app.old"}
    assert monitor.overview(60, "app.old")["total"] == {
        "calls": 0, "failures": 0, "median_seconds": None, "slow_seconds": None,
    }  # fmt: skip
    fail(5)
    monitor.check("app.f")
    assert monitor.overview(60)["functions"][0]["alerts"] == 1


def test_unreadable_rows():
    row = {"id": 1, "function_id": "f", "timestamp": "", "execution_time": None}
    assert read_call({**row, "result": "no json", "success": 1}).length == 7
    assert read_call({**row, "result": None, "success": 1}).outcome == "empty"
    assert read_call({**row, "result": json.dumps("(?)"), "success": 0}).error == "error"
