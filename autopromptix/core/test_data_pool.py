"""Test data pools: named sets of inputs and expected outputs, stored as JSON."""

import copy
import csv
import hashlib
import io
import json
import math
import random
import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Collection, Iterator, Optional

import yaml

from .. import config
from .backends import DuplicateError
from .pool_history import PoolHistory, read_json, write_json
from .values import check_known, is_number, to_json

_SUFFIX = "_test_cases"
CASE_GROUPS = ("test_cases", "edge_cases", "negative_cases")
# The most important first. Unlike weights they do not change the score.
PRIORITIES = ("high", "normal", "low")
CASE_FIELDS = (
    "input", "expected_output", "description", "weight", "tags", "priority", "category", "type",
)  # fmt: skip


class PoolConflictError(ValueError):
    """Somebody else changed the same thing in the meantime."""


class NotInPoolError(ValueError):
    """The pool, the case or the version does not exist."""


@dataclass
class TestCase:
    """One input and the output expected for it."""

    __test__ = False

    id: str
    input: Any
    expected_output: Any = None
    weight: float = 1.0
    tags: list[str] = field(default_factory=list)
    description: str = ""
    priority: str = "normal"
    category: str = ""


def _check_case(case: TestCase):
    if not isinstance(case.id, str) or not case.id.strip():
        raise ValueError("The id of a case must be a text")
    if not is_number(case.weight) or not math.isfinite(case.weight):
        raise ValueError("weight must be a number")
    if case.weight <= 0:
        raise ValueError("weight must be greater than 0")
    if case.priority not in PRIORITIES:
        raise ValueError(f"priority must be one of {', '.join(PRIORITIES)}")
    if not isinstance(case.tags, list) or not all(isinstance(tag, str) for tag in case.tags):
        raise ValueError("tags must be a list of texts")
    if not isinstance(case.description, str) or not isinstance(case.category, str):
        raise ValueError("description and category must be texts")


def _check_group(name: Any):
    if name not in CASE_GROUPS:
        raise ValueError(f"case_type must be one of {', '.join(CASE_GROUPS)}")


@dataclass
class TestDataPool:
    """A named set of test cases, by default for the function of the same name."""

    __test__ = False

    name: str
    description: str = ""
    category: str = "general"
    test_cases: list[TestCase] = field(default_factory=list)
    edge_cases: list[TestCase] = field(default_factory=list)
    negative_cases: list[TestCase] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    # Set when the pool is stored. 0: it never was.
    version: int = 0
    # The file was edited by hand since that version.
    modified: bool = False

    @property
    def all_cases(self) -> list[TestCase]:
        """The cases of all three types."""
        return self.test_cases + self.edge_cases + self.negative_cases

    @property
    def total_cases(self) -> int:
        """How many cases there are."""
        return len(self.all_cases)

    def identity(self) -> dict[str, Any]:
        """Tells which content this is, for the report of a test run."""
        return {
            "name": self.name, "version": self.version, "modified": self.modified,
            "digest": _digest(self),
        }  # fmt: skip

    @property
    def average_weight(self) -> float:
        """The mean weight of the cases. 0 for an empty pool."""
        cases = self.all_cases
        return sum(case.weight for case in cases) / len(cases) if cases else 0.0

    def add_test_case(
        self,
        input_data: Any,
        expected_output: Any = None,
        description: str = "",
        weight: float = 1.0,
        tags: Optional[list[str]] = None,
        case_id: Optional[str] = None,
        case_type: str = "test_cases",
        priority: str = "normal",
        category: str = "",
    ) -> TestCase:
        """Add a case and return it. An id is generated unless one is given."""
        _check_group(case_type)
        taken = {case.id for case in self.all_cases}
        if case_id is None:
            case_id = self.free_id(taken)
        elif case_id in taken:
            raise ValueError(f"Case id already exists: {case_id}")
        case = TestCase(
            case_id, input_data, expected_output, weight, tags or [], description, priority,
            category,
        )  # fmt: skip
        _check_case(case)
        getattr(self, case_type).append(case)
        return case

    def free_id(self, taken: Collection[str]) -> str:
        """A new id in the style of the pool that is not in ``taken``."""
        number = len(taken) + 1
        while f"{self.name}_{number:03d}" in taken:
            number += 1
        return f"{self.name}_{number:03d}"

    def _locate(self, case_id: str) -> tuple[str, int]:
        for group in CASE_GROUPS:
            for index, case in enumerate(getattr(self, group)):
                if case.id == case_id:
                    return group, index
        raise NotInPoolError(f"The pool {self.name} has no case {case_id}")

    def update_test_case(self, case_id: str, changes: dict[str, Any]) -> TestCase:
        """Change fields of a case (see CASE_FIELDS) and return the new one."""
        check_known(changes, CASE_FIELDS, "fields of a case")
        group, index = self._locate(case_id)
        values = {name: value for name, value in changes.items() if name != "type"}
        new_group = changes.get("type", group)
        _check_group(new_group)
        case = replace(getattr(self, group)[index], **values)
        _check_case(case)
        if new_group == group:
            getattr(self, group)[index] = case
        else:
            del getattr(self, group)[index]
            getattr(self, new_group).append(case)
        return case

    def remove_test_case(self, case_id: str) -> TestCase:
        group, index = self._locate(case_id)
        return getattr(self, group).pop(index)

    def cases_by_id(self) -> dict[str, dict[str, Any]]:
        """Every case as a dict that also has its ``type``."""
        return {
            case.id: {**vars(case), "type": group}
            for group in CASE_GROUPS
            for case in getattr(self, group)
        }

    def get_cases_by_tag(self, tag: str) -> list[TestCase]:
        """The cases that have this tag."""
        return [case for case in self.all_cases if tag in case.tags]

    def get_cases_by_weight_range(self, min_weight: float, max_weight: float) -> list[TestCase]:
        """The cases with a weight between the two, both included."""
        return [case for case in self.all_cases if min_weight <= case.weight <= max_weight]

    def get_random_case(self, include_edge: bool = True, include_negative: bool = True) -> TestCase:
        """Pick a case at random, in proportion to the weights."""
        cases = list(self.test_cases)
        if include_edge:
            cases += self.edge_cases
        if include_negative:
            cases += self.negative_cases
        if not cases:
            raise ValueError("No test cases available")
        return random.choices(cases, weights=[case.weight for case in cases])[0]


