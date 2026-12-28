"""Where StorageManager keeps its rows: SQLite, PostgreSQL or MongoDB.

A backend stores rows (dicts) in tables. Every row gets an ``id`` that grows
with each insert. For another database, subclass :class:`Backend` and add it
with a plugin's ``add_storage(scheme, factory)``.
"""

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit

from .plugins import plugins

Row = dict[str, Any]

# Table -> column -> type. Besides these, every table has id and timestamp.
# A column added here also appears in existing databases.
TABLES: dict[str, dict[str, str]] = {
    "test_executions": {
        "function_id": "TEXT", "args": "TEXT", "kwargs": "TEXT", "result": "TEXT",
        "execution_time": "REAL", "success": "INTEGER",
        # Positions and names of arguments that JSON does not know. Only their text is stored.
        "converted": "TEXT",
    },
    "test_runs": {
        "run_id": "TEXT", "function_id": "TEXT", "initial_score": "REAL", "best_score": "REAL",
        "target_score": "REAL", "case_count": "INTEGER", "report": "TEXT",
        # NULL: no pool. Without a version: the file of the pool was edited by hand.
        "pool_name": "TEXT", "pool_version": "INTEGER",
        # A budget stopped the run before the unchanged function was measured on every case.
        "incomplete": "INTEGER",
    },
    "test_results": {
        "run_id": "TEXT", "function_id": "TEXT", "test_name": "TEXT", "prompt_version": "TEXT",
        "input": "TEXT", "expected_output": "TEXT", "actual_output": "TEXT", "score": "REAL",
        "success": "INTEGER", "passed": "INTEGER", "error": "TEXT", "execution_time": "REAL",
        "test_config": "TEXT",
    },
    "prompt_improvements": {
        "function_id": "TEXT", "original_prompt": "TEXT", "improved_prompt": "TEXT",
        "improvement_reason": "TEXT", "performance_score": "REAL",
        # NULL: the score is an estimate, not a measurement.
        "baseline_score": "REAL",
    },
    "prompt_versions": {
        "function_id": "TEXT", "version": "INTEGER", "prompt": "TEXT", "source": "TEXT",
        "note": "TEXT", "username": "TEXT", "run_id": "TEXT", "score": "REAL",
    },
    "knowledge_base": {
        "function_id": "TEXT", "knowledge_type": "TEXT", "content": "TEXT", "metadata": "TEXT",
    },
    "users": {"username": "TEXT", "password_hash": "TEXT", "role": "TEXT"},
    "tokens": {"token_hash": "TEXT", "username": "TEXT", "kind": "TEXT", "name": "TEXT"},
    "comments": {"run_id": "TEXT", "username": "TEXT", "text": "TEXT"},
    "activity": {"username": "TEXT", "action": "TEXT", "target": "TEXT", "detail": "TEXT"},
    "webhooks": {"url": "TEXT", "events": "TEXT", "secret": "TEXT", "last_status": "TEXT"},
    "alerts": {
        "function_id": "TEXT", "kind": "TEXT", "problem": "TEXT", "status": "TEXT",
        "message": "TEXT", "data": "TEXT", "closed": "TEXT", "last_call": "INTEGER",
        "username": "TEXT",
    },
    "comparisons": {"comparison_id": "TEXT", "function_id": "TEXT", "report": "TEXT"},
    # Calls of an LLM, see tokens.py. "day" is there to group by.
    "llm_usage": {
        "day": "TEXT", "run_id": "TEXT", "function_id": "TEXT", "prompt_version": "TEXT",
        "test_name": "TEXT", "purpose": "TEXT", "provider": "TEXT", "model": "TEXT",
        "status": "TEXT", "calls": "INTEGER", "unknown": "INTEGER", "timed": "INTEGER",
        "duration": "DOUBLE PRECISION", "input_tokens": "INTEGER", "output_tokens": "INTEGER",
        "cached_tokens": "INTEGER", "cache_write_tokens": "INTEGER",
        # The same for all requests of one call of a function. A request outside of such a call,
        # for example to improve a prompt, has its own. NULL: from before this was recorded.
        "call_id": "TEXT",
    },
    "model_prices": {
        "model": "TEXT", "input_price": "DOUBLE PRECISION", "output_price": "DOUBLE PRECISION",
        "cached_input_price": "DOUBLE PRECISION", "cache_write_price": "DOUBLE PRECISION",
    },
    # Empty function_id: for everything. The last two say for which period an alert was sent.
    "budgets": {
        "function_id": "TEXT", "period": "TEXT", "unit": "TEXT", "amount": "DOUBLE PRECISION",
        "warn_at": "DOUBLE PRECISION", "unknown_usage": "TEXT", "warned_for": "TEXT",
        "exceeded_for": "TEXT",
        # NULL: for testing.
        "covers": "TEXT",
    },
}  # fmt: skip

