import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import pytest

from autopromptix.api import create_app
from autopromptix.core import accounts, storage, test_data_manager
from autopromptix.core import test as register

URL = "/api/test-pools/p"


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def pool(client):
    cases = [{"input": "a", "expected_output": "A", "id": "1"},
             {"input": "b", "expected_output": "B", "id": "2", "type": "edge_cases"}]  # fmt: skip
    client.post("/api/test-pools", json={"name": "p", "test_cases": cases})
    return client


def cases(client, url=URL):
    return {case["id"]: case for case in client.get(url).json["test_cases"]}


def test_templates(client):
    templates = client.get("/api/pool-templates").json["templates"]
    assert {"name", "title", "description", "advice", "total_cases"} == set(templates[0])
    for template in templates:
        body = {"name": template["name"], "template": template["name"]}
        created = client.post("/api/test-pools", json=body)
        assert created.json["pool"]["stats"]["total_cases"] == template["total_cases"]
    response = client.post("/api/test-pools", json={"name": "p", "template": "x"})
    assert response.status_code == 400 and "Unknown template" in response.json["error"]


def test_changing_a_pool(pool):
    response = pool.patch(URL, json={"description": "New", "category": "chat", "note": "why"})
    assert (response.json["description"], response.json["category"]) == ("New", "chat")
    assert response.json["version"] == 2
    assert pool.patch(URL, json={"name": "other"}).status_code == 400
    assert pool.patch(URL, json={"description": 5}).status_code == 400
    assert pool.patch("/api/test-pools/none", json={"description": "x"}).status_code == 404


def test_changing_and_deleting_a_case(pool):
    response = pool.patch(f"{URL}/cases/1", json={"expected_output": "", "priority": "high"})
    assert response.status_code == 200
    case = cases(pool)["1"]
    assert (case["input"], case["expected_output"], case["priority"]) == ("a", None, "high")
    assert pool.patch(f"{URL}/cases/1", json={"priority": None}).json["priority"] == "normal"
    assert pool.patch(f"{URL}/cases/1", json={"weight": "2"}).status_code == 400
    assert pool.patch(f"{URL}/cases/1", json={"color": "red"}).status_code == 400
    assert pool.patch(f"{URL}/cases/9", json={"weight": 2}).status_code == 404

    assert pool.delete(f"{URL}/cases/1").status_code == 200
    assert pool.delete(f"{URL}/cases/1").status_code == 404
    assert list(cases(pool)) == ["2"]
    assert [line["action"] for line in storage.get_activity()] == ["pool.changed"] * 3 + [
        "pool.created"
    ]


def test_ids_with_special_characters(pool):
    for case_id in ("a/b", "한글 1", "what?", "50%"):
        assert pool.post(f"{URL}/cases", json={"input": "x", "id": case_id}).status_code == 201
        address = f"{URL}/cases/{quote(case_id, safe='')}"
        assert pool.patch(address, json={"weight": 3}).json["id"] == case_id
        assert pool.delete(address).status_code == 200


def test_two_people_change_the_same_case(pool):
    """Both have version 1 on the screen."""
    first = pool.patch(f"{URL}/cases/1", json={"expected_output": "ann", "base_version": 1})
    assert first.status_code == 200
    second = pool.patch(f"{URL}/cases/1", json={"expected_output": "bob", "base_version": 1})
    assert second.status_code == 409 and "Somebody else changed 1" in second.json["error"]
    assert pool.delete(f"{URL}/cases/1?base_version=1").status_code == 409
    assert cases(pool)["1"]["expected_output"] == "ann"
    other = pool.patch(f"{URL}/cases/2", json={"expected_output": "bob", "base_version": 1})
    assert other.status_code == 200
    assert pool.patch(f"{URL}/cases/2", json={"weight": 1, "base_version": "1"}).status_code == 400
    assert pool.post(f"{URL}/versions/1/restore", json={"base_version": 1}).status_code == 409


def test_many_requests_at_the_same_time(pool):
    app = pool.application

    def add(number):
        return app.test_client().post(f"{URL}/cases", json={"input": number}).status_code

    with ThreadPoolExecutor(6) as threads:
        assert set(threads.map(add, range(12))) == {201}
    assert len(cases(pool)) == 14
    assert pool.get(URL).json["version"] == 13