def load_cases(source: Any) -> list[Any]:
    """The test cases of a decorator: a list, a function that returns one, or a file.

    Files are CSV with a column ``input``, JSON, JSON Lines or YAML.
    """
    if callable(source):
        source = source()
        if not isinstance(source, str):
            return list(source)
    if isinstance(source, str):
        return _read_cases(Path(source))
    if not isinstance(source, (list, tuple)):
        raise ValueError("test_cases must be a list, a function or the path of a file")
    return list(source)


def _read_cases(path: Path) -> list[Any]:
    kind = path.suffix.lower().lstrip(".")
    if kind not in CASE_FORMATS:
        raise ValueError(f"{path}: test cases are read from .csv, .json, .jsonl and .yaml files")
    cases = parse_cases(path.read_bytes().decode("utf-8-sig"), kind, str(path))
    if not isinstance(cases, list):
        raise ValueError(f"{path} must contain a list of test cases")
    return cases


CASE_FORMATS = ("csv", "json", "jsonl", "yaml", "yml")


def parse_cases(text: str, kind: str, source: str) -> Any:
    """What a file with test cases holds. ``source`` names it in error messages."""
    if kind == "csv":
        return _cases_from_csv(source, text)
    if kind == "jsonl":
        # Not splitlines(): it also splits at characters that JSON leaves in its strings.
        return [json.loads(line) for line in text.split("\n") if line.strip()]
    try:
        return json.loads(text) if kind == "json" else yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"{source}: {error}") from error


def _cases_from_csv(source: str, text: str) -> list[dict[str, Any]]:
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    if rows and "input" not in rows[0]:
        raise ValueError(f"{source} needs a column named input")
    cases = []
    for row in rows:
        # An empty field means that there is no value.
        case: dict[str, Any] = {name: value for name, value in row.items() if name and value}
        case["input"] = row["input"]
        # CSV only knows text. This column names the fields that are written as JSON.
        as_json = (case.pop("json_fields", None) or "").split(";")
        as_json = [name.strip() for name in as_json if name.strip() in case]
        if "tags" in case and "tags" not in as_json:
            case["tags"] = [tag.strip() for tag in case["tags"].split(";") if tag.strip()]
        for name in as_json:
            case[name] = json.loads(case[name])
        if "weight" in case:
            case["weight"] = float(case["weight"])
        cases.append(case)
    return cases


