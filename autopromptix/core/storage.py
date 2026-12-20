"""Local persistence: call logs, test runs, improvements and knowledge (SQLite)."""

import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .. import config

_TABLES = {
    "test_executions": """
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        function_id TEXT NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        args TEXT, kwargs TEXT, result TEXT, execution_time REAL, success BOOLEAN
    """,
    "prompt_improvements": """
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        function_id TEXT NOT NULL,
        original_prompt TEXT, improved_prompt TEXT, improvement_reason TEXT,
        performance_score REAL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    """,
    "test_results": """
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        function_id TEXT NOT NULL,
        test_name TEXT, prompt_version TEXT, expected_output TEXT, actual_output TEXT,
        score REAL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        test_config TEXT
    """,
    "test_runs": """
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL UNIQUE,
        function_id TEXT NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        initial_score REAL, best_score REAL, target_score REAL,
        case_count INTEGER, report TEXT
    """,
    "knowledge_base": """
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        function_id TEXT NOT NULL,
        knowledge_type TEXT, content TEXT, metadata TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    """,
}

# Columns added after the first release. Older databases get them on open.
_ADDED_COLUMNS = {
    "test_results": {
        "run_id": "TEXT",
        "input": "TEXT",
        "success": "BOOLEAN",
        "passed": "BOOLEAN",
        "error": "TEXT",
        "execution_time": "REAL",
    },
    # NULL: the score is an estimate, not a measurement.
    "prompt_improvements": {"baseline_score": "REAL"},
}


def to_text(value: Any) -> Optional[str]:
    """Text form of an input or output: strings as they are, the rest as JSON."""
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value, default=str, ensure_ascii=False)