def test_several_changes_are_one_version(pool):
    body = {
        "add": [{"input": "c", "tags": ["generated"]}],
        "update": [{"id": "2", "category": "x", "expected_output": ""}],
        "remove": ["1"],
        "base_version": 1,
        "note": "reviewed",
    }
    response = pool.post(f"{URL}/changes", json=body)
    assert response.json["version"] == 2
    assert [(c["input"], c["category"]) for c in response.json["test_cases"]] == [
        ("c", ""), ("b", "x"),
    ]  # fmt: skip
    assert pool.get(f"{URL}/versions").json["versions"][0]["note"] == "reviewed"

    for wrong in (
        {"add": "x"}, {"update": [{"weight": 1}]}, {"remove": [1]}, {"other": []},
        {"add": [{"input": "d"}, {"text": "no input"}]}, {"add": [{"input": 1}] * 1001},
    ):  # fmt: skip
        assert pool.post(f"{URL}/changes", json=wrong).status_code == 400, wrong
    assert pool.post(f"{URL}/changes", json={"remove": ["2", "9"]}).status_code == 404
    assert pool.get(URL).json["version"] == 2


@pytest.mark.parametrize("format", ["json", "jsonl", "yaml", "csv"])
def test_export_and_import(pool, format):
    file = pool.get(f"{URL}/export?format={format}")
    assert "attachment" in file.headers["Content-Disposition"]
    assert f"p.{format}" in file.headers["Content-Disposition"]
    body = {"format": format, "content": file.get_data(as_text=True)}
    result = pool.post("/api/test-pools/copy/import", json=body).json
    assert (result["added"], result["pool"]["version"]) == (2, 1)
    assert cases(pool, "/api/test-pools/copy") == cases(pool)
    assert pool.post(f"{URL}/import", json=body).json["unchanged"] == 2


def test_export_of_a_korean_name(client):
    client.post("/api/test-pools", json={"name": "인사"})
    response = client.get("/api/test-pools/인사/export")
    header = "attachment; filename*=UTF-8''%EC%9D%B8%EC%82%AC.json"
    assert response.headers["Content-Disposition"] == header
    assert client.get("/api/test-pools/인사/export?format=exe").status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        {"format": "csv"},
        {"content": "x"},
        {"format": "csv", "content": "a,b\n1,2\n"},
        {"format": "exe", "content": "x"},
        {"format": "json", "content": "[", "replace": True},
        {"format": "json", "content": "[]", "replace": "yes"},
    ],
)
def test_invalid_imports(client, body):
    assert client.post("/api/test-pools/new/import", json=body).status_code == 400
    assert client.get("/api/test-pools").json["total"] == 0


def test_quality(pool):
    pool.post(f"{URL}/cases", json={"input": "a", "expected_output": "not A"})
    body = pool.get(f"{URL}/quality?min_cases=2").json
    assert body["version"] == 2
    assert [(i["kind"], i["severity"]) for i in body["issues"]] == [("contradiction", "error")]
    assert pool.get(f"{URL}/quality?min_cases=x").status_code == 400


def test_proposals_store_nothing(pool, fake_llm):
    body = pool.post(f"{URL}/generate", json={}).json
    assert body["is_mock"] and body["cases"] == [] and "nothing was generated" in body["message"]
    body = pool.post(f"{URL}/classify", json={"method": "rules"}).json
    assert [change["category"] for change in body["changes"]] == ["text", "text"]

    fake_llm(lambda *_: json.dumps({"cases": [{"input": "new"}]}))
    body = pool.post(f"{URL}/generate", json={"count": 1, "instructions": "x"}).json
    assert [case["input"] for case in body["cases"]] == ["new"]
    assert pool.get(URL).json["version"] == body["version"] == 1

    fake_llm(lambda *_: "no JSON")
    for action in ("generate", "classify"):
        assert pool.post(f"{URL}/{action}", json={}).status_code == 502
    for wrong in ({"count": 0}, {"count": True}, {"function_id": "nope"}, {"other": 1}):
        assert pool.post(f"{URL}/generate", json=wrong).status_code == 400
    for wrong in ({"method": "x"}, {"overwrite": "yes"}):
        assert pool.post(f"{URL}/classify", json=wrong).status_code == 400
    assert pool.post("/api/test-pools/none/generate", json={}).status_code == 404