UNIQUE = {
    "test_runs": ("run_id",),
    "users": ("username",),
    "tokens": ("token_hash",),
    "prompt_versions": ("function_id", "version"),
    "alerts": ("problem",),
    "model_prices": ("model",),
}
INDEXES = {
    "test_executions": "function_id",
    "test_runs": "function_id",
    "test_results": "function_id",
    "comments": "run_id",
    "comparisons": "function_id",
    "llm_usage": "timestamp",
}


class DuplicateError(ValueError):
    """A row with the same unique values exists."""


class Backend:
    """What StorageManager needs from a database.

    ``where`` holds the values that columns must equal. Rows come newest first.
    """

    def insert(self, tables: dict[str, list[Row]]):
        """Add rows to one or more tables: all of them or none."""
        raise NotImplementedError

    def find(
        self,
        table: str,
        where: Optional[Row] = None,
        columns: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> list[Row]:
        raise NotImplementedError

    def count(self, table: str, where: Optional[Row] = None) -> int:
        raise NotImplementedError

    def average(self, table: str, column: str, where: Optional[Row] = None) -> Optional[float]:
        raise NotImplementedError

    def totals(
        self,
        table: str,
        by: Iterable[str],
        sums: Iterable[str],
        where: Optional[Row] = None,
        since: str = "",
    ) -> list[Row]:
        """The sums of columns for every combination of values that ``by`` has.

        Empty values count as 0. A database can do this faster than the loop here.
        """
        by, sums = tuple(by), tuple(sums)
        groups: dict[tuple, Row] = {}
        for row in self.find(table, where, ("timestamp", *by, *sums)):
            if row["timestamp"] >= since:
                key = tuple(row[name] for name in by)
                group = groups.setdefault(key, {**dict(zip(by, key)), **dict.fromkeys(sums, 0)})
                for name in sums:
                    group[name] += row[name] or 0
        return list(groups.values())

    def distinct(self, table: str, column: str) -> list[Any]:
        raise NotImplementedError

    def update(self, table: str, where: Row, values: Row) -> int:
        """Change the matching rows and return how many there were."""
        raise NotImplementedError

    def delete(self, table: str, where: Row) -> int:
        raise NotImplementedError

    def delete_before(self, table: str, timestamp: str):
        raise NotImplementedError

    def close(self):
        """Give back connections."""


class _SQLBackend(Backend):
    """The SQL that SQLite and PostgreSQL share. Names in it are never user input."""

    id_type = ""
    placeholder = ""
    duplicate_errors: tuple = ()

    def _connect(self):
        """Context manager: a connection that commits, or rolls back on an error."""
        raise NotImplementedError

    def _columns(self, connection, table: str) -> set[str]:
        raise NotImplementedError

    def _create_schema(self, connection):
        for table, columns in TABLES.items():
            definition = ", ".join(f"{name} {kind}" for name, kind in columns.items())
            connection.execute(
                f"CREATE TABLE IF NOT EXISTS {table} (id {self.id_type}, timestamp TEXT, "
                f"{definition})"
            )
            existing = self._columns(connection, table)
            for name, kind in columns.items():
                if name not in existing:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        for table, names in UNIQUE.items():
            connection.execute(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {table}_unique ON {table} ({', '.join(names)})"
            )
        for table, name in INDEXES.items():
            connection.execute(f"CREATE INDEX IF NOT EXISTS {table}_{name} ON {table} ({name})")

    def _where(self, where: Optional[Row]) -> tuple[str, tuple]:
        if not where:
            return "", ()
        conditions = " AND ".join(f"{name} = {self.placeholder}" for name in where)
        return f" WHERE {conditions}", tuple(where.values())

    def _run(self, sql: str, parameters: tuple = ()) -> list[Row]:
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(sql, parameters).fetchall()]

    def _change(self, sql: str, parameters: tuple) -> int:
        with self._connect() as connection:
            return connection.execute(sql, parameters).rowcount

    def insert(self, tables: dict[str, list[Row]]):
        try:
            with self._connect() as connection:
                for table, rows in tables.items():
                    for row in rows:
                        marks = ", ".join([self.placeholder] * len(row))
                        connection.execute(
                            f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})",
                            tuple(self._adapt(value) for value in row.values()),
                        )
        except self.duplicate_errors as error:
            raise DuplicateError(str(error)) from error

    @staticmethod
    def _adapt(value: Any) -> Any:
        return int(value) if isinstance(value, bool) else value

    def find(self, table, where=None, columns=None, limit=None, offset=0):
        condition, parameters = self._where(where)
        sql = f"SELECT {', '.join(columns or ['*'])} FROM {table}{condition} ORDER BY id DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)} OFFSET {int(offset)}"
        return self._run(sql, parameters)

    def count(self, table, where=None):
        condition, parameters = self._where(where)
        return self._run(f"SELECT COUNT(*) AS n FROM {table}{condition}", parameters)[0]["n"]

    def average(self, table, column, where=None):
        condition, parameters = self._where(where)
        return self._run(f"SELECT AVG({column}) AS n FROM {table}{condition}", parameters)[0]["n"]

    def totals(self, table, by, sums, where=None, since=""):
        condition, parameters = self._where(where)
        condition += f" {'AND' if condition else 'WHERE'} timestamp >= {self.placeholder}"
        columns = ", ".join([*by, *(f"COALESCE(SUM({name}), 0) AS {name}" for name in sums)])
        sql = f"SELECT {columns} FROM {table}{condition} GROUP BY {', '.join(by)}"
        return self._run(sql, (*parameters, since))

    def distinct(self, table, column):
        return [row[column] for row in self._run(f"SELECT DISTINCT {column} FROM {table}")]

    def update(self, table, where, values):
        condition, parameters = self._where(where)
        changes = ", ".join(f"{name} = {self.placeholder}" for name in values)
        return self._change(
            f"UPDATE {table} SET {changes}{condition}", (*values.values(), *parameters)
        )

    def delete(self, table, where):
        condition, parameters = self._where(where)
        return self._change(f"DELETE FROM {table}{condition}", parameters)

    def delete_before(self, table, timestamp):
        self._change(f"DELETE FROM {table} WHERE timestamp < {self.placeholder}", (timestamp,))


