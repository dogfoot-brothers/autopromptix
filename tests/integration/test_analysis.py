"""Reports, analytics, prompt history and batches, over the API and the command line."""

import json

import pytest

from autopromptix.api import create_app
from autopromptix.cli import main
from autopromptix.core import storage, test_runner, use_prompt
from autopromptix.core import test as register


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def function_id():
    @register(test_cases=[("q", "good")])
    def sample(text):
        return "good" if "Never guess" in use_prompt("Answer.") else "<b>bad</b>"

    return sample._autopromptix_id


def test_report_downloads(client, function_id):
    run_id = client.post(f"/api/functions/{function_id}/test", json={}).json["run_id"]
    response = client.get(f"/api/runs/{run_id}/report")
    assert response.mimetype == "text/html" and "<b>bad" not in response.text
    assert response.headers["Content-Disposition"].endswith('.html"')
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert client.get("/api/reports?format=csv").text.count(run_id) > 1
    assert client.get("/api/reports?format=json&function_id=other").json == []
    assert client.get("/api/reports?format=pdf").status_code == 400
    assert client.get("/api/runs/unknown/report").status_code == 404


def test_analytics(client, function_id):
    client.post(f"/api/functions/{function_id}/test", json={})
    assert client.get("/api/analytics/timeline?days=7").json["timeline"][0]["runs"] == 1
    assert client.get("/api/analytics/timeline?days=0").status_code == 400
    kinds = [i["kind"] for i in client.get("/api/analytics/insights").json["insights"]]
    assert kinds == ["better_prompt"]


def test_prompt_history(client, function_id):
    url = f"/api/functions/{function_id}/prompts"
    client.post(f"/api/functions/{function_id}/test", json={"auto_improve": False})
    created = client.post(url, json={"prompt": "Answer.\nNever guess.", "note": "strict"})
    assert (created.status_code, created.json["version"], created.json["score"]) == (201, 2, None)
    assert [v["version"] for v in client.get(url).json["prompts"]] == [2, 1]
    assert "+Never guess." in client.get(f"{url}/diff?from=1&to=2").json["diff"]
    assert client.get(f"{url}/diff?from=1&to=9").status_code == 404

    report = client.post(f"{url}/2/test", json={}).json
    assert report["improved"] and len(report["versions"]) == 2
    assert client.get(url).json["prompts"][0]["score"] == 1.0

    for bad in ({"prompt": " "}, {"prompt": 1}, {"prompt": "x", "note": 1},
                {"prompt": "x" * 100_001}):  # fmt: skip
        assert client.post(url, json=bad).status_code == 400
    assert client.post("/api/functions/none/prompts", json={"prompt": "x"}).status_code == 404
    assert client.post("/api/functions/none/prompts/1/test", json={}).status_code == 404


def test_optimization_batch(client):
    body = {"requests": [{"user_input": "Write a plan"}, {"user_input": "Write a poem"}]}
    results = client.post("/api/prompt-optimization/batch", json=body).json["results"]
    assert "Write a poem" in results[1]["best_prompt"]
    for bad in ({"requests": []}, {"requests": "x"}, {"requests": [{"user_input": "x"}] * 21}):
        assert client.post("/api/prompt-optimization/batch", json=bad).status_code == 400


def test_commands(function_id, capsys, tmp_path):
    def run(*arguments):
        code = main(list(arguments))
        out = capsys.readouterr()
        return code, out.out + out.err

    assert run("report")[0] == 2
    assert "Nothing stands out" in run("insights")[1]
    test_runner.run(function_id)
    assert function_id.replace("_", "\\_") in run("report")[1]
    assert run("report", "--output", str(tmp_path / "r.html"))[0] == 0
    assert (tmp_path / "r.html").read_text("utf-8").startswith("<!doctype html>")
    assert "better prompt" in run("insights", "--function", function_id)[1]

    storage.save_prompt_version(function_id, "Mine", "user", "a note", "ann")
    history = run("prompts", function_id)[1]
    assert "user ann a note" in history and "not measured" in history and "code" in history
    assert run("prompts", function_id, "--show", "1")[1] == "Answer.\n"
    assert "+Never guess" in run("prompts", function_id, "--diff", "1", "2")[1]
    assert "the same" in run("prompts", function_id, "--diff", "1", "1")[1]
    assert run("prompts", function_id, "--show", "99")[0] == 2


def test_optimizing_a_file(capsys, tmp_path, fake_llm):
    file = tmp_path / "requests.json"
    file.write_text(json.dumps([{"user_input": "one"}, {"user_input": "two"}]))
    assert main(["optimize", "--file", str(file)]) == 0
    assert "--- 2:" in capsys.readouterr().out

    def fail(system, user):
        raise RuntimeError("wrong key")

    fake_llm(fail)
    assert main(["optimize", "--file", str(file)]) == 2
    assert "wrong key" in capsys.readouterr().out
    assert main(["optimize", "--file", str(file), "--json"]) == 2
    assert "wrong key" in json.loads(capsys.readouterr().out)[0]["error"]
    assert main(["optimize"]) == 2


def test_reports_of_a_test_command(capsys, tmp_path):
    (tmp_path / "sample_app.py").write_text(
        "import autopromptix\n\n@autopromptix.test(test_cases=[('a', 'a')])\n"
        "def fine(text):\n    return text\n\n@autopromptix.test()\ndef broken(text):\n    pass\n"
    )
    html, xml = tmp_path / "r.html", tmp_path / "r.xml"
    arguments = ["test", str(tmp_path / "sample_app.py"), "--report", str(html)]
    assert main([*arguments, "--report", str(xml)]) == 2
    assert "sample_app.fine" in html.read_text("utf-8")
    assert '<testsuite name="sample_app.broken" tests="1" errors="1">' in xml.read_text("utf-8")
