"""Every backend has to pass the same tests.

SQLite always runs, MongoDB through mongomock. PostgreSQL and a real MongoDB run
when TEST_POSTGRES_URL and TEST_MONGO_URL are set, as in CI.
"""

import os
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest

from autopromptix.core import StorageManager, plugins, storage as shared_storage
from autopromptix.core import backends
from autopromptix.core.backends import (
    Backend,
    DuplicateError,
    MongoBackend,
    PostgresBackend,
    SQLiteBackend,
    open_backend,
)
from autopromptix.core.storage import timestamp


@pytest.fixture
def sqlite_storage(tmp_path):
    return StorageManager(str(tmp_path / "store"))


def postgres_backend():
    url = os.getenv("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("TEST_POSTGRES_URL is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = f"test_{uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
    separator = "&" if "?" in url else "?"
    backend = PostgresBackend(f"{url}{separator}options=-csearch_path%3D{schema}")
    yield backend
    backend.close()
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(f"DROP SCHEMA {schema} CASCADE")


def mongo_backend():
    url = os.getenv("TEST_MONGO_URL")
    if not url:
        pytest.skip("TEST_MONGO_URL is not set")
    name = f"test_{uuid4().hex}"
    backend = MongoBackend(f"{url.rstrip('/')}/{name}")
    yield backend
    backend._client.drop_database(name)
    backend.close()


def mocked_mongo_backend():
    mongomock = pytest.importorskip("mongomock")
    yield MongoBackend("mongodb://localhost/test", mongomock.MongoClient())


@pytest.fixture(params=["sqlite", "postgres", "mongo", "mongomock"])
def storage(request, tmp_path):
    if request.param == "sqlite":
        yield StorageManager(str(tmp_path / "store"))
        return
    create = {
        "postgres": postgres_backend, "mongo": mongo_backend, "mongomock": mocked_mongo_backend,
    }[request.param]  # fmt: skip
    for backend in create():
        yield StorageManager(str(tmp_path / "store"), backend)


def report(run_id="r1", function_id="m.f", passed=True):
    return {
        "run_id": run_id, "function_id": function_id, "initial_score": 0.5, "best_score": 0.9,
        "target_score": 0.8, "case_count": 1,
        "results": [{
            "test_name": "c1", "prompt_version": "v0", "input": {"a": 1}, "expected_output": "한글",
            "actual_output": None, "score": 0.5, "success": True, "passed": passed, "error": None,
            "duration": 0.1, "metadata": {},
        }],
    }  # fmt: skip


def test_nothing_is_created_before_first_use(sqlite_storage):
    storage = sqlite_storage
    assert not storage.storage_dir.exists()
    storage.get_summary()
    assert storage.db_path.exists()


def test_a_new_database_is_written_at_once(tmp_path, monkeypatch):
    # Table by table took ten times as long, on a slow disk more than a client waits.
    path = tmp_path / "new.db"
    with monkeypatch.context() as patched:
        patched.setitem(backends.INDEXES, "comments", "no_such_column")
        with pytest.raises(sqlite3.OperationalError):
            SQLiteBackend(path).count("users")
    connection = sqlite3.connect(path)
    assert connection.execute("SELECT COUNT(*) FROM sqlite_master").fetchone() == (0,)
    connection.close()
    assert SQLiteBackend(path).count("users") == 0


def test_programs_that_start_together_share_a_new_database(tmp_path):
    def start(number):
        SQLiteBackend(tmp_path / "new.db").insert({"users": [{"username": str(number)}]})

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(start, range(8)))
    assert SQLiteBackend(tmp_path / "new.db").count("users") == 8


def test_programs_that_start_together_update_an_old_database(tmp_path):
    path = tmp_path / "old.db"
    for _ in range(5):
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("CREATE TABLE budgets (id INTEGER PRIMARY KEY, timestamp TEXT)")
            connection.execute("INSERT INTO budgets VALUES (1, 'then')")
            connection.commit()
        together = Barrier(4)

        def start(_):
            backend = SQLiteBackend(path)
            together.wait()
            return backend.find("budgets")

        with ThreadPoolExecutor(4) as pool:
            for [row] in pool.map(start, range(4)):
                assert row["timestamp"] == "then" and row["covers"] is None
        path.unlink()


def test_documents_from_before_a_column_was_added():
    for backend in mocked_mongo_backend():
        backend._db["llm_usage"].insert_one({"id": 1, "timestamp": "then", "model": "m"})
        assert backend.find("llm_usage", columns=("model", "call_id")) == [
            {"model": "m", "call_id": None}
        ]
        assert backend.find("llm_usage")[0]["call_id"] is None


def test_the_database_is_recreated_when_it_was_deleted(sqlite_storage):
    storage = sqlite_storage
    storage.save_run(report())
    storage.db_path.unlink()
    assert storage.get_runs() == []


