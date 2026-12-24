"""Webhooks, batches, GraphQL and the OpenAPI description."""

import hashlib
import hmac
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import socketio

from autopromptix.api import DashboardServer, create_app, openapi
from autopromptix.core import accounts, storage, test_runner, use_prompt, webhooks
from autopromptix.core import test as register
from autopromptix.core import webhooks as shared_webhooks

webhooks_module = sys.modules["autopromptix.core.webhooks"]


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def function_id():
    @register(test_cases=[("q", "good")])
    def sample(text):
        return "good" if "Never guess" in use_prompt("Answer.") else "bad"

    return sample._autopromptix_id


# Webhooks -----------------------------------------------------------------------


@pytest.fixture
def receiver(monkeypatch):
    monkeypatch.setattr(webhooks_module, "RETRY_AFTER_SECONDS", (0.01, 0.01))

    class Receiver(BaseHTTPRequestHandler):
        received = []
        answers = []  # Status codes to give first. Then 200.

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.received.append((self.path, self.headers, body))
            self.send_response(self.answers.pop(0) if self.answers else 200)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

        @classmethod
        def wait_for(cls, count):
            deadline = time.monotonic() + 10
            while len(cls.received) < count and time.monotonic() < deadline:
                time.sleep(0.01)
            time.sleep(0.05)  # Notice if there are more than expected.
            return [json.loads(body) for _, _, body in cls.received]

    server = HTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Receiver.url = f"http://127.0.0.1:{server.server_port}/hook"
    yield Receiver
    server.shutdown()
    server.server_close()


def test_runs_are_announced(client, receiver, function_id):
    created = client.post("/api/webhooks", json={"url": receiver.url})
    assert created.status_code == 201
    test_runner.run(function_id)
    events = {event["event"]: event for event in receiver.wait_for(2)}
    assert set(events) == {"run.failed", "prompt.improved"}
    assert function_id in events["run.failed"]["text"]
    assert events["run.failed"]["data"]["function_id"] == function_id

    _, headers, body = receiver.received[0]
    message = f"{headers['X-AutoPromptix-Timestamp']}.".encode() + body
    expected = hmac.new(created.json["secret"].encode(), message, hashlib.sha256).hexdigest()
    assert headers["X-AutoPromptix-Signature"] == f"sha256={expected}"
    assert "secret" not in client.get("/api/webhooks").json["webhooks"][0]


def test_only_the_chosen_events_are_sent(client, receiver, function_id):
    body = {"url": receiver.url, "events": ["run.passed", "comment.added"]}
    client.post("/api/webhooks", json=body)
    run_id = test_runner.run(function_id, target_score=0, auto_improve=False).run_id
    client.post(f"/api/runs/{run_id}/comments", json={"text": "Nice"})
    client.post("/api/prompt-optimization/optimize", json={"user_input": "x"})
    assert sorted(e["event"] for e in receiver.wait_for(2)) == ["comment.added", "run.passed"]


def test_optimizations_are_announced(client, receiver):
    client.post("/api/webhooks", json={"url": receiver.url})
    client.post("/api/prompt-optimization/optimize", json={"user_input": "x"})
    assert receiver.wait_for(1)[0]["event"] == "optimization.completed"


def test_failed_deliveries_are_repeated(client, receiver):
    hook = client.post("/api/webhooks", json={"url": receiver.url}).json
    receiver.answers[:] = [500, 429]
    webhooks.send("run.passed", "text", {})
    receiver.wait_for(3)
    assert client.get("/api/webhooks").json["webhooks"][0]["last_status"] == "200"

    # A refusal stays one, and nothing follows the redirect to another address.
    for answer in (404, 302):
        receiver.received.clear()
        receiver.answers[:] = [answer]
        webhooks.send("run.passed", "text", {})
        receiver.wait_for(1)
        assert [path for path, _, _ in receiver.received] == ["/hook"]

    url = f"/api/webhooks/{hook['id']}"
    assert client.post(f"{url}/test", json={}).json["status"] == "200"
    assert client.delete(url).status_code == 200
    assert client.delete(url).status_code == 404
    assert client.post(f"{url}/test", json={}).status_code == 404


