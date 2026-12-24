"""Editing pools, their versions, and several people at the same time."""

import json
import subprocess
import sys
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from autopromptix.core import NotInPoolError, PoolConflictError, pool_history
from autopromptix.core import TestDataPool as Pool
from autopromptix.core import TestDataPoolManager as Manager
from autopromptix.core.backends import DuplicateError

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def manager(tmp_path):
    return Manager(str(tmp_path / "p"))


@pytest.fixture
def stored(manager):
    pool = Pool("greet")
    pool.add_test_case("a", "A", case_id="1")
    pool.add_test_case("b", "B", case_id="2")
    manager.create_pool(pool, author="ann", note="first")
    return manager


def pool_file(manager, name="greet"):
    return manager.pools_dir / f"{name}_test_cases.json"


def edit_by_hand(manager, change):
    path = pool_file(manager)
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


# Cases ---------------------------------------------------------------------------


def test_changing_and_removing_a_case():
    pool = Pool("p")
    pool.add_test_case("x", case_id="1", priority="high", category="names")
    case = pool.update_test_case("1", {"input": 5, "type": "edge_cases", "weight": 2})
    assert (case.input, case.weight, case.priority, case.category) == (5, 2, "high", "names")
    assert pool.test_cases == [] and pool.edge_cases == [case]
    assert pool.remove_test_case("1") is case
    for action in (lambda: pool.update_test_case("1", {}), lambda: pool.remove_test_case("1")):
        with pytest.raises(NotInPoolError, match="has no case 1"):
            action()


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"weight": 0}, "greater than 0"),
        ({"weight": float("nan")}, "must be a number"),
        ({"weight": True}, "must be a number"),
        ({"priority": "urgent"}, "priority"),
        ({"tags": "a"}, "tags"),
        ({"tags": [1]}, "tags"),
        ({"category": None}, "category"),
        ({"type": "other"}, "case_type"),
        ({"id": "2"}, "Unknown fields"),
    ],
)
def test_invalid_changes_leave_the_case_alone(changes, message):
    pool = Pool("p")
    case = pool.add_test_case("x", case_id="1")
    with pytest.raises(ValueError, match=message):
        pool.update_test_case("1", changes)
    assert pool.all_cases == [case]


# Versions ------------------------------------------------------------------------


def test_every_change_makes_a_version(stored):
    with stored.edit("greet", author="bob", note="typo") as pool:
        pool.update_test_case("1", {"expected_output": "AA"})
    assert pool.version == 2
    with stored.edit("greet") as pool:
        pool.remove_test_case("2")
        pool.add_test_case("c", case_id="3")
        pool.description = "Letters"

    versions = stored.get_versions("greet")
    assert [(v["version"], v["author"], v["note"], v["total_cases"]) for v in versions] == [
        (3, None, "", 2), (2, "bob", "typo", 2), (1, "ann", "first", 2),
    ]  # fmt: skip
    assert stored.get_versions("greet", limit=1) == versions[:1]

    changes = stored.compare_versions("greet", 1)
    assert [case["id"] for case in changes["added"]] == ["3"]
    assert [case["id"] for case in changes["removed"]] == ["2"]
    assert [(c["id"], c["fields"]) for c in changes["changed"]] == [("1", ["expected_output"])]
    assert changes["details"] == {"description": {"before": "", "after": "Letters"}}
    assert stored.compare_versions("greet", 1, 1)["changed"] == []

    pool = stored.restore_version("greet", 1, author="ann")
    assert (pool.version, [case.id for case in pool.all_cases]) == (4, ["1", "2"])
    assert stored.get_versions("greet")[0]["note"] == "Restored version 1"
    with pytest.raises(NotInPoolError, match="no version 9"):
        stored.restore_version("greet", 9)


def test_nothing_changed_makes_no_version(stored):
    with stored.edit("greet") as pool:
        pool.update_test_case("1", {"expected_output": "A"})
    assert stored.create_pool(stored.load_pool("greet"))
    assert stored.load_pool("greet").version == 1


def test_an_error_changes_nothing(stored):
    with pytest.raises(NotInPoolError):
        with stored.edit("greet") as pool:
            pool.remove_test_case("1")
            pool.remove_test_case("9")
    assert len(stored.load_pool("greet").all_cases) == 2
    assert len(stored.get_versions("greet")) == 1


