"""Analysis of runs, comparison, refactoring and monitoring, over the API and the command line."""

import json

import pytest
import socketio

from autopromptix import cli
from autopromptix.api import APIServer, create_app
from autopromptix.cli import main
from autopromptix.core import ask_llm, call_watcher, monitor, storage, test_runner, use_prompt
from autopromptix.core import test as register
from autopromptix.core.runtime import run_sync


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def function_id(fake_llm):
    fake_llm(lambda prompt, text: "good" if "strict" in prompt else "It is good, I think")
    cases = [{"input": f"q{n}", "expected_output": "good", "tags": ["t"]} for n in range(6)]

    @register(test_cases=cases, scorer=lambda output, expected: float(output == expected))
    def sample(text):
        return run_sync(ask_llm(use_prompt("Please answer."), text))

    return sample._autopromptix_id


def test_analysis_of_a_run(client, function_id):
    url = f"/api/functions/{function_id}/test"
    run = client.post(url, json={"auto_improve": False, "repeat": 2}).json
    assert run["repeat"] == 2
    found = client.get(f"/api/runs/{run['run_id']}/analysis").json
    assert found["quality"]["attempts"] == 2
    assert {d["kind"] for d in found["diagnoses"]} == {"extra_text"}
    explained = client.post(f"/api/runs/{run['run_id']}/explain", json={}).json
    assert len(explained["diagnoses"]) == 6 and "fixed rules" in explained["note"]
    failures = client.get(f"/api/analytics/failures?function_id={function_id}&runs=5").json
    assert failures["failed_cases"] == 6
    assert client.get("/api/analytics/failures?runs=0").status_code == 400
    assert client.get("/api/runs/x/analysis").status_code == 404
    assert client.post("/api/runs/x/explain", json={}).status_code == 404
    for bad in ("2", True, 0):
        assert client.post(url, json={"repeat": bad}).status_code == 400
    for bad in (-0.1, 0.6, "0.2", True):
        assert client.post(url, json={"holdout": bad}).status_code == 400
    assert client.post(url, json={"auto_improve": False, "holdout": 0.2}).status_code == 200


def test_comparisons(client, function_id):
    storage.save_prompt_version(function_id, "Be strict.", "user")
    url = f"/api/functions/{function_id}/comparisons"
    result = client.post(url, json={"versions": [1]})
    assert result.status_code == 200 and result.json["scenarios"][0]["best"] == 1
    [listed] = client.get(url).json["comparisons"]
    assert "cases" not in listed
    detail = client.get(f"/api/comparisons/{listed['comparison_id']}").json
    assert len(detail["cases"]) == 6
    for bad in ({}, {"versions": "1"}, {"color": 1}, {"versions": [1], "repeat": True},
                {"versions": [1], "models": ["unknown"]}):  # fmt: skip
        assert client.post(url, json=bad).status_code == 400
    assert client.get("/api/comparisons/x").status_code == 404
    assert client.post("/api/functions/x/comparisons", json={}).status_code == 404


def test_a_missing_package_is_explained(client, function_id, monkeypatch):
    def missing(*args, **kwargs):
        raise ImportError("OpenAI support needs: pip install openai")

    monkeypatch.setattr("autopromptix.core.comparison.provider_for", missing)
    response = client.post(
        f"/api/functions/{function_id}/comparisons", json={"models": ["openai", "anthropic"]}
    )
    assert response.status_code == 501 and "pip install" in response.json["error"]


def test_refactoring(client, function_id):
    url = f"/api/functions/{function_id}/refactoring"
    assert client.get(url).json["suggestions"][0]["kind"] == "wordy"
    assert client.get(f"{url}?version=7").status_code == 400
    result = client.post(url, json={"use_llm": False}).json
    assert (result["prompt"], result["changed"]) == ("Answer.", True)
    assert client.get(f"{url}?version={result['saved_version']}").json["suggestions"] == []
    assert client.post(url, json={"version": "1"}).status_code == 400
    assert client.get("/api/functions/x/refactoring").status_code == 404


def problem(name="app.f"):
    for number in range(8):
        storage.log_execution(name, (), {}, "TimeoutError('x')", 0.5, False)
    monitor.check(name)


def test_monitoring_and_alerts(client):
    problem()
    found = client.get("/api/monitoring?minutes=5").json
    assert found["total"]["failures"] == 8 and found["alerts"][0]["kind"] == "failures"
    assert client.get("/api/monitoring?function_id=other").json["alerts"] == []
    assert client.get("/api/monitoring?minutes=0").status_code == 400
    url = f"/api/monitoring/alerts/{found['alerts'][0]['id']}/accept"
    assert client.post(url, json={}).status_code == 200
    assert client.post(url, json={}).status_code == 404
    assert client.get("/api/monitoring/alerts").json["alerts"][0]["status"] == "accepted"
    assert "alert.accepted" in str(client.get("/api/activity").json)


