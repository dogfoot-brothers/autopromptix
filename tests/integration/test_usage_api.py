"""Usage, prices and budgets over the API."""

import asyncio

import pytest

from autopromptix.api import create_app
from autopromptix.core import accounts, ask_llm, storage, webhooks
from autopromptix.core import test as register

PASSWORD = "correct horse"


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def function_id(metered):
    metered()

    @register(test_cases=[("a", "yes"), ("b", "yes"), ("c", "yes")], auto_improve=False)
    def answering(text):
        return asyncio.run(ask_llm("s", text))

    return answering._autopromptix_id


def test_usage(client, function_id):
    client.post(f"/api/functions/{function_id}/test", json={})
    found = client.get("/api/usage?days=7").json
    assert found["totals"]["tokens"] == 45 and found["totals"]["cost"] is None
    assert found["models_without_price"] == ["small"]
    assert [found[name][0]["tokens"] for name in
            ("by_day", "by_model", "by_function", "by_purpose")] == [45] * 4  # fmt: skip
    assert client.get("/api/usage?function_id=other").json["totals"]["calls"] == 0
    assert client.get("/api/usage?days=x").status_code == 400
    assert client.get("/api/usage/suggestions").json == {"suggestions": []}
    for format in ("html", "md", "csv", "json"):
        response = client.get(f"/api/usage/report?format={format}")
        assert response.status_code == 200 and "small" in response.text
        assert f"autopromptix-usage.{format}" in response.headers["Content-Disposition"]
    assert client.get("/api/usage/report?format=pdf").status_code == 400


def test_prices(client):
    body = {"model": "org/model", "input_price": 1, "output_price": 2}
    response = client.post("/api/usage/prices", json=body)
    assert response.status_code == 201 and response.json["cache_write_price"] is None
    assert [p["model"] for p in client.get("/api/usage/prices").json["prices"]] == ["org/model"]
    for wrong in ({}, {**body, "input_price": -1}, {**body, "model": 5}, {**body, "euro": 1}):
        assert client.post("/api/usage/prices", json=wrong).status_code == 400
    assert client.delete("/api/usage/prices/org/model").status_code == 200
    assert client.delete("/api/usage/prices/org/model").status_code == 404


def test_budgets(client, function_id):
    response = client.post("/api/budgets", json={"amount": 30, "period": "day"})
    assert response.status_code == 201 and response.json["spent"] == 0
    url = f"/api/budgets/{response.json['id']}"
    report = client.post(f"/api/functions/{function_id}/test", json={}).json
    assert report["incomplete"] and not report["passed"] and "used up" in report["stopped"]
    (budget,) = client.get("/api/budgets").json["budgets"]
    assert (budget["spent"], budget["state"]) == (30, "exceeded")
    assert client.patch(url, json={"amount": 100}).json["state"] == "ok"
    for wrong in ({"amount": 0}, {"period": "month"}, {"unknown_usage": "x"}):
        assert client.patch(url, json=wrong).status_code == 400
    assert client.post("/api/budgets", json={}).status_code == 400
    assert client.delete(url).status_code == 200
    assert client.delete(url).status_code == 404
    assert client.patch(url, json={"amount": 1}).status_code == 404


def test_an_optimization_without_budget_left(client, function_id):
    client.post("/api/budgets", json={"amount": 1})
    response = client.post("/api/prompt-optimization/optimize", json={"user_input": "Write a poem"})
    assert response.status_code == 402 and "used up" in response.json["error"]


def test_the_usage_of_each_call(client, function_id):
    client.post(f"/api/functions/{function_id}/test", json={})
    found = client.get("/api/usage/calls").json
    assert found["calls"] and {entry["function_id"] for entry in found["calls"]} == {function_id}
    total = client.get("/api/usage").json["totals"]
    assert sum(entry["calls"] for entry in found["calls"]) == total["calls"]
    assert sum(entry["tokens"] for entry in found["calls"]) == total["tokens"]
    assert len(client.get("/api/usage/calls?limit=1").json["calls"]) == 1
    assert client.get("/api/usage/calls?function_id=other").json == {"calls": [], "more": False}
    assert client.get("/api/usage/calls?limit=many").status_code == 400


def test_only_admins_change_prices_and_budgets(client):
    accounts.add_user("ann", PASSWORD, "admin")
    accounts.add_user("max", PASSWORD, "member")
    price = {"model": "m", "input_price": 1, "output_price": 2}
    for name, status in (("max", 403), ("ann", 201)):
        client.post("/api/auth/login", json={"username": name, "password": PASSWORD})
        assert client.get("/api/usage").status_code == 200
        assert client.get("/api/budgets").status_code == 200
        assert client.post("/api/usage/prices", json=price).status_code == status
        assert client.post("/api/budgets", json={"amount": 1}).status_code == status
    actions = {entry["action"] for entry in storage.get_activity()}
    assert {"price.set", "budget.added"} <= actions


def test_alerts_go_where_webhooks_go(client, function_id):
    sent = []

    def listen(event, text, data):
        sent.append((event, text, data))

    webhooks.add_listener(listen)
    try:
        client.post("/api/budgets", json={"amount": 30})
        client.post(f"/api/functions/{function_id}/test", json={})
    finally:
        webhooks.remove_listener(listen)
    texts = {event: text for event, text, _ in sent}
    assert "used up" in texts["budget.exceeded"]
    assert "was not completely tested" in texts["run.failed"]
    assert sent[-1][2]["stopped"]
