"""Test data pools: named sets of inputs and expected outputs, stored as JSON."""

import csv
import json
import os
import random
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from .. import config
from .values import to_json

_SUFFIX = "_test_cases"
CASE_GROUPS = ("test_cases", "edge_cases", "negative_cases")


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

    @property
    def all_cases(self) -> list[TestCase]:
        """The cases of all three types."""
        return self.test_cases + self.edge_cases + self.negative_cases

    @property
    def total_cases(self) -> int:
        """How many cases there are."""
        return len(self.all_cases)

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
    ) -> TestCase:
        """Add a case and return it. An id is generated unless one is given."""
        if case_type not in CASE_GROUPS:
            raise ValueError(f"case_type must be one of {', '.join(CASE_GROUPS)}")
        if weight <= 0:
            raise ValueError("weight must be greater than 0")
        taken = {case.id for case in self.all_cases}
        if case_id is None:
            number = len(taken) + 1
            while f"{self.name}_{number:03d}" in taken:
                number += 1
            case_id = f"{self.name}_{number:03d}"
        elif case_id in taken:
            raise ValueError(f"Case id already exists: {case_id}")
        case = TestCase(case_id, input_data, expected_output, weight, tags or [], description)
        getattr(self, case_type).append(case)
        return case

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
    kind = path.suffix.lower()
    if kind not in (".csv", ".json", ".jsonl", ".yaml", ".yml"):
        raise ValueError(f"{path}: test cases are read from .csv, .json, .jsonl and .yaml files")
    text = path.read_text(encoding="utf-8-sig")
    if kind == ".csv":
        return _cases_from_csv(path, text)
    if kind == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    try:
        cases = json.loads(text) if kind == ".json" else yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(cases, list):
        raise ValueError(f"{path} must contain a list of test cases")
    return cases


def _cases_from_csv(path: Path, text: str) -> list[dict[str, Any]]:
    rows = list(csv.DictReader(text.splitlines(keepends=True)))
    if rows and "input" not in rows[0]:
        raise ValueError(f"{path} needs a column named input")
    cases = []
    for row in rows:
        # An empty field means that there is no value.
        case = {name: value for name, value in row.items() if name and value}
        case["input"] = row["input"]
        if "weight" in case:
            case["weight"] = float(case["weight"])
        if "tags" in case:
            case["tags"] = [tag.strip() for tag in case["tags"].split(";")]
        cases.append(case)
    return cases


class TestDataPoolManager:
    """Reads and writes pools, one JSON file per pool."""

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

    def create_pool(self, pool: TestDataPool) -> bool:
        """Write a pool, replacing one with the same name."""
        path = self._path(pool.name)
        data = {
            "function_name": pool.name,
            "description": pool.description,
            "category": pool.category,
            **{group: [asdict(case) for case in getattr(pool, group)] for group in CASE_GROUPS},
            "metadata": {
                "version": "1.0",
                "created_date": datetime.now(timezone.utc).isoformat(),
                **pool.metadata,
                "total_cases": pool.total_cases,
                "average_weight": pool.average_weight,
            },
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replace in one step so that a reader never sees half a file.
        temporary = path.with_suffix(".tmp")
        temporary.write_text(to_json(data, indent=2), encoding="utf-8")
        os.replace(temporary, path)
        return True

    def load_pool(self, name: str) -> Optional[TestDataPool]:
        """Read a pool, or return None when there is none with this name."""
        path = self._path(name)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        known = TestCase.__dataclass_fields__
        groups = {
            group: [
                TestCase(**{key: value for key, value in case.items() if key in known})
                for case in data.get(group, [])
            ]
            for group in CASE_GROUPS
        }
        return TestDataPool(
            name=name,
            description=data.get("description", ""),
            category=data.get("category", "general"),
            metadata=data.get("metadata", {}),
            **groups,
        )

    def list_pools(self) -> list[str]:
        """The names of all pools, sorted."""
        return sorted(
            path.stem.removesuffix(_SUFFIX) for path in self.pools_dir.glob(f"*{_SUFFIX}.json")
        )

    def delete_pool(self, name: str) -> bool:
        """Delete a pool. Returns False when there is none with this name."""
        path = self._path(name)
        if not path.exists():
            return False
        path.unlink()
        return True

    def get_test_case(self, name: str, case_id: str) -> Optional[TestCase]:
        """One case of a stored pool, or None."""
        pool = self.load_pool(name)
        return next((case for case in pool.all_cases if case.id == case_id), None) if pool else None

    def add_test_case(
        self, name: str, test_case: TestCase, case_type: str = "test_cases"
    ) -> bool:
        """Add a case to a stored pool. Returns False when the pool does not exist."""
        pool = self.load_pool(name)
        if pool is None:
            return False
        pool.add_test_case(
            test_case.input,
            test_case.expected_output,
            test_case.description,
            test_case.weight,
            test_case.tags,
            test_case.id,
            case_type,
        )
        return self.create_pool(pool)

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