def test_runs_and_results(storage):
    storage.save_run(report("r1"))
    storage.save_run(report("r2", "m.g", passed=False))

    assert [run["run_id"] for run in storage.get_runs()] == ["r2", "r1"]
    assert [run["run_id"] for run in storage.get_runs("m.f")] == ["r1"]
    assert storage.get_run("r1")["results"][0]["expected_output"] == "한글"
    assert storage.get_run("nope") is None

    assert storage.count_test_results() == 2
    assert storage.count_test_results("m.f") == 1
    assert storage.get_test_results(limit=1, offset=1)[0]["run_id"] == "r1"
    assert storage.get_test_results("m.f")[0]["input"] == '{"a": 1}'

    summary = storage.get_summary()
    assert (summary["total_runs"], summary["total_results"], summary["passed_results"]) == (2, 2, 1)
    latest = storage.get_function_stats("m.f")["latest_run"]
    assert (latest["best_score"], latest["target_score"]) == (0.9, 0.8)
    assert storage.get_function_stats("none")["latest_run"] is None
    assert storage.get_all_functions() == ["m.f", "m.g"]


def test_a_failed_save_leaves_nothing_behind(storage):
    broken = report()
    del broken["results"][0]["score"]
    with pytest.raises(KeyError):
        storage.save_run(broken)
    assert storage.get_runs() == []


def test_runs_remember_the_version_of_the_pool(storage):
    pool = {"name": "greet", "version": 3, "modified": False, "digest": "d"}
    storage.save_run({**report("r1"), "test_pool": pool})
    storage.save_run({**report("r2"), "test_pool": {**pool, "modified": True}})
    storage.save_run(report("r3"))
    assert [(run["pool_name"], run["pool_version"]) for run in storage.get_runs()] == [
        (None, None), ("greet", None), ("greet", 3),
    ]  # fmt: skip
    assert storage.get_run("r2")["test_pool"]["version"] == 3


def test_improvements(storage):
    storage.save_prompt_improvement("f", "a", "b", "why", 0.7)
    storage.save_prompt_improvement("f", "b", "c", "why", 0.9, 0.7)
    newest, oldest = storage.get_prompt_improvements("f")
    assert (newest["improved_prompt"], newest["baseline_score"]) == ("c", 0.7)
    assert oldest["baseline_score"] is None


def test_knowledge_and_chat(storage):
    storage.save_knowledge("f", "tip", "short", {"a": 1})
    storage.save_knowledge("f", "note", "long")
    assert len(storage.get_knowledge("f")) == 2
    assert storage.get_knowledge("f", "tip")[0]["content"] == "short"

    storage.save_chat_history("s-1", [{"role": "user", "content": "안녕"}])
    assert storage.load_chat_history("s-1")[0]["content"] == "안녕"
    assert storage.load_chat_history("other") is None
    with pytest.raises(ValueError):
        storage.load_chat_history("../secret")


def test_cleanup_removes_only_old_data(storage):
    storage.save_run(report("old"))
    storage.save_run(report("new"))
    storage.backend.update("test_runs", {"run_id": "old"}, {"timestamp": "2000-01-01 00:00:00"})
    storage.cleanup_old_data(30)
    assert [run["run_id"] for run in storage.get_runs()] == ["new"]


def test_a_database_of_version_1_0_is_upgraded(sqlite_storage):
    storage = sqlite_storage
    storage.storage_dir.mkdir()
    connection = sqlite3.connect(storage.db_path)
    connection.executescript(
        """
        CREATE TABLE test_results (id INTEGER PRIMARY KEY AUTOINCREMENT, function_id TEXT NOT NULL,
            test_name TEXT, prompt_version TEXT, expected_output TEXT, actual_output TEXT,
            score REAL, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, test_config TEXT);
        INSERT INTO test_results (function_id, test_name, score) VALUES ('m.f', 'old', 0.4);
        CREATE TABLE prompt_improvements (id INTEGER PRIMARY KEY AUTOINCREMENT,
            function_id TEXT NOT NULL, original_prompt TEXT, improved_prompt TEXT,
            improvement_reason TEXT, performance_score REAL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP);
        """
    )
    connection.close()

    storage.save_run(report())
    new, old = storage.get_test_results("m.f")
    assert (old["test_name"], old["score"], old["run_id"]) == ("old", 0.4, None)
    assert new["run_id"] == "r1"
    assert not storage.get_runs("m.f")[0]["incomplete"]
    storage.save_prompt_improvement("m.f", "a", "b", "why", 0.9, 0.1)


def test_run_ids_are_unique_and_nothing_is_saved_twice(storage):
    storage.save_run(report())
    with pytest.raises(DuplicateError):
        storage.save_run(report())
    assert storage.count_test_results() == 1