class StorageManager:
    """SQLite storage. Nothing is created on disk until the first use."""

    def __init__(self, storage_dir: Optional[str] = None):
        self._storage_dir = storage_dir
        self._ready: set[Path] = set()
        self._lock = threading.Lock()

    @property
    def storage_dir(self) -> Path:
        return Path(self._storage_dir or config.storage_dir())

    @property
    def db_path(self) -> Path:
        return self.storage_dir / "autopromptix.db"

    @contextmanager
    def _connect(self):
        path = self.db_path.resolve()
        with self._lock:
            if path not in self._ready or not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                self._create_schema(path)
                self._ready.add(path)
        connection = sqlite3.connect(path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _create_schema(path: Path):
        connection = sqlite3.connect(path, timeout=30)
        try:
            with connection:
                for table, columns in _TABLES.items():
                    connection.execute(f"CREATE TABLE IF NOT EXISTS {table} ({columns})")
                for table, columns in _ADDED_COLUMNS.items():
                    existing = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
                    for name, kind in columns.items():
                        if name not in existing:
                            connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        finally:
            connection.close()

    def _query(self, sql: str, parameters: tuple = ()) -> list[dict[str, Any]]:
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(sql, parameters)]

    # Calls -----------------------------------------------------------------

    def log_execution(
        self,
        function_id: str,
        args: tuple,
        kwargs: dict,
        result: Any,
        execution_time: Optional[float] = None,
        success: bool = True,
    ):
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO test_executions "
                "(function_id, args, kwargs, result, execution_time, success) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    function_id,
                    json.dumps(args, default=str, ensure_ascii=False),
                    json.dumps(kwargs, default=str, ensure_ascii=False),
                    json.dumps(result, default=str, ensure_ascii=False),
                    execution_time,
                    success,
                ),
            )

    def get_execution_history(self, function_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM test_executions WHERE function_id = ? ORDER BY id DESC LIMIT ?",
            (function_id, limit),
        )

    # Test runs -------------------------------------------------------------

    def save_run(self, report: dict[str, Any]):
        """Save a finished run and its individual results in one transaction."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO test_runs (run_id, function_id, initial_score, best_score, "
                "target_score, case_count, report) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    report["run_id"],
                    report["function_id"],
                    report["initial_score"],
                    report["best_score"],
                    report["target_score"],
                    report["case_count"],
                    json.dumps(report, default=str, ensure_ascii=False),
                ),
            )
            connection.executemany(
                "INSERT INTO test_results (run_id, function_id, test_name, prompt_version, "
                "input, expected_output, actual_output, score, success, passed, error, "
                "execution_time, test_config) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        report["run_id"],
                        report["function_id"],
                        result["test_name"],
                        result["prompt_version"],
                        to_text(result["input"]),
                        to_text(result["expected_output"]),
                        to_text(result["actual_output"]),
                        result["score"],
                        result["success"],
                        result["passed"],
                        result["error"],
                        result["duration"],
                        json.dumps(result["metadata"], default=str, ensure_ascii=False),
                    )
                    for result in report["results"]
                ],
            )

    def get_runs(self, function_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        """Newest runs first, without the full report."""
        where, parameters = ("WHERE function_id = ?", (function_id,)) if function_id else ("", ())
        return self._query(
            "SELECT run_id, function_id, timestamp, initial_score, best_score, target_score, "
            f"case_count FROM test_runs {where} ORDER BY id DESC LIMIT ?",
            (*parameters, limit),
        )

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        rows = self._query("SELECT timestamp, report FROM test_runs WHERE run_id = ?", (run_id,))
        if not rows:
            return None
        return {**json.loads(rows[0]["report"]), "timestamp": rows[0]["timestamp"]}

    def get_test_results(
        self, function_id: Optional[str] = None, limit: int = 1000, offset: int = 0
    ) -> list[dict[str, Any]]:
        where, parameters = ("WHERE function_id = ?", (function_id,)) if function_id else ("", ())
        return self._query(
            f"SELECT * FROM test_results {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            (*parameters, limit, offset),
        )

    def count_test_results(self, function_id: Optional[str] = None) -> int:
        where, parameters = ("WHERE function_id = ?", (function_id,)) if function_id else ("", ())
        return self._query(f"SELECT COUNT(*) AS n FROM test_results {where}", parameters)[0]["n"]

    # Improvements ----------------------------------------------------------

    def save_prompt_improvement(
        self,
        function_id: str,
        original_prompt: str,
        improved_prompt: str,
        improvement_reason: str,
        performance_score: float,
        baseline_score: Optional[float] = None,
    ):
        """Save an improvement.

        With ``baseline_score`` both scores were measured by a test run. Without
        it ``performance_score`` is only the improver's confidence.
        """
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO prompt_improvements (function_id, original_prompt, improved_prompt, "
                "improvement_reason, performance_score, baseline_score) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    function_id,
                    original_prompt,
                    improved_prompt,
                    improvement_reason,
                    performance_score,
                    baseline_score,
                ),
            )

    def get_prompt_improvements(self, function_id: str) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM prompt_improvements WHERE function_id = ? ORDER BY id DESC",
            (function_id,),
        )

    # Knowledge and chat ----------------------------------------------------

    def save_knowledge(
        self,
        function_id: str,
        knowledge_type: str,
        content: str,
        metadata: Optional[dict[str, Any]] = None,
    ):
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO knowledge_base (function_id, knowledge_type, content, metadata) "
                "VALUES (?, ?, ?, ?)",
                (
                    function_id,
                    knowledge_type,
                    content,
                    json.dumps(metadata or {}, ensure_ascii=False),
                ),
            )

    def get_knowledge(
        self, function_id: str, knowledge_type: Optional[str] = None
    ) -> list[dict[str, Any]]:
        if knowledge_type:
            return self._query(
                "SELECT * FROM knowledge_base WHERE function_id = ? AND knowledge_type = ? "
                "ORDER BY id DESC",
                (function_id, knowledge_type),
            )
        return self._query(
            "SELECT * FROM knowledge_base WHERE function_id = ? ORDER BY id DESC", (function_id,)
        )

    def _chat_file(self, session_id: str) -> Path:
        if not re.fullmatch(r"[\w\-]+", session_id):
            raise ValueError("session_id may only contain letters, digits, '-' and '_'")
        return self.storage_dir / "chat_history" / f"{session_id}.json"

    def save_chat_history(self, session_id: str, messages: list[dict[str, Any]]):
        path = self._chat_file(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "session_id": session_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "messages": messages,
        }
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def load_chat_history(self, session_id: str) -> Optional[list[dict[str, Any]]]:
        path = self._chat_file(session_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8")).get("messages", [])

    # Statistics ------------------------------------------------------------

    def get_all_functions(self) -> list[str]:
        """Every function with recorded activity."""
        rows = self._query(
            "SELECT function_id FROM test_executions UNION SELECT function_id FROM test_results "
            "ORDER BY function_id"
        )
        return [row["function_id"] for row in rows]

    def get_function_stats(self, function_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            calls, failures, average_time = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(success = 0), 0), AVG(execution_time) "
                "FROM test_executions WHERE function_id = ?",
                (function_id,),
            ).fetchone()
            improvements = connection.execute(
                "SELECT COUNT(*) FROM prompt_improvements WHERE function_id = ?", (function_id,)
            ).fetchone()[0]
            tests, average_score = connection.execute(
                "SELECT COUNT(*), AVG(score) FROM test_results WHERE function_id = ?",
                (function_id,),
            ).fetchone()
            latest = connection.execute(
                "SELECT initial_score, best_score, timestamp FROM test_runs "
                "WHERE function_id = ? ORDER BY id DESC LIMIT 1",
                (function_id,),
            ).fetchone()
        return {
            "execution_count": calls,
            "failure_count": failures,
            "avg_execution_time": average_time,
            "improvement_count": improvements,
            "test_count": tests,
            "avg_score": average_score or 0,
            "latest_run": dict(latest) if latest else None,
        }

    def get_summary(self) -> dict[str, Any]:
        """Totals over all functions."""
        with self._connect() as connection:
            calls, failures = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(success = 0), 0) FROM test_executions"
            ).fetchone()
            runs = connection.execute("SELECT COUNT(*) FROM test_runs").fetchone()[0]
            tests, passed = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(passed), 0) FROM test_results"
            ).fetchone()
        return {
            "total_calls": calls,
            "failed_calls": failures,
            "total_runs": runs,
            "total_results": tests,
            "passed_results": passed,
        }

    def cleanup_old_data(self, days_old: int = 30):
        """Delete calls, results and runs older than ``days_old`` days."""
        age = f"-{int(days_old)} days"
        with self._connect() as connection:
            for table in ("test_executions", "test_results", "test_runs"):
                connection.execute(
                    f"DELETE FROM {table} WHERE timestamp < datetime('now', ?)", (age,)
                )