class SQLiteBackend(_SQLBackend):
    """One file. Created on first use, and again if it was deleted."""

    id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
    placeholder = "?"
    duplicate_errors = (sqlite3.IntegrityError,)

    def __init__(self, path: Path):
        self.path = path
        self._ready = False
        self._lock = threading.Lock()

    @contextmanager
    def _connect(self):
        with self._lock:
            if not self._ready or not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self._open() as connection:
                    # One transaction for a new file. Else SQLite writes every table and index to
                    # the disk on its own, and on a slow disk a client gives up waiting for that.
                    # Also for an old file, so that two programs do not add the same column.
                    if any(
                        not columns.keys() <= self._columns(connection, table)
                        for table, columns in TABLES.items()
                    ):
                        connection.execute("BEGIN IMMEDIATE")
                    self._create_schema(connection)
                self._ready = True
        with self._open() as connection:
            yield connection

    @contextmanager
    def _open(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _columns(self, connection, table):
        return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}


class PostgresBackend(_SQLBackend):
    """PostgreSQL, for several servers that share one database."""

    id_type = "BIGSERIAL PRIMARY KEY"
    placeholder = "%s"

    def __init__(self, url: str):
        try:
            import psycopg
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
        except ImportError as error:
            raise ImportError(
                'PostgreSQL support needs: pip install "psycopg[binary,pool]"'
            ) from error
        self.duplicate_errors = (psycopg.errors.UniqueViolation,)
        self._pool = ConnectionPool(
            url,
            min_size=1,
            max_size=10,
            timeout=15,
            kwargs={"row_factory": dict_row},
            check=ConnectionPool.check_connection,
            open=True,
        )
        with self._connect() as connection:
            # Servers that start together must not create the tables together.
            connection.execute("SELECT pg_advisory_xact_lock(7239461)")
            self._create_schema(connection)

    def _connect(self):
        return self._pool.connection()

    def _columns(self, connection, table):
        rows = connection.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = %s AND table_schema = current_schema()",
            (table,),
        )
        return {row["column_name"] for row in rows}

    @staticmethod
    def _adapt(value):
        # PostgreSQL text cannot hold NUL characters.
        return value.replace("\x00", "") if isinstance(value, str) else _SQLBackend._adapt(value)

    def close(self):
        self._pool.close()