def test_calls(storage):
    storage.log_execution("m.f", (1,), {"a": object}, "ok\x00", 0.2)
    storage.log_execution("m.f", (), {}, "error", 0.4, success=False)
    stats = storage.get_function_stats("m.f")
    assert (stats["execution_count"], stats["failure_count"]) == (2, 1)
    assert stats["avg_execution_time"] == pytest.approx(0.3)
    assert storage.get_function_stats("none")["avg_execution_time"] is None
    assert [c["success"] for c in storage.get_execution_history("m.f")] == [0, 1]
    assert storage.get_summary()["failed_calls"] == 1


def test_prompt_versions(storage):
    first = storage.save_prompt_version("f", "A", "code", score=0.5, run_id="r1")
    second = storage.save_prompt_version("f", "B", "user", "shorter", "ann")
    assert (first["version"], second["version"]) == (1, 2)
    assert (second["note"], second["username"], second["score"]) == ("shorter", "ann", None)
    # The same prompt again is the same version, with the newer score.
    again = storage.save_prompt_version("f", "A", "code", score=0.7, run_id="r2")
    assert (again["version"], again["score"], again["run_id"]) == (1, 0.7, "r2")
    assert storage.save_prompt_version("g", "A", "code")["version"] == 1
    assert [v["prompt"] for v in storage.get_prompt_versions("f")] == ["B", "A"]
    assert storage.get_prompt_version("f", 1)["score"] == 0.7
    assert storage.get_prompt_version("f", 9) is None


def test_prompt_versions_saved_at_the_same_time_get_different_numbers(storage):
    with ThreadPoolExecutor(4) as pool:
        saved = list(pool.map(lambda n: storage.save_prompt_version("f", str(n), "user"), range(8)))
    assert sorted(version["version"] for version in saved) == list(range(1, 9))


def test_users_and_tokens(storage):
    storage.add_user("ann", "hash", "admin")
    with pytest.raises(DuplicateError):
        storage.add_user("ann", "other", "viewer")
    storage.update_user("ann", role="member")
    assert storage.get_user("ann")["role"] == "member"
    assert storage.get_user("bob") is None
    storage.add_token("t1", "ann", "api", "ci")
    assert storage.get_tokens(token_hash="t1")[0]["username"] == "ann"
    assert storage.delete_user("ann") == 1
    assert storage.get_users() == [] and storage.get_tokens() == []


def test_teamwork(storage):
    storage.add_comment("r1", "ann", "first")
    storage.add_comment("r1", None, "second")
    assert [c["text"] for c in storage.get_comments("r1")] == ["first", "second"]
    storage.log_activity("ann", "run", "m.f")
    storage.log_activity("bob", "comment", "r1", "text")
    assert [a["username"] for a in storage.get_activity()] == ["bob", "ann"]
    assert len(storage.get_activity(limit=1)) == 1


def test_webhooks(storage):
    hook = storage.add_webhook("https://a.example", ["run.completed", "run.failed"], "secret")
    storage.set_webhook_status(hook["id"], "200")
    saved = storage.get_webhooks()[0]
    assert (saved["events"], saved["last_status"]) == (["run.completed", "run.failed"], "200")
    assert storage.delete_webhook(hook["id"]) == 1
    assert storage.delete_webhook(hook["id"]) == 0


def usage_row(**values):
    return {
        "model": "m", "purpose": "judge", "status": "ok", "calls": 1, "unknown": 0, "timed": 1,
        "duration": 0.25, "input_tokens": 10, "output_tokens": 5, "cached_tokens": None,
        "cache_write_tokens": 0, **values,
    }  # fmt: skip


def test_usage_is_added_up(storage):
    storage.add_usage(usage_row(function_id="a"))
    storage.add_usage(usage_row(function_id="a", duration=None, input_tokens=None, unknown=1))
    storage.add_usage(usage_row(model="other"))
    rows = storage.get_usage(("model", "function_id"), "")
    found = {(row["model"], row["function_id"]): row for row in rows}
    assert set(found) == {("m", "a"), ("other", None)}
    row = found["m", "a"]
    assert (row["calls"], row["unknown"]) == (2, 1)
    assert (row["input_tokens"], row["output_tokens"]) == (10, 10)
    assert (row["duration"], row["cached_tokens"]) == (0.25, 0)
    assert len(storage.get_usage(("model",), "", "a")) == 1
    assert storage.get_usage(("model",), "9999") == []
    # What a backend without an implementation of its own inherits.
    by, sums = ("model", "function_id"), ("calls", "input_tokens", "duration")
    for where, since in ((None, ""), ({"function_id": "a"}, ""), (None, "9999")):
        own = storage.backend.totals("llm_usage", by, sums, where, since)
        inherited = Backend.totals(storage.backend, "llm_usage", by, sums, where, since)
        assert sorted(own, key=str) == sorted(inherited, key=str)