def _digest(pool: TestDataPool) -> str:
    """Identifies the content of a pool, whatever version it has."""
    defaults = {"weight": 1.0, "tags": [], "description": "", "priority": "normal", "category": "",
                "expected_output": None}  # fmt: skip

    def compact(case: TestCase) -> dict[str, Any]:
        # Without the defaults, so that a field added later does not change old pools.
        values = json.loads(to_json(asdict(case)))
        return {k: v for k, v in values.items() if k not in defaults or v != defaults[k]}

    content = {
        "description": pool.description,
        "category": pool.category,
        **{group: [compact(case) for case in getattr(pool, group)] for group in CASE_GROUPS},
    }
    text = json.dumps(content, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _to_data(pool: TestDataPool) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "function_name": pool.name,
        "description": pool.description,
        "category": pool.category,
        **{group: [asdict(case) for case in getattr(pool, group)] for group in CASE_GROUPS},
        "metadata": {
            "version": "1.0",
            "created_date": now,
            **pool.metadata,
            "updated_date": now,
            "total_cases": pool.total_cases,
            "average_weight": pool.average_weight,
            "pool_version": pool.version,
            "digest": _digest(pool),
        },
    }


def pool_from_data(name: str, data: dict[str, Any]) -> TestDataPool:
    """The pool in the content of a pool file."""
    known = TestCase.__dataclass_fields__
    groups = {
        group: [
            TestCase(**{key: value for key, value in case.items() if key in known})
            for case in data.get(group, [])
        ]
        for group in CASE_GROUPS
    }
    metadata = data.get("metadata", {})
    pool = TestDataPool(
        name=name,
        description=data.get("description", ""),
        category=data.get("category", "general"),
        metadata=metadata,
        **groups,
    )
    # Files from before there were versions count as the first one.
    version = metadata.get("pool_version")
    pool.version = version if isinstance(version, int) and version > 0 else 1
    digest = metadata.get("digest")
    pool.modified = digest is not None and digest != _digest(pool)
    return pool


def compare_pools(old: TestDataPool, new: TestDataPool) -> dict[str, Any]:
    """What differs between two states of a pool, case by case."""
    before, after = old.cases_by_id(), new.cases_by_id()
    changed = []
    for case_id in before.keys() & after.keys():
        fields = [f for f in CASE_FIELDS if before[case_id][f] != after[case_id][f]]
        if fields:
            changed.append(
                {
                    "id": case_id,
                    "fields": fields,
                    "before": before[case_id],
                    "after": after[case_id],
                }
            )
    return {
        "details": {
            name: {"before": getattr(old, name), "after": getattr(new, name)}
            for name in ("description", "category")
            if getattr(old, name) != getattr(new, name)
        },
        "added": [case for case_id, case in after.items() if case_id not in before],
        "removed": [case for case_id, case in before.items() if case_id not in after],
        "changed": sorted(changed, key=lambda change: change["id"]),
    }


