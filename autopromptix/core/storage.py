"""What AutoPromptix remembers: calls, test runs, prompts, people and what they did.

The rows are in a :class:`~.backends.Backend`: a SQLite file by default, or the
database in ``AUTOPROMPTIX_DATABASE_URL``.
"""

import json
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .. import config
from .backends import Backend, DuplicateError, SQLiteBackend, open_backend
from .tokens import COUNTED
from .values import is_json, to_json, to_text

# Columns that hold the report's and the results' fields of the same name.
_RUN_COLUMNS = (
    "run_id", "function_id", "initial_score", "best_score", "target_score", "case_count",
)  # fmt: skip
_RESULT_COLUMNS = ("test_name", "prompt_version", "score", "success", "passed", "error")


def timestamp(ago: timedelta = timedelta()) -> str:
    """The time in UTC, in a form that sorts as text."""
    return (datetime.now(timezone.utc) - ago).strftime("%Y-%m-%d %H:%M:%S")


def _given(**conditions: Any) -> dict[str, Any]:
    """The conditions that are not empty."""
    return {name: value for name, value in conditions.items() if value}


def describe_arguments(args: tuple, kwargs: dict[str, Any]) -> dict[str, str]:
    """The arguments of a call as they are stored."""
    named = (*enumerate(args), *kwargs.items())
    return {
        "args": to_json(args),
        "kwargs": to_json(kwargs),
        "converted": to_json([name for name, value in named if not is_json(value)]),
    }