def test_versions(pool):
    pool.delete(f"{URL}/cases/1")
    body = pool.get(f"{URL}/versions").json
    assert (body["current"], body["modified"]) == (2, False)
    notes = {v["version"]: v["note"] for v in body["versions"]}
    assert notes == {2: "Deleted 1", 1: "Created"}
    assert len(pool.get(f"{URL}/versions/1").json["pool"]["test_cases"]) == 2
    assert pool.get(f"{URL}/versions/7").status_code == 404
    changes = pool.get(f"{URL}/versions/compare?from=1").json
    assert [case["id"] for case in changes["removed"]] == ["1"]
    assert pool.get(f"{URL}/versions/compare?from=1&to=1").json["removed"] == []
    assert pool.get(f"{URL}/versions/compare?from=9").status_code == 404
    assert pool.post(f"{URL}/versions/1/restore", json={}).json["version"] == 3
    assert pool.post(f"{URL}/versions/9/restore", json={}).status_code == 404

    pool.delete(URL)
    assert pool.get(f"{URL}/versions").json["current"] is None
    assert pool.post(f"{URL}/versions/3/restore", json={}).status_code == 200
    pool.delete(f"{URL}?purge=true")
    assert pool.get(f"{URL}/versions").status_code == 404


def test_names_that_leave_the_folder(client, tmp_path):
    for name in ("..%2Fx", "..%5Cx", ".history", "x%00", "%2E%2E"):
        address = f"/api/test-pools/{name}"
        for response in (
            client.get(address), client.patch(address, json={"description": "x"}),
            client.delete(f"{address}?purge=true"), client.get(f"{address}/versions"),
            client.get(f"{address}/export"), client.get(f"{address}/versions/1"),
            client.post(f"{address}/import", json={"format": "json", "content": "[]"}),
            client.post(f"{address}/versions/1/restore", json={}),
        ):  # fmt: skip
            assert response.status_code in (400, 404), (name, response.request.path)
    assert not list(tmp_path.rglob("*_test_cases*"))


def test_roles_and_authors(client):
    accounts.add_user("root", "long enough 1", "admin")
    accounts.add_user("ann", "long enough 1", "member")
    accounts.add_user("eve", "long enough 1", "viewer")
    tokens = {name: accounts.create_api_token(name, "t") for name in ("ann", "eve")}

    def call(name, method, address, **options):
        headers = {"Authorization": f"Bearer {tokens[name]}"}
        return client.open(address, method=method, headers=headers, **options)

    assert call("ann", "POST", "/api/test-pools", json={"name": "p"}).status_code == 201
    assert call("ann", "GET", f"{URL}/versions").json["versions"][0]["author"] == "ann"
    assert call("eve", "GET", f"{URL}/export").status_code == 200
    for method, path in (
        ("PATCH", ""), ("POST", "/changes"), ("POST", "/import"), ("POST", "/generate"),
        ("DELETE", "/cases/1"), ("POST", "/versions/1/restore"),
    ):  # fmt: skip
        assert call("eve", method, URL + path, json={}).status_code == 403


def test_running_only_important_cases(pool):
    @register(test_data_pool="p", auto_improve=False)
    def upper(text):
        return text.upper()

    pool.patch(f"{URL}/cases/2", json={"priority": "high"})
    address = f"/api/functions/{upper._autopromptix_id}/test"
    report = pool.post(address, json={"priority": "high"}).json
    assert (report["case_count"], report["test_pool"]["version"]) == (1, 2)
    assert pool.post(address, json={"priority": 1}).status_code == 400
    assert pool.post(address, json={"priority": "urgent"}).status_code == 400
    assert storage.get_runs()[0]["pool_version"] == 2
    assert test_data_manager.load_pool("p").version == 2
