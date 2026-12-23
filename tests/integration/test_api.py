import time

import pytest
import requests
import socketio

from autopromptix.api import APIServer, DashboardServer, create_app
from autopromptix.api import server as server_module
from autopromptix.core import storage, use_prompt
from autopromptix.core import test as register


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def function_id():
    @register(test_cases=[("q", "good")])
    def sample(text):
        """Answers."""
        return "good" if "Never guess" in use_prompt("Answer.") else "bad"

    return sample._autopromptix_id


def test_index_and_health(client):
    assert "GET /api/stats" in client.get("/").json["endpoints"]
    assert client.get("/health").json["status"] == "healthy"
    assert client.get("/nope").status_code == 404


def test_functions(client, function_id):
    body = client.get("/api/functions").json
    assert body["total"] == 1
    assert body["functions"][0]["metadata"]["description"] == "Answers."
    assert body["functions"][0]["has_test_pool"] is False

    details = client.get(f"/api/functions/{function_id}").json
    assert details["registered"] and details["runs"] == []
    assert client.get("/api/functions/unknown").status_code == 404


def test_recorded_functions_are_listed_but_cannot_run(client):
    storage.log_execution("old.module.func", (), {}, 1)
    assert client.get("/api/functions/old.module.func").json["registered"] is False
    response = client.post("/api/functions/old.module.func/test", json={})
    assert response.status_code == 404
    assert "--load" in response.json["error"]


def test_running_a_test(client, function_id):
    client.post("/api/test-pools", json={"name": "sample", "test_cases": [{"input": "x"}]})
    assert client.get("/api/functions").json["functions"][0]["test_pool_info"]["total_cases"] == 1

    url = f"/api/functions/{function_id}/test"
    case = {"input": "q", "expected_output": "bad"}
    report = client.post(url, json={"auto_improve": False, "test_cases": [case]}).json
    assert report["case_count"] == 1 and report["passed"]
    report = client.post(url, json={"target_score": 0.9, "max_iterations": 5}).json
    assert report["case_count"] == 2

    assert client.get(f"/api/runs/{report['run_id']}").json["run_id"] == report["run_id"]
    assert client.get("/api/runs/unknown").status_code == 404
    assert len(client.get(f"/api/functions/{function_id}").json["runs"]) == 2
    summary = client.get("/api/analytics/summary").json
    assert summary["total_runs"] == len(summary["recent_runs"]) == 2
    assert summary["functions"][0]["total_runs"] == 2

    page = client.get("/api/results?limit=1&page=2").json
    assert len(page["results"]) == 1
    assert page["pagination"]["pages"] == page["pagination"]["total"]
    assert client.get("/api/results?function_id=other").json["results"] == []


@pytest.mark.parametrize(
    "body, message",
    [
        ({"max_iterations": True}, "wrong type"),
        ({"max_iterations": 0}, "at least 1"),
        ({"iterations": 1}, "Unknown setting"),
        ([], "JSON object"),
    ],
)
def test_invalid_test_settings(client, function_id, body, message):
    response = client.post(f"/api/functions/{function_id}/test", json=body)
    assert response.status_code == 400
    assert message in response.json["error"]


@pytest.mark.parametrize("query", ["page=0", "page=x", "limit=1000"])
def test_invalid_pagination(client, query):
    assert client.get(f"/api/results?{query}").status_code == 400


def test_only_json_is_accepted(client, function_id):
    # Other content types could be sent by any website without permission.
    response = client.post(f"/api/functions/{function_id}/test", data="{}")
    assert response.status_code == 415
    response = client.post("/api/test-pools", data="{", content_type="application/json")
    assert response.status_code == 400


def test_improve(client, function_id):
    url = f"/api/improve/{function_id}"
    assert client.post(url, json={"prompt": "Mine"}).json["original_prompt"] == "Mine"
    assert client.post(url, json={"improvement_type": "x"}).status_code == 400

    client.post(f"/api/functions/{function_id}/test", json={"auto_improve": False})
    body = client.post(url, json={}).json
    assert body["original_prompt"] == "Answer."
    assert body["changed"] and body["method"] == "rules"
    assert "potential_issues" in body["analysis"]


def test_improve_learns_from_the_last_run(client, function_id, fake_llm):
    seen = []

    def reply(system, data):
        seen.append(data)
        return '{"improved_prompt": "New"}'

    fake_llm(reply)
    client.post(f"/api/functions/{function_id}/test", json={"auto_improve": False})
    assert client.post(f"/api/improve/{function_id}", json={}).json["method"] == "llm"
    assert '"actual": "bad"' in seen[0]


def test_improve_needs_a_prompt(client):
    func = register()(lambda: 0)
    response = client.post(f"/api/improve/{func._autopromptix_id}", json={})
    assert response.status_code == 400
    assert "No prompt" in response.json["error"]