class StorageManager:
    """Stores and reads everything. Nothing is created until the first use."""

    def __init__(self, storage_dir: Optional[str] = None, backend: Optional[Backend] = None):
        self._storage_dir = storage_dir
        self._own_backend = backend
        self._backends: dict[str, Backend] = {}
        self._lock = threading.RLock()

    @property
    def storage_dir(self) -> Path:
        """Folder of the SQLite file and the chat histories."""
        return Path(self._storage_dir or config.storage_dir())

    @property
    def db_path(self) -> Path:
        """The SQLite file, if no other database is configured."""
        return self.storage_dir / "autopromptix.db"

    @property
    def backend(self) -> Backend:
        """The database that is configured now."""
        if self._own_backend is not None:
            return self._own_backend
        url = "" if self._storage_dir else config.database_url()
        key = url or str(self.db_path.resolve())
        with self._lock:
            if key not in self._backends:
                self._backends[key] = open_backend(url) if url else SQLiteBackend(Path(key))
            return self._backends[key]

    def close(self):
        """Close the connections to a database server. The next use opens them again."""
        with self._lock:
            for backend in self._backends.values():
                backend.close()
            self._backends.clear()

    def _insert(self, table: str, **row: Any):
        self.backend.insert({table: [{"timestamp": timestamp(), **row}]})

    # Calls -----------------------------------------------------------------

    def log_execution(
        self,
        function_id: str,
        args: tuple,
        kwargs: dict,
        result: Any,
        execution_time: Optional[float] = None,
        success: bool = True,
        arguments: Optional[dict[str, str]] = None,
    ):
        """Record one ordinary call of a decorated function.

        ``arguments``: what :func:`describe_arguments` said before the call, in case the function
        changes them.
        """
        self._insert(
            "test_executions",
            function_id=function_id,
            **(arguments or describe_arguments(args, kwargs)),
            result=to_json(result),
            execution_time=execution_time,
            success=success,
        )

    def get_execution_history(self, function_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """Recorded calls of a function, newest first."""
        return self.backend.find("test_executions", {"function_id": function_id}, limit=limit)

    def get_calls(
        self,
        function_id: Optional[str] = None,
        limit: int = 100,
        columns: Optional[Iterable[str]] = None,
    ) -> list[dict[str, Any]]:
        """The newest calls first, of one function or of all."""
        where = _given(function_id=function_id)
        return self.backend.find("test_executions", where, columns, limit)

    # Alerts of the monitoring -----------------------------------------------

    def open_alert(self, function_id: str, kind: str, message: str, data: dict[str, Any]) -> bool:
        """Record a problem. False if it is already open, also if another server was faster."""
        try:
            self._insert(
                "alerts",
                function_id=function_id,
                kind=kind,
                # Unique, so there is only one open alert for each problem.
                problem=f"open:{kind}:{function_id}",
                status="open",
                message=message,
                data=to_json(data),
            )
        except DuplicateError:
            return False
        return True

    def close_alert(
        self,
        alert: dict[str, Any],
        status: str,
        last_call: Optional[int] = None,
        username: Optional[str] = None,
    ) -> bool:
        """Set ``resolved`` or ``accepted``. False if somebody else closed it first."""
        values = {
            "status": status,
            "problem": f"closed:{alert['id']}",
            "closed": timestamp(),
            "last_call": last_call,
            "username": username,
        }
        return self.backend.update("alerts", {"id": alert["id"], "status": "open"}, values) > 0

    def get_alerts(self, limit: Optional[int] = None, **where: Any) -> list[dict[str, Any]]:
        rows = self.backend.find("alerts", _given(**where), limit=limit)
        return [
            {**{k: v for k, v in row.items() if k != "problem"}, "data": json.loads(row["data"])}
            for row in rows
        ]

    # Comparisons -----------------------------------------------------------

    def save_comparison(self, comparison: dict[str, Any]):
        self._insert(
            "comparisons",
            comparison_id=comparison["comparison_id"],
            function_id=comparison["function_id"],
            report=to_json(comparison),
        )

    def get_comparisons(self, limit: int = 20, **where: Any) -> list[dict[str, Any]]:
        rows = self.backend.find("comparisons", where, limit=limit)
        return [{**json.loads(row["report"]), "timestamp": row["timestamp"]} for row in rows]

    # Test runs -------------------------------------------------------------

    def save_run(self, report: dict[str, Any]):
        """Save a finished run and its individual results together."""
        now = timestamp()
        run = {name: report[name] for name in _RUN_COLUMNS}
        pool = report.get("test_pool")
        if pool:
            run["pool_name"] = pool["name"]
            run["pool_version"] = None if pool["modified"] else pool["version"]
        run["incomplete"] = report.get("incomplete", False)
        results = [
            {
                "timestamp": now,
                "run_id": report["run_id"],
                "function_id": report["function_id"],
                **{name: result[name] for name in _RESULT_COLUMNS},
                "input": to_text(result["input"]),
                "expected_output": to_text(result["expected_output"]),
                "actual_output": to_text(result["actual_output"]),
                "execution_time": result["duration"],
                "test_config": to_json(result["metadata"]),
            }
            for result in report["results"]
        ]
        self.backend.insert(
            {
                "test_results": results,
                "test_runs": [{"timestamp": now, **run, "report": to_json(report)}],
            }
        )

    def get_runs(self, function_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        """Newest runs first, without the full report."""
        columns = (*_RUN_COLUMNS, "incomplete", "timestamp", "pool_name", "pool_version")
        return self.backend.find("test_runs", _given(function_id=function_id), columns, limit)

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        """The full report of a run, or None if there is none with this id."""
        rows = self.backend.find("test_runs", {"run_id": run_id})
        return self._full_report(rows[0]) if rows else None

    def get_run_reports(
        self,
        function_id: Optional[str] = None,
        limit: int = 50,
        pool_name: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Newest runs first, with their full reports."""
        where = _given(function_id=function_id, pool_name=pool_name)
        rows = self.backend.find("test_runs", where, limit=limit)
        return [self._full_report(row) for row in rows]

    @staticmethod
    def _full_report(row: dict[str, Any]) -> dict[str, Any]:
        return {**json.loads(row["report"]), "timestamp": row["timestamp"]}

    def get_latest_run(self, function_id: str) -> Optional[dict[str, Any]]:
        """The newest run with its full report."""
        return next(iter(self.get_run_reports(function_id, limit=1)), None)

    def get_test_results(
        self, function_id: Optional[str] = None, limit: int = 1000, offset: int = 0
    ) -> list[dict[str, Any]]:
        """Single results of all versions, newest first."""
        return self.backend.find(
            "test_results", _given(function_id=function_id), limit=limit, offset=offset
        )

    def count_test_results(self, function_id: Optional[str] = None) -> int:
        """How many results get_test_results() could return without a limit."""
        return self.backend.count("test_results", _given(function_id=function_id))

    # Prompts ---------------------------------------------------------------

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
        self._insert(
            "prompt_improvements",
            function_id=function_id,
            original_prompt=original_prompt,
            improved_prompt=improved_prompt,
            improvement_reason=improvement_reason,
            performance_score=performance_score,
            baseline_score=baseline_score,
        )

    def get_prompt_improvements(self, function_id: Optional[str] = None) -> list[dict[str, Any]]:
        """Better prompts that were found or proposed, newest first."""
        return self.backend.find("prompt_improvements", _given(function_id=function_id))

    def save_prompt_version(
        self,
        function_id: str,
        prompt: str,
        source: str,
        note: str = "",
        username: Optional[str] = None,
        run_id: Optional[str] = None,
        score: Optional[float] = None,
    ) -> dict[str, Any]:
        """Add a prompt to the function's history and return the entry.

        A prompt that is already there keeps its number and only gets the new
        score. ``source`` tells where it comes from: ``code``, ``run`` or ``user``.
        """
        for _ in range(10):
            history = self.get_prompt_versions(function_id)
            known = next((v for v in history if v["prompt"] == prompt), None)
            if known:
                if score is not None:
                    measured = {"score": score, "run_id": run_id}
                    self.backend.update("prompt_versions", {"id": known["id"]}, measured)
                    known.update(measured)
                return known
            number = history[0]["version"] + 1 if history else 1
            try:
                self._insert(
                    "prompt_versions",
                    function_id=function_id,
                    version=number,
                    prompt=prompt,
                    source=source,
                    note=note,
                    username=username,
                    run_id=run_id,
                    score=score,
                )
            except DuplicateError:
                continue  # Somebody else took the number.
            return self.get_prompt_version(function_id, number)
        raise RuntimeError("The prompt could not be saved: too many changes at the same time")

    def get_prompt_versions(self, function_id: str) -> list[dict[str, Any]]:
        """The function's prompts, newest first."""
        return self.backend.find("prompt_versions", {"function_id": function_id})

    def get_prompt_version(self, function_id: str, version: int) -> Optional[dict[str, Any]]:
        """One entry of the function's prompt history, or None."""
        where = {"function_id": function_id, "version": version}
        return next(iter(self.backend.find("prompt_versions", where)), None)

    # Knowledge and chat ----------------------------------------------------

    def save_knowledge(
        self,
        function_id: str,
        knowledge_type: str,
        content: str,
        metadata: Optional[dict[str, Any]] = None,
    ):
        """Remember something about a function, such as what a changed prompt gained."""
        self._insert(
            "knowledge_base",
            function_id=function_id,
            knowledge_type=knowledge_type,
            content=content,
            metadata=to_json(metadata or {}),
        )

    def get_knowledge(
        self,
        function_id: Optional[str] = None,
        knowledge_type: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """What save_knowledge() stored, newest first."""
        where = _given(function_id=function_id, knowledge_type=knowledge_type)
        return self.backend.find("knowledge_base", where, limit=limit)

    def _chat_file(self, session_id: str) -> Path:
        if not re.fullmatch(r"[\w\-]+", session_id):
            raise ValueError("session_id may only contain letters, digits, '-' and '_'")
        return self.storage_dir / "chat_history" / f"{session_id}.json"

    def save_chat_history(self, session_id: str, messages: list[dict[str, Any]]):
        """Write a conversation to a file, replacing an earlier one of the session."""
        path = self._chat_file(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "session_id": session_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "messages": messages,
        }
        path.write_text(to_json(data, indent=2), encoding="utf-8")

    def load_chat_history(self, session_id: str) -> Optional[list[dict[str, Any]]]:
        """The messages of a session, or None if there is none."""
        path = self._chat_file(session_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8")).get("messages", [])

    # People and teamwork ---------------------------------------------------

    def add_user(self, username: str, password_hash: str, role: str):
        """Raises DuplicateError if the name is taken."""
        self._insert("users", username=username, password_hash=password_hash, role=role)

    def get_users(self) -> list[dict[str, Any]]:
        """All users with their password hashes. Accounts.list_users() leaves those out."""
        return self.backend.find("users")

    def get_user(self, username: str) -> Optional[dict[str, Any]]:
        """One user, or None."""
        return next(iter(self.backend.find("users", {"username": username})), None)

    def update_user(self, username: str, **values: Any) -> int:
        """Change columns of a user. Returns 0 if there is no such user."""
        return self.backend.update("users", {"username": username}, values)

    def delete_user(self, username: str) -> int:
        """Delete a user and their tokens. What they wrote stays."""
        self.backend.delete("tokens", {"username": username})
        return self.backend.delete("users", {"username": username})

    def add_token(self, token_hash: str, username: str, kind: str, name: str):
        """Store the hash of a session (``kind`` is ``session``) or an API token (``api``)."""
        self._insert("tokens", token_hash=token_hash, username=username, kind=kind, name=name)

    def get_tokens(self, **where: Any) -> list[dict[str, Any]]:
        """The tokens whose columns have the given values."""
        return self.backend.find("tokens", where)

    def delete_tokens(self, **where: Any) -> int:
        """Delete the tokens whose columns have the given values and count them."""
        return self.backend.delete("tokens", where)

    def add_comment(self, run_id: str, username: Optional[str], text: str):
        """Add a comment to a run. ``username`` is None without login."""
        self._insert("comments", run_id=run_id, username=username, text=text)

    def get_comments(self, run_id: str) -> list[dict[str, Any]]:
        """Oldest first, as in a conversation."""
        return self.backend.find("comments", {"run_id": run_id})[::-1]

    def log_activity(self, username: Optional[str], action: str, target: str, detail: str = ""):
        """Record who did what, for the team page of the dashboard."""
        self._insert("activity", username=username, action=action, target=target, detail=detail)

    def get_activity(self, limit: int = 50) -> list[dict[str, Any]]:
        """The newest entries of log_activity()."""
        return self.backend.find("activity", limit=limit)

    # Webhooks --------------------------------------------------------------

    def add_webhook(self, url: str, events: list[str], secret: str) -> dict[str, Any]:
        """Save a receiver and return it with its id. Webhooks.add() checks the values first."""
        self._insert("webhooks", url=url, events=",".join(events), secret=secret)
        return self.get_webhooks()[0]

    def get_webhooks(self) -> list[dict[str, Any]]:
        """All receivers with their secrets, newest first."""
        rows = self.backend.find("webhooks")
        return [{**row, "events": row["events"].split(",")} for row in rows]

    def set_webhook_status(self, webhook_id: int, status: str):
        """Remember how the last delivery went."""
        self.backend.update("webhooks", {"id": webhook_id}, {"last_status": status})

    def delete_webhook(self, webhook_id: int) -> int:
        """Delete a receiver. Returns 0 if there is none with this id."""
        return self.backend.delete("webhooks", {"id": webhook_id})

    # Usage and budgets -----------------------------------------------------

    def add_usage(self, row: dict[str, Any]):
        now = timestamp()
        self.backend.insert({"llm_usage": [{"timestamp": now, "day": now[:10], **row}]})

    def get_usage(
        self, by: tuple[str, ...], since: str, function_id: Optional[str] = None
    ) -> list[dict[str, Any]]:
        """The recorded usage since a time, added up by the columns in ``by``."""
        where = _given(function_id=function_id)
        return self.backend.totals("llm_usage", by, COUNTED, where, since)

    def get_requests(
        self, function_id: Optional[str] = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """The newest LLM calls, of one function or of all, one by one."""
        return self.backend.find("llm_usage", _given(function_id=function_id), limit=limit)

    def get_call_tokens(self, function_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """The tokens of the newest LLM calls inside ordinary calls. None: not reported."""
        where = {"function_id": function_id, "purpose": "call", "status": "ok"}
        columns = (
            "id", "timestamp", "call_id", "calls", "unknown", "input_tokens", "output_tokens",
            "cached_tokens",
        )  # fmt: skip
        return self.backend.find("llm_usage", where, columns, limit)

    def set_price(self, model: str, price: dict[str, Optional[float]]):
        for _ in range(2):
            if self.backend.update("model_prices", {"model": model}, price):
                return
            try:
                return self._insert("model_prices", model=model, **price)
            except DuplicateError:
                continue  # Somebody else added the model just now.

    def get_prices(self) -> dict[str, dict[str, Any]]:
        """Model -> its prices, see tokens.PRICES."""
        return {row["model"]: row for row in self.backend.find("model_prices")}

    def delete_price(self, model: str) -> int:
        return self.backend.delete("model_prices", {"model": model})

    def add_budget(self, **values: Any) -> dict[str, Any]:
        self._insert("budgets", warned_for="", exceeded_for="", **values)
        return self.backend.find("budgets", limit=1)[0]

    def get_budgets(self) -> list[dict[str, Any]]:
        return self.backend.find("budgets")

    def update_budget(self, budget_id: int, where: dict[str, Any], values: dict[str, Any]) -> int:
        """Change a budget if it still has the values in ``where``."""
        return self.backend.update("budgets", {"id": budget_id, **where}, values)

    def delete_budget(self, budget_id: int) -> int:
        return self.backend.delete("budgets", {"id": budget_id})

    # Statistics ------------------------------------------------------------

    def get_all_functions(self) -> list[str]:
        """Every function with recorded activity."""
        tables = ("test_executions", "test_results")
        return sorted({name for t in tables for name in self.backend.distinct(t, "function_id")})

    def get_function_stats(self, function_id: str) -> dict[str, Any]:
        """Counts and averages of a function, and the scores of its latest run."""
        backend, where = self.backend, {"function_id": function_id}
        columns = ("initial_score", "best_score", "target_score", "timestamp")
        latest = backend.find("test_runs", where, columns, limit=1)
        return {
            "execution_count": backend.count("test_executions", where),
            "failure_count": backend.count("test_executions", {**where, "success": 0}),
            "avg_execution_time": backend.average("test_executions", "execution_time", where),
            "improvement_count": backend.count("prompt_improvements", where),
            "test_count": backend.count("test_results", where),
            "avg_score": backend.average("test_results", "score", where) or 0,
            "latest_run": latest[0] if latest else None,
        }

    def get_summary(self) -> dict[str, Any]:
        """Totals over all functions."""
        backend = self.backend
        return {
            "total_calls": backend.count("test_executions"),
            "failed_calls": backend.count("test_executions", {"success": 0}),
            "total_runs": backend.count("test_runs"),
            "total_results": backend.count("test_results"),
            "passed_results": backend.count("test_results", {"passed": 1}),
        }

    def cleanup_old_data(self, days_old: int = 30):
        """Delete calls, results, runs, comparisons and usage older than ``days_old`` days.

        Usage stays for at least 31 days, since budgets for the month need it.
        """
        limit = timestamp(timedelta(days=int(days_old)))
        for table in ("test_executions", "test_results", "test_runs", "comparisons"):
            self.backend.delete_before(table, limit)
        self.backend.delete_before("llm_usage", min(limit, timestamp(timedelta(days=31))))