def test_problems_with_webhooks_do_not_disturb(client, monkeypatch, function_id, caplog):
    hook = client.post("/api/webhooks", json={"url": "http://127.0.0.1:1/key=abc"}).json
    status = client.post(f"/api/webhooks/{hook['id']}/test", json={}).json["status"]
    assert status.startswith("not reached") and "abc" not in caplog.text

    def fail(*_):
        raise RuntimeError("no database")

    monkeypatch.setattr(storage, "set_webhook_status", fail)
    assert shared_webhooks.ping(hook).startswith("not reached")
    monkeypatch.setattr(storage, "get_webhooks", fail)
    assert test_runner.run(function_id, auto_improve=False).case_count == 1


@pytest.mark.parametrize(
    "body",
    [
        {"url": "ftp://a.example"}, {"url": "a.example"}, {"url": 1}, {"url": "http://"},
        {"url": "http://a.example", "events": []}, {"url": "http://a.example", "events": ["x"]},
        {"url": "http://a.example", "events": "run.passed"},
    ],
)  # fmt: skip
def test_invalid_webhooks(client, body):
    assert client.post("/api/webhooks", json=body).status_code == 400


def test_open_dashboards_hear_about_runs(function_id):
    server = DashboardServer(port=0)
    server.start()
    try:
        dashboard = socketio.SimpleClient()
        dashboard.connect(f"http://127.0.0.1:{server.port}", wait_timeout=10)
        assert dashboard.receive(timeout=10)[0] == "connected"
        test_runner.run(function_id, auto_improve=False)
        name, message = dashboard.receive(timeout=10)
        assert (name, message["event"]) == ("event", "run.failed")
        assert message["data"]["function_id"] == function_id
        dashboard.disconnect()
    finally:
        server.stop()


# Batch ----------------------------------------------------------------------------


def test_batch(client):
    operations = [
        {"method": "POST", "path": "/test-pools", "body": {"name": "p"}},
        {"method": "POST", "path": "/test-pools/p/cases", "body": {"input": "한글"}},
        {"path": "/test-pools/p"},
        {"path": "/results?limit=0"},
        {"path": "/unknown"},
        {"path": "/reports?format=csv"},
        {"method": "DELETE", "path": "/test-pools/p"},
    ]
    results = client.post("/api/batch", json={"operations": operations}).json["results"]
    assert [r["status"] for r in results] == [201, 201, 200, 400, 404, 200, 200]
    assert results[2]["body"]["test_cases"][0]["input"] == "한글"
    assert results[5]["body"].startswith("run_id,")


@pytest.mark.parametrize(
    "operations",
    [
        None, [], ["x"], [{}], [{"path": "stats"}], [{"path": "/batch"}], [{"path": "/auth/me"}],
        [{"path": "/stats", "method": "PUT"}], [{"path": "/stats"}] * 51,
    ],
)  # fmt: skip
def test_invalid_batches(client, operations):
    assert client.post("/api/batch", json={"operations": operations}).status_code == 400


@pytest.mark.parametrize(
    "path", ["/%62atch", "/b%61tch?x=1", "/ba\ttch", "/%61uth/me", "/auth%2Fme", "/auth/%6cogin"]
)
def test_a_batch_cannot_hide_a_path_that_is_not_allowed(client, path):
    operations = [{"method": "POST", "path": path, "body": {"operations": [{"path": "/stats"}]}}]
    answer = client.post("/api/batch", json={"operations": operations})
    assert answer.status_code == 400 and "cannot be part of a batch" in answer.json["error"]


def test_encoded_names_still_work_in_a_batch(client):
    client.post("/api/test-pools", json={"name": "p"})
    operations = [{"path": "/test-pools/%70"}]
    results = client.post("/api/batch", json={"operations": operations}).json["results"]
    assert results[0]["status"] == 200


def test_a_batch_has_only_the_rights_of_its_caller():
    accounts.add_user("ann", "correct horse", "admin")
    accounts.add_user("vic", "correct horse", "viewer")
    headers = {"Authorization": f"Bearer {accounts.create_api_token('vic', 'script')}"}
    client = create_app().test_client()
    operations = [
        {"path": "/stats"},
        {"path": "/users"},
        {"method": "POST", "path": "/test-pools", "body": {"name": "p"}},
    ]
    body = {"operations": operations}
    assert client.post("/api/batch", json=body).status_code == 401
    results = client.post("/api/batch", json=body, headers=headers).json["results"]
    assert [r["status"] for r in results] == [200, 403, 403]