class TestDataPoolManager:
    """Reads and writes pools, one JSON file per pool. Every change makes a new version."""

    __test__ = False

    def __init__(self, pools_dir: Optional[str] = None):
        self._pools_dir = pools_dir

    @property
    def pools_dir(self) -> Path:
        """Folder of the pool files."""
        return Path(self._pools_dir or config.pools_dir())

    def _path(self, name: str) -> Path:
        # The name becomes a file name and arrives from the HTTP API.
        if not isinstance(name, str) or not re.fullmatch(r"\w[\w\- ]{0,99}", name):
            raise ValueError(
                "Pool names may only contain letters, digits, spaces, '-' and '_' "
                "(at most 100 characters)"
            )
        return self.pools_dir / f"{name}{_SUFFIX}.json"

    def _history(self, name: str) -> PoolHistory:
        return PoolHistory(self.pools_dir, self._path(name).stem)

    def create_pool(
        self,
        pool: TestDataPool,
        *,
        replace: bool = True,
        author: Optional[str] = None,
        note: str = "",
    ) -> bool:
        """Write a pool, by default replacing one with the same name.

        To change a stored pool while others may do the same, use :meth:`edit`.
        """
        with self._history(pool.name).lock():
            if not replace and self._path(pool.name).exists():
                raise DuplicateError("Test data pool already exists")
            self._store(pool, author, note)
        return True

    @contextmanager
    def edit(
        self,
        name: str,
        *,
        author: Optional[str] = None,
        note: str = "",
        base_version: Optional[int] = None,
    ) -> Iterator[TestDataPool]:
        """Change a stored pool: ``with manager.edit("greet") as pool: ...``.

        Nobody else can change it inside the ``with`` block, and everything done
        there becomes one version, or nothing if there is an error.
        ``base_version`` is the version that the person making the change has
        seen. If somebody else changed the same case since then, the result is a
        PoolConflictError. Changes to other cases do not matter.
        """
        with self._edit_locked(name) as pool:
            before = copy.deepcopy(pool)
            yield pool
            if base_version is not None and base_version != before.version:
                self._check_conflicts(base_version, before, pool)
            self._store(pool, author, note)

    @contextmanager
    def _edit_locked(self, name: str) -> Iterator[TestDataPool]:
        self.require_pool(name)  # Without a pool there should be no lock file either.
        with self._history(name).lock():
            yield self.require_pool(name)

    def _check_conflicts(self, base_version: int, current: TestDataPool, wanted: TestDataPool):
        base = self.get_version(current.name, base_version)
        mine = compare_pools(current, wanted)
        touched = {case["id"] for case in mine["removed"] + mine["changed"]}
        if base is None:
            conflicts = touched | set(mine["details"])
        else:
            theirs = compare_pools(base["pool"], current)
            conflicts = touched & {case["id"] for case in theirs["added"] + theirs["changed"]}
            conflicts |= mine["details"].keys() & theirs["details"].keys()
        if conflicts:
            raise PoolConflictError(
                f"Somebody else changed {', '.join(sorted(conflicts))} in the meantime. The pool "
                f"is at version {current.version} now, you started from {base_version}. Load it "
                "again and repeat your change."
            )

    def _store(self, pool: TestDataPool, author: Optional[str], note: str):
        """Write the pool as the next version. The caller holds the lock."""
        history = self._history(pool.name)
        current = self.load_pool(pool.name)
        if current and not current.modified and _digest(current) == _digest(pool):
            pool.version, pool.modified = current.version, False
            return
        latest = self._keep_current(history, current)
        pool.version, pool.modified = latest + 1, False
        self._write_version(history, pool, author, note)
        write_json(self._path(pool.name), _to_data(pool))

    def _keep_current(self, history: PoolHistory, current: Optional[TestDataPool]) -> int:
        """Make sure that the present state is among the versions. Returns the last number."""
        latest = max(history.numbers(), default=0)
        if current is None:
            return latest
        kept = history.read(current.version)
        if kept is None and not current.modified:
            created = current.metadata.get("updated_date") or current.metadata.get("created_date")
            self._write_version(history, current, None, "", created)
            return max(latest, current.version)
        if current.modified or kept["digest"] != _digest(current):
            current.version = max(latest, current.version) + 1
            self._write_version(history, current, None, "Edited outside AutoPromptix")
            return current.version
        return latest

    @staticmethod
    def _write_version(
        history: PoolHistory,
        pool: TestDataPool,
        author: Optional[str],
        note: str,
        created: Optional[str] = None,
    ):
        data = _to_data(pool)
        history.write(
            pool.version,
            {
                "version": pool.version,
                "created": created or data["metadata"]["updated_date"],
                "author": author,
                "note": note,
                "digest": data["metadata"]["digest"],
                "pool": data,
            },
        )

    def load_pool(self, name: str) -> Optional[TestDataPool]:
        """Read a pool, or return None when there is none with this name."""
        data = read_json(self._path(name))
        return None if data is None else pool_from_data(name, data)

    def require_pool(self, name: str) -> TestDataPool:
        """Like :meth:`load_pool`, but an error when there is none."""
        pool = self.load_pool(name)
        if pool is None:
            deleted = " It was deleted, but its versions can be restored."
            kept = self._history(name).numbers()
            raise NotInPoolError(f"Test data pool not found: {name}.{deleted if kept else ''}")
        return pool

    def list_pools(self) -> list[str]:
        """The names of all pools, sorted."""
        return sorted(
            path.stem.removesuffix(_SUFFIX) for path in self.pools_dir.glob(f"*{_SUFFIX}.json")
        )

    def delete_pool(self, name: str, purge: bool = False) -> bool:
        """Delete a pool. Its versions stay and can be restored, unless ``purge`` is set."""
        path, history = self._path(name), self._history(name)
        if not path.exists() and not (purge and history.numbers()):
            return False
        with history.lock():
            existed = path.exists()
            if existed and not purge:
                self._keep_current(history, self.load_pool(name))
            path.unlink(missing_ok=True)
            if purge:
                history.forget()
        return existed or purge

    # Versions --------------------------------------------------------------

    def get_versions(self, name: str, limit: int = 50) -> list[dict[str, Any]]:
        """The newest versions first, without their cases. Also works for a deleted pool."""
        history = self._history(name)
        current = self.load_pool(name)
        numbers = history.numbers()
        if current and not current.modified and current.version not in numbers:
            numbers = sorted([*numbers, current.version])
        found = []
        for number in numbers[::-1][:limit]:
            version = self.get_version(name, number)
            if version:
                pool = version.pop("pool")
                found.append({**version, "total_cases": pool.total_cases})
        return found

    def get_version(self, name: str, number: int) -> Optional[dict[str, Any]]:
        """``version``, ``created``, ``author``, ``note`` and the ``pool`` as it was then."""
        entry = self._history(name).read(number)
        if entry:
            kept = {key: entry.get(key) for key in ("version", "created", "author", "note")}
            return {**kept, "pool": pool_from_data(name, entry["pool"])}
        current = self.load_pool(name)
        # A pool file from elsewhere, or from before there were versions.
        if current and current.version == number and not current.modified:
            created = current.metadata.get("updated_date") or current.metadata.get("created_date")
            return {
                "version": number, "created": created, "author": None, "note": "", "pool": current,
            }  # fmt: skip
        return None

    def _require_version(self, name: str, number: int) -> TestDataPool:
        version = self.get_version(name, number)
        if version is None:
            raise NotInPoolError(f"The pool {name} has no version {number}")
        return version["pool"]

    def compare_versions(self, name: str, old: int, new: Optional[int] = None) -> dict[str, Any]:
        """What changed between two versions. Without ``new``, up to the present state."""
        before = self._require_version(name, old)
        after = self.require_pool(name) if new is None else self._require_version(name, new)
        return compare_pools(before, after)

    def restore_version(
        self,
        name: str,
        number: int,
        *,
        author: Optional[str] = None,
        base_version: Optional[int] = None,
    ) -> TestDataPool:
        """Make an old version the present one, as a new version. Brings back deleted pools."""
        self._require_version(name, number)
        with self._history(name).lock():
            current = self.load_pool(name)
            if base_version is not None and current and current.version != base_version:
                raise PoolConflictError(
                    f"The pool is at version {current.version} now, not {base_version}. "
                    "Look at the newer changes first."
                )
            pool = self._require_version(name, number)
            self._store(pool, author, f"Restored version {number}")
        return pool

    # Single cases ----------------------------------------------------------

    def get_test_case(self, name: str, case_id: str) -> Optional[TestCase]:
        """One case of a stored pool, or None."""
        pool = self.load_pool(name)
        return next((case for case in pool.all_cases if case.id == case_id), None) if pool else None

    def add_test_case(
        self, name: str, test_case: TestCase, case_type: str = "test_cases"
    ) -> bool:
        """Add a case to a stored pool. Returns False when the pool does not exist."""
        if self.load_pool(name) is None:
            return False
        with self.edit(name) as pool:
            pool.add_test_case(
                test_case.input,
                test_case.expected_output,
                test_case.description,
                test_case.weight,
                test_case.tags,
                test_case.id,
                case_type,
                test_case.priority,
                test_case.category,
            )
        return True

    def get_statistics(self, name: str) -> dict[str, Any]:
        """Counts, average weight and tags of a stored pool. Empty when there is none."""
        pool = self.load_pool(name)
        if pool is None:
            return {}
        return {
            "total_cases": pool.total_cases,
            "test_cases": len(pool.test_cases),
            "edge_cases": len(pool.edge_cases),
            "negative_cases": len(pool.negative_cases),
            "average_weight": pool.average_weight,
            "categories": sorted({tag for case in pool.all_cases for tag in case.tags}),
        }