def test_pools(client):
    case = {"input": "in", "expected_output": "", "type": "edge_cases", "weight": 2}
    body = {"name": "p", "description": "d", "test_cases": [case]}
    assert client.post("/api/test-pools", json=body).status_code == 201
    assert client.post("/api/test-pools", json=body).status_code == 409
    response = client.post("/api/test-pools/p/cases", json={"input": "more"})
    assert (response.status_code, response.json["id"]) == (201, "p_002")

    pool = client.get("/api/test-pools/p").json
    assert [(c["input"], c["type"]) for c in pool["test_cases"]] == [
        ("more", "test_cases"),
        ("in", "edge_cases"),
    ]
    assert pool["test_cases"][1]["expected_output"] is None
    assert client.get("/api/test-pools").json["total"] == 1
    assert client.get("/api/stats").json["total_test_cases"] == 2

    assert client.delete("/api/test-pools/p").status_code == 200
    assert client.delete("/api/test-pools/p").status_code == 404
    assert client.get("/api/test-pools/p").status_code == 404


def test_false_and_zero_are_expected_outputs(client):
    cases = [{"input": "a", "expected_output": value} for value in (0, False, [])]
    client.post("/api/test-pools", json={"name": "p", "test_cases": cases})
    pool = client.get("/api/test-pools/p").json
    assert [case["expected_output"] for case in pool["test_cases"]] == [0, False, []]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"description": "no name"},
        {"name": "../evil"},
        {"name": "p", "test_cases": {"a": 1}},
        {"name": "p", "test_cases": ["text"]},
        {"name": "p", "test_cases": [{"input": "x", "weight": "2"}]},
        {"name": "p", "test_cases": [{"input": "x", "type": "other"}]},
    ],
)
def test_invalid_pools(client, body):
    assert client.post("/api/test-pools", json=body).status_code == 400
    assert client.get("/api/test-pools").json["total"] == 0


def test_optimization(client, fake_llm):
    assert client.get("/api/prompt-optimization/status").json["is_mock"]
    for example in client.get("/api/prompt-optimization/examples").json["examples"]:
        response = client.post("/api/prompt-optimization/optimize", json=example["data"])
        assert response.json["best_prompt"]
    assert client.post("/api/prompt-optimization/optimize", json={"a": 1}).status_code == 400

    def fail(system, data):
        if system.startswith("Choose"):
            return "{}"
        raise RuntimeError("wrong key")

    fake_llm(fail)
    response = client.post("/api/prompt-optimization/optimize", json={"user_input": "x"})
    assert response.status_code == 502
    assert "wrong key" in response.json["error"]


def test_unexpected_errors_hide_the_details(client, monkeypatch):
    def fail():
        raise RuntimeError("secret path")

    monkeypatch.setattr(storage, "get_summary", fail)
    response = client.get("/api/stats")
    assert response.status_code == 500
    assert "secret" not in response.text


def test_cors(client, monkeypatch):
    def allowed(app_client, origin):
        headers = app_client.get("/health", headers={"Origin": origin}).headers
        return headers.get("Access-Control-Allow-Origin") == origin

    assert allowed(client, "http://localhost:3000")
    assert not allowed(client, "http://evil.example")
    monkeypatch.setenv("AUTOPROMPTIX_CORS_ORIGINS", "https://a.example, https://b.example")
    assert allowed(create_app().test_client(), "https://b.example")


def test_dashboard_files(tmp_path, monkeypatch):
    client = create_app(serve_dashboard=True).test_client()
    monkeypatch.setattr(server_module, "STATIC_DIR", tmp_path)
    response = client.get("/")
    assert response.status_code == 503 and "npm run build" in response.text

    (tmp_path / "index.html").write_text("the page")
    (tmp_path / "app.js").write_text("the script")
    assert client.get("/").text == "the page"
    assert client.get("/app.js").text == "the script"
    assert client.get("/functions/some.id").text == "the page"
    assert client.get("/api/unknown").status_code == 404
    # A file of an older build: the page in its place would be kept as a script.
    assert client.get("/assets/old.js").status_code == 404


# Socket.IO, over a real connection ------------------------------------------


@pytest.fixture
def running():
    server = DashboardServer(port=0)
    server.start()
    server.start()  # Starting twice changes nothing.
    yield server
    server.stop()
    server.stop()


class Events:
    """A Socket.IO client that records what it receives."""

    def __init__(self, server, transport="websocket", **options):
        self.client = socketio.Client(reconnection=False)
        self.received = []
        self.client.on("*", lambda name, data: self.received.append((name, data)))
        self.client.connect(
            f"http://127.0.0.1:{server.port}", transports=[transport], wait_timeout=10, **options
        )

    def wait_for(self, name, count=1):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            found = [data for received, data in list(self.received) if received == name]
            if len(found) >= count:
                return found[-1]
            time.sleep(0.01)
        raise AssertionError(f"No {name} in {self.received}")