def test_files_from_before_there_were_versions(manager):
    manager.pools_dir.mkdir()
    data = {
        "test_cases": [{"id": "1", "input": "a", "weight": 2, "tags": ["t"]}],
        "metadata": {"version": "1.0", "created_date": "2025-07-30T18:45:31", "created_by": "me"},
    }
    pool_file(manager).write_text(json.dumps(data))
    pool = manager.load_pool("greet")
    assert (pool.version, pool.modified, pool.all_cases[0].priority) == (1, False, "normal")
    assert [v["version"] for v in manager.get_versions("greet")] == [1]
    assert not (manager.pools_dir / ".history").exists()  # Reading writes nothing.

    with manager.edit("greet") as pool:
        pool.add_test_case("b")
    first = manager.get_version("greet", 1)
    assert (first["created"], first["pool"].total_cases) == ("2025-07-30T18:45:31", 1)
    assert manager.load_pool("greet").version == 2
    assert manager.load_pool("greet").metadata["created_by"] == "me"


def test_a_file_edited_by_hand_is_noticed_and_kept(stored):
    edit_by_hand(stored, lambda data: data["test_cases"][0].update(input="by hand"))
    pool = stored.load_pool("greet")
    assert (pool.version, pool.modified) == (1, True)

    with stored.edit("greet", note="later") as pool:
        pool.remove_test_case("2")
    versions = stored.get_versions("greet")
    assert [v["note"] for v in versions] == ["later", "Edited outside AutoPromptix", "first"]
    assert stored.get_version("greet", 2)["pool"].all_cases[0].input == "by hand"
    assert stored.get_version("greet", 1)["pool"].all_cases[0].input == "a"
    assert not stored.load_pool("greet").modified


def test_a_file_from_another_branch_does_not_overwrite_history(stored, tmp_path):
    """Two branches both made a version 2. Git then brings in the other one."""
    other = Manager(str(tmp_path / "other"))
    other.create_pool(Pool("greet"))
    for manager, text in ((stored, "mine"), (other, "theirs")):
        with manager.edit("greet") as pool:
            pool.add_test_case(text, case_id=text)
    pool_file(stored).write_bytes(pool_file(other).read_bytes())
    with stored.edit("greet") as pool:
        pool.description = "both"
    assert pool.version == 4
    assert "mine" in stored.get_version("greet", 2)["pool"].cases_by_id()
    assert "theirs" in stored.get_version("greet", 3)["pool"].cases_by_id()


def test_a_deleted_pool_can_be_restored(stored):
    assert stored.delete_pool("greet")
    assert stored.list_pools() == []
    assert not stored.delete_pool("greet")
    with pytest.raises(NotInPoolError, match="can be restored"):
        with stored.edit("greet"):
            pass
    assert stored.restore_version("greet", 1).total_cases == 2

    # A new pool of the same name goes on counting, so that no number means two things.
    stored.delete_pool("greet")
    stored.create_pool(Pool("greet"))
    assert stored.load_pool("greet").version == 3


def test_purging_deletes_the_versions(stored):
    assert stored.delete_pool("greet", purge=True)
    assert stored.get_versions("greet") == []
    with pytest.raises(NotInPoolError, match="not found: greet.$"):
        stored.require_pool("greet")
    stored.create_pool(Pool("greet"))
    stored.delete_pool("greet")
    assert stored.delete_pool("greet", purge=True)  # Also what an earlier deletion left.
    assert not stored.delete_pool("greet", purge=True)


# Several people ------------------------------------------------------------------


def test_changes_at_the_same_time_are_all_kept(stored):
    def add(number):
        with Manager(str(stored.pools_dir)).edit("greet", author=f"p{number}") as pool:
            pool.add_test_case(number, case_id=f"n{number}")

    def read(_):
        return stored.load_pool("greet").total_cases

    with ThreadPoolExecutor(8) as threads:
        list(threads.map(lambda job: job[0](job[1]), [(add, n) for n in range(12)]
                         + [(read, n) for n in range(40)]))  # fmt: skip
    pool = stored.load_pool("greet")
    assert {f"n{n}" for n in range(12)} <= set(pool.cases_by_id())
    assert pool.version == 13
    assert [v["version"] for v in stored.get_versions("greet")] == list(range(13, 0, -1))