class MongoBackend(Backend):
    """MongoDB. The database name comes from the URL, by default ``autopromptix``."""

    def __init__(self, url: str, client: Any = None):
        try:
            import pymongo
        except ImportError as error:
            raise ImportError("MongoDB support needs: pip install pymongo") from error
        self._pymongo = pymongo
        self._client = client or pymongo.MongoClient(url, serverSelectionTimeoutMS=15000)
        self._db = self._client[urlsplit(url).path.strip("/") or "autopromptix"]
        for table in TABLES:
            self._db[table].create_index("id", unique=True)
        for table, names in UNIQUE.items():
            self._db[table].create_index([(name, 1) for name in names], unique=True)
        for table, name in INDEXES.items():
            self._db[table].create_index(name)

    def _next_ids(self, table: str, count: int) -> range:
        counter = self._db["counters"].find_one_and_update(
            {"_id": table},
            {"$inc": {"value": count}},
            upsert=True,
            return_document=self._pymongo.ReturnDocument.AFTER,
        )
        return range(counter["value"] - count + 1, counter["value"] + 1)

    def insert(self, tables):
        added = []
        try:
            # A single MongoDB server has no transactions, so undo by hand.
            for table, rows in tables.items():
                if rows:
                    ids = self._next_ids(table, len(rows))
                    added.append((table, list(ids)))
                    self._db[table].insert_many(
                        [
                            {"id": number, **dict.fromkeys(TABLES[table]),
                             **{k: int(v) if isinstance(v, bool) else v for k, v in row.items()}}
                            for number, row in zip(ids, rows)
                        ]  # fmt: skip
                    )
        except Exception as error:
            for table, ids in added:
                self._db[table].delete_many({"id": {"$in": ids}})
            if isinstance(error, self._pymongo.errors.BulkWriteError) and any(
                e.get("code") == 11000 for e in error.details.get("writeErrors", [])
            ):
                raise DuplicateError(str(error)) from error
            raise

    def find(self, table, where=None, columns=None, limit=None, offset=0):
        columns = tuple(columns or ())
        fields = {"_id": 0, **({name: 1 for name in columns} if columns else {})}
        cursor = self._db[table].find(where or {}, fields).sort("id", -1).skip(offset)
        # A document from before a column was added lacks it.
        empty = dict.fromkeys(columns or TABLES[table])
        return [{**empty, **row} for row in (cursor if limit is None else cursor.limit(limit))]

    def count(self, table, where=None):
        return self._db[table].count_documents(where or {})

    def average(self, table, column, where=None):
        stages = [{"$match": where or {}}, {"$group": {"_id": None, "n": {"$avg": f"${column}"}}}]
        rows = list(self._db[table].aggregate(stages))
        return rows[0]["n"] if rows else None

    def totals(self, table, by, sums, where=None, since=""):
        stages = [
            {"$match": {**(where or {}), "timestamp": {"$gte": since}}},
            {
                "$group": {
                    "_id": {name: f"${name}" for name in by},
                    **{name: {"$sum": f"${name}"} for name in sums},
                }
            },
        ]
        rows = self._db[table].aggregate(stages)
        # What a document lacks is also missing in "_id".
        return [
            {**{name: row["_id"].get(name) for name in by}, **{name: row[name] for name in sums}}
            for row in rows
        ]

    def distinct(self, table, column):
        return self._db[table].distinct(column)

    def update(self, table, where, values):
        return self._db[table].update_many(where, {"$set": values}).matched_count

    def delete(self, table, where):
        return self._db[table].delete_many(where).deleted_count

    def delete_before(self, table, timestamp):
        self._db[table].delete_many({"timestamp": {"$lt": timestamp}})

    def close(self):
        self._client.close()


_BACKENDS = {
    "postgresql": PostgresBackend,
    "postgres": PostgresBackend,
    "mongodb": MongoBackend,
    "mongodb+srv": MongoBackend,
}


def open_backend(url: str) -> Backend:
    """The backend for ``AUTOPROMPTIX_DATABASE_URL``."""
    scheme = url.partition("://")[0]
    factory = _BACKENDS.get(scheme) or plugins.get("storage", scheme)
    if factory is None:
        known = ", ".join([*_BACKENDS, *plugins.names("storage")])
        # Without the rest of the address, which can hold a password.
        raise ValueError(f"Unknown database '{scheme}'. Choose one of: {known}")
    return factory(url)