@pytest.mark.parametrize("transport", ["websocket", "polling"])
def test_streaming(running, transport):
    events = Events(running, transport)
    events.wait_for("connected")
    events.client.emit("start_optimization", {"user_input": "Write a plan", "title": "ignored"})
    events.wait_for("optimization_complete")
    last = events.wait_for("optimization_update")
    assert last["type"] == "final_results" and last["timestamp"]

    for bad in ({"user_input": ""}, "text", None):
        events.received.clear()
        events.client.emit("start_optimization", bad)
        assert events.wait_for("optimization_error")["error"]
    events.client.disconnect()


def test_stopping_and_restarting(running, fake_llm):
    def slow(system, data):
        time.sleep(0.05)
        return "{}"

    fake_llm(slow)
    events = Events(running)
    events.client.emit("stop_optimization")  # Nothing to stop yet.
    events.client.emit("start_optimization", {"user_input": "first"})
    events.wait_for("optimization_update")
    events.client.emit("start_optimization", {"user_input": "second"})  # Replaces the first.
    events.wait_for("optimization_stopped")
    events.client.emit("stop_optimization")
    events.wait_for("optimization_stopped", count=2)
    events.client.disconnect()


def test_streaming_failure(running, fake_llm):
    def fail(system, data):
        raise RuntimeError("wrong key")

    fake_llm(fail)
    events = Events(running)
    events.client.emit("start_optimization", {"user_input": "x"})
    assert "wrong key" in events.wait_for("optimization_error")["error"]
    events.client.disconnect()


def test_foreign_websites_cannot_connect(running):
    with pytest.raises(socketio.exceptions.ConnectionError):
        Events(running, "polling", headers={"Origin": "http://evil.example"})
    Events(running, "polling", headers={"Origin": "http://localhost:3000"}).client.disconnect()


def test_a_taken_port_is_an_error(running):
    with pytest.raises(OSError):
        APIServer(port=running.port).start()


def test_api_server_defaults(monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_API_PORT", "0")
    monkeypatch.setenv("AUTOPROMPTIX_DASHBOARD_PORT", "1234")
    assert DashboardServer().port == 1234
    server = APIServer()
    server.start()
    try:
        response = requests.get(f"http://{server.host}:{server.port}/health", timeout=10)
        assert response.status_code == 200
    finally:
        server.stop()


def test_unknown_host_names_are_refused(client, function_id, monkeypatch):
    def status(host, app_client=client):
        return app_client.get("/api/stats", headers={"Host": host}).status_code

    for host in ("localhost:8001", "127.0.0.1:8001", "[::1]:8001", "192.168.0.5", "LOCALHOST"):
        assert status(host) == 200, host
    for host in ("evil.example:8001", "localhost.evil.example", "127.0.0.1.evil.example", "[", ""):
        assert status(host) == 403, host

    headers = {"Host": "evil.example:8001", "Origin": "http://evil.example:8001"}
    response = client.post(f"/api/functions/{function_id}/test", json={}, headers=headers)
    assert response.status_code == 403
    assert "AUTOPROMPTIX_ALLOWED_HOSTS" in response.json["error"]
    assert storage.get_runs() == []

    monkeypatch.setenv("AUTOPROMPTIX_ALLOWED_HOSTS", "tests.example.com, other.example")
    monkeypatch.setenv("AUTOPROMPTIX_HOST", "my-computer")
    configured = create_app().test_client()
    assert status("tests.example.com", configured) == 200
    assert status("my-computer:8001", configured) == 200
    assert status("evil.example", configured) == 403
    assert status("office", create_app(host="office").test_client()) == 200
    monkeypatch.setenv("AUTOPROMPTIX_ALLOWED_HOSTS", "*")
    assert status("anything.example", create_app().test_client()) == 200


def test_unknown_host_names_cannot_open_the_socket(running):
    host = f"evil.example:{running.port}"
    with pytest.raises(socketio.exceptions.ConnectionError):
        Events(running, "polling", headers={"Host": host, "Origin": f"http://{host}"})


def test_pairs_and_weights_over_the_api(client, function_id):
    url = f"/api/functions/{function_id}/test"
    report = client.post(url, json={"auto_improve": False, "test_cases": [["q", "good"]]}).json
    assert report["results"][0]["expected_output"] == "good" and not report["passed"]
    for case in (["q"], {"input": "q", "weight": 0}):
        assert client.post(url, json={"test_cases": [case]}).status_code == 400