# GraphQL --------------------------------------------------------------------------


def ask(client, query, **variables):
    return client.post("/api/graphql", json={"query": query, "variables": variables})


def test_graphql(client, function_id):
    pytest.importorskip("graphql")
    client.post("/api/test-pools", json={"name": "p", "test_cases": [{"input": {"a": [1]}}]})
    run_id = client.post(f"/api/functions/{function_id}/test", json={}).json["run_id"]
    client.post(f"/api/runs/{run_id}/comments", json={"text": "Nice"})
    query = """
      query ($id: String!, $run: String!) {
        stats { total_runs }
        functions { id }
        function(id: $id) { avg_score runs(limit: 1) { run_id results { input score } }
                            prompts { version prompt } }
        missing: function(id: "none") { id }
        run(id: $run) { passed improved comments { text } }
        no_run: run(id: "none") { run_id }
        runs(function_id: $id) { run_id }
        test_pools { name total_cases cases { input weight } }
        test_pool(name: "none") { name }
        insights { kind severity }
        timeline(days: 7) { runs }
        activity { action }
      }
    """
    response = ask(client, query, id=function_id, run=run_id)
    data = response.json["data"]
    assert response.status_code == 200 and "errors" not in response.json
    assert data["stats"] == {"total_runs": 1} and data["functions"] == [{"id": function_id}]
    assert data["function"]["runs"][0]["results"][0]["input"] == "q"
    assert data["function"]["prompts"][-1] == {"version": 1, "prompt": "Answer."}
    assert data["run"]["comments"] == [{"text": "Nice"}] and data["run"]["improved"]
    assert data["test_pools"][0]["cases"] == [{"input": {"a": [1]}, "weight": 1.0}]
    assert data["missing"] is data["no_run"] is data["test_pool"] is None
    assert data["insights"][0]["kind"] == "better_prompt"
    assert data["timeline"] == [{"runs": 1}]
    assert data["activity"][0]["action"] == "comment.added"


def test_graphql_errors(client, monkeypatch):
    pytest.importorskip("graphql")
    for query in ("{", "{ unknown }", "mutation { x }", "{ " + "stats { total_runs } " * 400 + "}"):
        response = ask(client, query)
        assert response.status_code == 400 and response.json["errors"][0]["message"]
    for body in ({"query": 1}, {"query": "{ stats }", "variables": []}):
        assert client.post("/api/graphql", json=body).status_code == 400
    assert "between 1 and 200" in ask(client, "{ runs(limit: 999) { run_id } }").text
    assert "Pool names" in ask(client, '{ test_pool(name: "../x") { name } }').text

    def fail():
        raise RuntimeError("secret path")

    monkeypatch.setattr(storage, "get_summary", fail)
    text = ask(client, "{ stats { total_runs } }").text
    assert "secret" not in text and "Internal server error" in text


def test_graphql_is_optional(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "autopromptix.api.graphql_schema", None)
    response = ask(client, "{ stats { total_runs } }")
    assert response.status_code == 501 and "pip install" in response.json["error"]


# OpenAPI --------------------------------------------------------------------------


def test_openapi_covers_every_endpoint(client):
    description = client.get("/api/openapi.json").json
    operations = {
        operation["operationId"]: (method, operation)
        for path in description["paths"].values()
        for method, operation in path.items()
    }
    assert len(operations) > 40
    # What is written down by hand belongs to an endpoint, and no body is missing.
    assert set(openapi.BODIES) | set(openapi.QUERIES) <= set(operations)
    writing = {name for name, (method, _) in operations.items() if method in ("post", "patch")}
    assert writing == set(openapi.BODIES)
    assert operations["improve_function_v0"][1]["deprecated"]
    assert operations["login"][1]["security"] == []
    assert "Needs: admin" in operations["list_users"][1]["description"]
    prompt = description["paths"]["/functions/{function_id}/prompts/{number}/test"]["post"]
    assert [p["schema"]["type"] for p in prompt["parameters"]] == ["string", "integer"]


def test_openapi_is_valid(client):
    validator = pytest.importorskip("openapi_spec_validator")
    validator.validate(client.get("/api/openapi.json").json)
