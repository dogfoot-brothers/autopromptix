import sqlite3

import pytest

from autopromptix.core import StorageManager


@pytest.fixture
def storage(tmp_path):
    return StorageManager(str(tmp_path / "store"))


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


def test_nothing_is_created_before_first_use(storage):
    assert not storage.storage_dir.exists()
    storage.get_summary()
    assert storage.db_path.exists()


def test_the_database_is_recreated_when_it_was_deleted(storage):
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
    assert storage.get_function_stats("m.f")["latest_run"]["best_score"] == 0.9
    assert storage.get_function_stats("none")["latest_run"] is None
    assert storage.get_all_functions() == ["m.f", "m.g"]


def test_a_failed_save_leaves_nothing_behind(storage):
    broken = report()
    del broken["results"][0]["score"]
    with pytest.raises(KeyError):
        storage.save_run(broken)
    assert storage.get_runs() == []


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
    with sqlite3.connect(storage.db_path) as connection:
        connection.execute("UPDATE test_runs SET timestamp = '2000-01-01' WHERE run_id = 'old'")
    connection.close()
    storage.cleanup_old_data(30)
    assert [run["run_id"] for run in storage.get_runs()] == ["new"]


def test_a_database_of_version_1_0_is_upgraded(storage):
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
    storage.save_prompt_improvement("m.f", "a", "b", "why", 0.9, 0.1)