def test_prices_and_budgets(storage):
    price = {"input_price": 0.123456789, "output_price": 2.0, "cached_input_price": None,
             "cache_write_price": None}  # fmt: skip
    storage.set_price("a/b", price)
    storage.set_price("a/b", {**price, "output_price": 3.0})
    saved = storage.get_prices()["a/b"]
    # More digits than a REAL of PostgreSQL has.
    assert (saved["input_price"], saved["output_price"]) == (0.123456789, 3.0)
    assert (storage.delete_price("a/b"), storage.get_prices()) == (1, {})

    budget = storage.add_budget(
        function_id="", period="day", unit="cost", amount=1.5, warn_at=0.8, unknown_usage="stop"
    )
    assert storage.update_budget(budget["id"], {"warned_for": ""}, {"warned_for": "x"}) == 1
    assert storage.update_budget(budget["id"], {"warned_for": ""}, {"warned_for": "x"}) == 0
    assert storage.get_budgets()[0]["warned_for"] == "x"
    assert storage.delete_budget(budget["id"]) == 1 and storage.get_budgets() == []


def test_the_usage_of_this_month_survives_a_cleanup(storage):
    for days in (5, 40):
        old = timestamp(timedelta(days=days))
        storage.backend.insert({"llm_usage": [usage_row(timestamp=old, day=old[:10])]})
    storage.cleanup_old_data(1)
    assert storage.get_usage(("model",), "")[0]["calls"] == 1


def test_the_configured_database_is_used(monkeypatch):
    class Custom(Backend):
        closed = False

        def __init__(self, url):
            self.url = url

        def close(self):
            Custom.closed = True

    plugins.load()
    plugins.add_storage("custom", Custom)
    monkeypatch.setenv("AUTOPROMPTIX_DATABASE_URL", "custom://somewhere")
    assert shared_storage.backend.url == "custom://somewhere"
    assert shared_storage.backend is shared_storage.backend
    shared_storage.close()
    assert Custom.closed

    monkeypatch.setenv("AUTOPROMPTIX_DATABASE_URL", "oracle://user:secret@host")
    with pytest.raises(ValueError, match="'oracle'.*custom") as error:
        shared_storage.get_summary()
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("url, module", [("postgres://h", "psycopg"), ("mongodb://h", "pymongo")])
def test_a_missing_driver_is_explained(monkeypatch, url, module):
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(ImportError, match="pip install"):
        open_backend(url)


def test_timestamps_sort_as_text():
    assert timestamp(timedelta(days=1)) < timestamp()


def test_the_backend_interface_is_abstract():
    backend = Backend()
    for call in (
        lambda: backend.insert({}), lambda: backend.find("t"), lambda: backend.count("t"),
        lambda: backend.average("t", "c"), lambda: backend.distinct("t", "c"),
        lambda: backend.update("t", {}, {}), lambda: backend.delete("t", {}),
        lambda: backend.delete_before("t", ""), lambda: backend.totals("t", (), ()),
    ):  # fmt: skip
        with pytest.raises(NotImplementedError):
            call()
    backend.close()


def test_alerts(storage):
    problem = {"value": 1.0, "limit": 0.5}
    assert storage.open_alert("app.f", "slower", "slow", problem)
    assert not storage.open_alert("app.f", "slower", "slow", problem)
    assert storage.open_alert("app.g", "slower", "slow", problem)
    [alert] = storage.get_alerts(function_id="app.f", status="open")
    assert (alert["data"], alert["message"], alert["closed"]) == (problem, "slow", None)
    assert storage.close_alert(alert, "accepted", 7, "ann")
    assert not storage.close_alert(alert, "resolved")
    assert storage.open_alert("app.f", "slower", "again", problem)
    newest, _, first = storage.get_alerts()
    assert (newest["message"], first["status"], first["last_call"]) == ("again", "accepted", 7)


def test_comparisons(storage):
    for number in range(3):
        storage.save_comparison({"comparison_id": str(number), "function_id": "app.f"})
    assert [c["comparison_id"] for c in storage.get_comparisons(2)] == ["2", "1"]
    assert storage.get_comparisons(comparison_id="0")[0]["timestamp"]
    storage.cleanup_old_data(-1)
    assert storage.get_comparisons() == []


def test_newest_calls_of_all_functions(storage):
    for name in ("app.f", "app.g", "app.f"):
        storage.log_execution(name, (), {}, "x", 0.5, True)
    assert [set(row) for row in storage.get_calls(limit=2, columns=("id",))] == [{"id"}] * 2
    assert len(storage.get_calls("app.f")) == 2