def test_live_calls_reach_those_who_asked(monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_MONITOR_SECONDS", "0.05")
    storage.log_execution("app.f", (), {}, "earlier", 0.5, True)
    server = APIServer(port=0)
    server.start()
    watching, other = socketio.SimpleClient(), socketio.SimpleClient()
    try:
        for dashboard in (watching, other):
            dashboard.connect(f"http://127.0.0.1:{server.port}", wait_timeout=10)
            assert dashboard.receive(timeout=10)[0] == "connected"
        assert watching.call("watch_calls", timeout=10) is None
        while call_watcher._seen is None:
            pass
        problem()
        seen, names = 0, []
        while seen < 8 or "event" not in names:
            name, message = watching.receive(timeout=10)
            names.append(name)
            seen += len(message.get("calls", []))
        assert seen == 8
        # The alert was opened by this process already, so the server must not send it again.
        assert other.receive(timeout=10)[0] == "event"
        with pytest.raises(socketio.exceptions.TimeoutError):
            other.receive(timeout=0.5)
    finally:
        for dashboard in (watching, other):
            dashboard.disconnect()
        server.stop()


# Command line -----------------------------------------------------------------


@pytest.fixture
def run(capsys):
    def run(*arguments):
        code = main(list(arguments))
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    return run


@pytest.fixture
def app(tmp_path):
    path = tmp_path / "watched_app.py"
    path.write_text(
        "import autopromptix\nfrom autopromptix import use_prompt\n\n"
        "@autopromptix.test(test_cases=[(f'q{n}', 'good') for n in range(5)], repeat=2)\n"
        "def answer(text):\n"
        "    return 'good' if 'strict' in use_prompt('Please answer.') else 'bad'\n\n"
        "@autopromptix.test(test_cases=[('a', 'a')])\n"
        "def other(text):\n    return text\n"
    )
    yield str(path)
    import sys

    sys.modules.pop("watched_app", None)


def test_test_command_explains_failures(run, app):
    code, text = run("test", app, "--function", "answer", "--repeat", "3")
    assert code == 1 and "Wrong content. Explain" in text
    assert "How far to trust the score: medium" in text
    run_id = storage.get_latest_run("watched_app.answer")["run_id"]
    assert "Wrong content" in run("failures", "--run", run_id)[1]
    assert "Set an API key" in run("failures", "--run", run_id, "--llm")[1]
    assert "do not clearly concentrate" in run("failures")[1]
    assert run("failures", "--llm")[0] == run("failures", "--run", "x")[0] == 2


def test_failures_command_names_concentrations(run):
    @register(
        test_cases=[{"input": str(n), "expected_output": "x" if n < 5 else str(n),
                     "tags": ["odd" if n < 5 else "even"]} for n in range(10)]
    )  # fmt: skip
    def sample(text):
        return text

    test_runner.run(sample._autopromptix_id)
    assert 'WARNING  5 of 5 cases with the tag "odd" fail' in run("failures")[1]


def test_compare_and_refactor_commands(run, app):
    storage.save_prompt_version("watched_app.answer", "Be strict.", "user")
    arguments = ("compare", app, "--function", "answer", "--prompts", "1")
    code, text = run(*arguments)
    assert code == 0 and "[2] Version 1: score 1.00" in text and "[2] leads\n" in text


def test_compare_as_json(run, app):
    storage.save_prompt_version("watched_app.answer", "Answer!", "user")
    code, text = run("compare", app, "--function", "answer", "--prompts", "1", "--json")
    assert code == 0 and json.loads(text)["scenarios"][0]["best"] is None


def test_refactor_command(run, app):
    code, text = run("refactor", app, "--function", "answer")
    assert code == 0 and "fewer words" in text and "--test" in text


def test_refactor_command_measures(run, app):
    code, text = run("refactor", app, "--function", "answer", "--test")
    assert code == 0 and "ADOPTED" in text and "2 words became 1" in text


def test_one_function_has_to_be_named(run, app):
    code, text = run("refactor", app)
    assert code == 2 and "watched_app.other" in text


def test_monitor_command(run, monkeypatch):
    code, text = run("monitor")
    assert code == 0 and "No calls" in text
    problem()
    code, text = run("monitor", "--function", "app.f")
    assert code == 1 and "8 failed" in text and "42 more calls needed" in text and "ALERT" in text

    monkeypatch.setattr(call_watcher, "_seen", None)
    monkeypatch.setattr(call_watcher, "_history", {})
    monkeypatch.setattr(call_watcher, "_listeners", [])
    rounds = []

    def wait(seconds):
        rounds.append(seconds)
        if len(rounds) == 1:
            problem("app.g")  # This opens the alert.
            storage.close_alert(storage.get_alerts(function_id="app.g")[0], "resolved")
            storage.log_execution("app.g", (), {}, "TimeoutError('x')", 0.5, False)
        else:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_wait", wait)
    code, text = run("monitor", "--watch")
    assert code == 0 and text.count("app.g  0.50 s  TimeoutError") == 9
    assert "ALERT  app.g fails more often" in text
