"""The cost of ordinary calls: budgets that only warn, and jumps in the tokens per call."""

import random
from collections import deque

import pytest

from autopromptix.api import create_app
from autopromptix.cli import main
from autopromptix.core import CallWatcher, Monitor, storage, usage
from autopromptix.core.monitoring import (
    PAST,
    RECENT,
    TOKENS,
    Spending,
    _is_over,
    find_token_problem,
)


@pytest.fixture
def sent():
    return []


@pytest.fixture
def monitor(sent):
    return Monitor(storage, lambda event, text, data: sent.append((event, text, data)))


@pytest.fixture
def warnings():
    found = []
    usage.budgets.add_alert_callback(lambda *alert: found.append(alert))
    yield found
    usage.budgets._callbacks.pop()


def spend(tokens, count=1, name="app.f", purpose="call", **values):
    for _ in range(count):
        storage.add_usage({
            "function_id": name, "model": "m", "purpose": purpose, "status": "ok", "calls": 1,
            "unknown": 0, "input_tokens": tokens - 10, "output_tokens": 10, **values,
        })  # fmt: skip


def call(count=1, name="app.f"):
    for _ in range(count):
        storage.log_execution(name, (), {}, "fine", 1.0, True)


def open_kinds():
    return {alert["kind"] for alert in storage.get_alerts(status="open")}


# Budgets ----------------------------------------------------------------------


def test_a_budget_for_calls_counts_only_those():
    usage.budgets.add(1000, period="day", covers="calls")
    usage.budgets.add(1000, period="day")
    usage.budgets.add(1000, period="day", covers="calls", function_id="app.g")
    spend(300)
    spend(500, purpose="judge")
    spend(400, status="cached")
    found = usage.budgets.status()
    assert [(b["covers"], b["spent"]) for b in found] == [
        ("calls", 300), ("tests", 500), ("calls", 0),
    ]  # fmt: skip
    assert found[0]["description"] == "1,000 tokens per day for ordinary calls of all functions"
    assert found[2]["description"] == "1,000 tokens per day for ordinary calls of app.g"
    assert [b["id"] for b in usage.budgets.status_of_calls("app.f")] == [found[0]["id"]]


def test_it_warns_once_and_stops_neither_calls_nor_tests(monitor, warnings):
    usage.budgets.add(1000, period="day", covers="calls")
    watcher = CallWatcher(storage, monitor, usage.budgets)
    spend(850)
    watcher.poll()
    [(event, text, data)] = warnings
    assert (event, data["covers"], data["spent"]) == ("budget.warning", "calls", 850)
    spend(850)
    watcher.poll()  # Too soon: adding up a month every two seconds would be a waste.
    assert len(warnings) == 1
    watcher._budgets_checked = 0
    watcher.poll()
    watcher._budgets_checked = 0
    watcher.poll()
    assert [event for event, *_ in warnings] == ["budget.warning", "budget.exceeded"]
    assert warnings[1][1].endswith("The calls go on.")
    usage.budgets.check("app.f", [], "m")  # Would raise if a test had to stop.


def test_a_budget_in_money_says_when_a_price_is_missing():
    usage.budgets.add(1, unit="cost", period="month", covers="calls")
    spend(1_000_010)
    [budget] = usage.budgets.status()
    assert (budget["spent"], budget["unknown"], budget["state"]) == (0, True, "ok")
    usage.set_price("m", 2, 2)
    [budget] = usage.budgets.status()
    assert (budget["unknown"], budget["state"]) == (False, "exceeded")


def test_ordinary_calls_have_no_run():
    with pytest.raises(ValueError, match="not for a run"):
        usage.budgets.add(10, covers="calls")
    with pytest.raises(ValueError, match="covers"):
        usage.budgets.add(10, period="day", covers="everything")


def test_budgets_from_before_are_for_testing():
    old = usage.budgets.add(100, period="day")
    storage.update_budget(old["id"], {}, {"covers": None})
    spend(500)
    spend(60, purpose="judge")
    [budget] = usage.budgets.status()
    assert (budget["covers"], budget["spent"]) == ("tests", 60)
    assert usage.budgets.change(old["id"], amount=200)["covers"] == "tests"


def test_command_line(capsys):
    assert main(["budget", "add", "100", "--per", "day", "--for", "calls"]) == 0
    assert main(["monitor"]) == 0
    spend(150)
    capsys.readouterr()
    assert main(["monitor"]) == 1
    assert "used: 150 tokens  EXCEEDED" in capsys.readouterr().out
    # This command asks whether tests may go on. They may.
    assert main(["budget", "check"]) == 0


def test_api():
    client = create_app({"TESTING": True}).test_client()
    data = {"amount": 100, "period": "day", "covers": "calls"}
    assert client.post("/api/budgets", json=data).get_json()["covers"] == "calls"
    assert client.post("/api/budgets", json={**data, "period": "run"}).status_code == 400
    client.post("/api/budgets", json={"amount": 5, "period": "day"})
    spend(90)
    [budget] = client.get("/api/monitoring").get_json()["budgets"]
    assert (budget["spent"], budget["state"]) == (90, "warning")


# More tokens than before --------------------------------------------------------


def test_a_jump_opens_one_alert_that_closes_again(monitor, sent):
    spend(1000, 40)
    call(3)
    monitor.check("app.f")
    spend(5000, 8, purpose="judge")  # Tests are no ordinary calls.
    spend(5000, 8, name="app.g")
    monitor.check("app.f")
    assert not sent
    spend(3000, 20)
    monitor.check("app.f")
    monitor.check("app.f")
    [(event, text, data)] = sent
    assert (event, data["kind"]) == ("alert.opened", TOKENS)
    assert "used 3,000 tokens or more, 1,000 in the" in text
    spend(1000, 20)
    monitor.check("app.f")
    assert [event for event, *_ in sent] == ["alert.opened", "alert.resolved"]


def test_an_accepted_jump_is_the_new_normal(monitor):
    # The ids of LLM calls and of function calls differ. Here there are far more LLM calls.
    call(1)
    spend(1000, 60)
    spend(3000, 20)
    monitor.check("app.f")
    [alert] = storage.get_alerts(status="open")
    assert monitor.accept(alert["id"], "ann")
    spend(3000, 60)
    monitor.check("app.f")
    assert open_kinds() == set()
    spend(9000, 20)
    monitor.check("app.f")
    assert open_kinds() == {TOKENS}


def test_small_and_unknown_amounts_are_no_problem(monitor):
    call(1)
    spend(20, 60)
    spend(80, 20)  # Four times as much, but next to nothing.
    monitor.check("app.f")
    spend(9000, 20, unknown=1)
    monitor.check("app.f")
    assert open_kinds() == set()


@pytest.mark.parametrize("spread", [0.1, 0.5, 1.0])
def test_steady_functions_raise_no_alarm(spread):
    chance = random.Random(11)
    calls, problem, opened = deque(maxlen=RECENT + PAST), None, 0
    for number in range(4000):
        calls.appendleft(Spending(number, int(chance.lognormvariate(7, spread)) + 1))
        if number % 4:
            continue
        if problem:
            problem = None if _is_over(TOKENS, problem, list(calls)) else problem
        elif problem := find_token_problem(list(calls)):
            opened += 1
    assert opened == 0