def test_changes_by_other_programs_are_all_kept(stored):
    script = textwrap.dedent(
        """
        import sys
        from autopromptix.core import TestDataPoolManager
        for number in range(5):
            with TestDataPoolManager(sys.argv[1]).edit("greet") as pool:
                pool.add_test_case(number, case_id=f"{sys.argv[2]}-{number}")
        """
    )
    command = [sys.executable, "-c", script, str(stored.pools_dir)]
    programs = [subprocess.Popen([*command, name], cwd=ROOT) for name in ("x", "y")]
    assert [program.wait(timeout=60) for program in programs] == [0, 0]
    pool = stored.load_pool("greet")
    assert (pool.total_cases, pool.version) == (12, 11)


def test_the_same_case_changed_by_two_people(stored):
    """Both opened version 1. The second one must not silently undo the first one's work."""
    with stored.edit("greet", base_version=1) as pool:
        pool.update_test_case("1", {"expected_output": "from ann"})
    with pytest.raises(PoolConflictError, match="Somebody else changed 1 .* version 2 now"):
        with stored.edit("greet", base_version=1) as pool:
            pool.update_test_case("1", {"expected_output": "from bob"})
    with pytest.raises(PoolConflictError):
        with stored.edit("greet", base_version=1) as pool:
            pool.remove_test_case("1")
    assert stored.get_test_case("greet", "1").expected_output == "from ann"

    with stored.edit("greet", base_version=1) as pool:  # Another case is no problem.
        pool.update_test_case("2", {"expected_output": "from bob"})
        pool.add_test_case("new")
    assert pool.version == 3
    with stored.edit("greet", base_version=3) as pool:
        pool.update_test_case("1", {"expected_output": "agreed"})


def test_the_description_changed_by_two_people(stored):
    with stored.edit("greet", base_version=1) as pool:
        pool.description = "ann"
    with stored.edit("greet", base_version=1) as pool:
        pool.category = "other"
    with pytest.raises(PoolConflictError, match="description"):
        with stored.edit("greet", base_version=1) as pool:
            pool.description = "bob"


def test_an_unknown_base_version_is_a_conflict(stored):
    with pytest.raises(PoolConflictError):
        with stored.edit("greet", base_version=7) as pool:
            pool.remove_test_case("1")


def test_restoring_over_newer_changes(stored):
    with stored.edit("greet") as pool:
        pool.remove_test_case("1")
    with pytest.raises(PoolConflictError, match="at version 2 now, not 1"):
        stored.restore_version("greet", 1, base_version=1)
    assert stored.restore_version("greet", 1, base_version=2).version == 3


def test_two_people_create_the_same_pool(manager):
    def create(author):
        try:
            return manager.create_pool(Pool("p"), replace=False, author=author)
        except DuplicateError:
            return False

    with ThreadPoolExecutor(4) as threads:
        assert sorted(threads.map(create, "abcd")) == [False, False, False, True]


def test_a_lock_that_is_never_released(stored, monkeypatch):
    monkeypatch.setattr(pool_history, "LOCK_SECONDS", 0.1)
    with stored.edit("greet"):
        with pytest.raises(TimeoutError, match="another program"):
            with stored.edit("greet"):
                pass


# Names ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["../x", "..", "a/b", "a\\b", "", ".history", "C:x", "x\n", None])
def test_names_cannot_leave_the_folder(manager, tmp_path, name):
    actions = [
        lambda: manager.create_pool(Pool(name)),
        lambda: manager.require_pool(name),
        lambda: manager.delete_pool(name, purge=True),
        lambda: manager.get_versions(name),
        lambda: manager.get_version(name, 1),
        lambda: manager.compare_versions(name, 1, 2),
        lambda: manager.restore_version(name, 1),
        lambda: manager.edit(name).__enter__(),
    ]
    for action in actions:
        with pytest.raises(ValueError, match="Pool names"):
            action()
    assert list(tmp_path.iterdir()) == []
