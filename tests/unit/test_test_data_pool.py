import json

import pytest

from autopromptix.core import TestCase as Case
from autopromptix.core import TestDataPool as Pool
from autopromptix.core import TestDataPoolManager as Manager


@pytest.fixture
def manager(tmp_path):
    return Manager(str(tmp_path / "p"))


def test_round_trip(manager):
    pool = Pool("인사 pool", "Greetings", "chat")
    pool.add_test_case("hi", "hello", tags=["a"])
    pool.add_test_case({"x": 1}, None, "edge", 2.0, case_type="edge_cases")
    assert manager.create_pool(pool)

    loaded = manager.load_pool("인사 pool")
    assert loaded.all_cases == pool.all_cases
    assert (loaded.description, loaded.category) == ("Greetings", "chat")
    assert manager.list_pools() == ["인사 pool"]
    assert manager.get_statistics("인사 pool") == {
        "total_cases": 2, "test_cases": 1, "edge_cases": 1, "negative_cases": 0,
        "average_weight": 1.5, "categories": ["a"],
    }  # fmt: skip


def test_missing_pools(manager):
    assert manager.list_pools() == []
    assert manager.load_pool("x") is None
    assert manager.delete_pool("x") is False
    assert manager.get_statistics("x") == {}
    assert manager.get_test_case("x", "1") is None
    assert manager.add_test_case("x", Case("1", "in")) is False


def test_adding_to_a_stored_pool(manager):
    manager.create_pool(Pool("p"))
    assert manager.add_test_case("p", Case("1", "in", "out"))
    assert manager.get_test_case("p", "1").expected_output == "out"
    with pytest.raises(ValueError, match="already exists"):
        manager.add_test_case("p", Case("1", "in"))
    assert manager.delete_pool("p")
    assert manager.list_pools() == []


@pytest.mark.parametrize("name", ["../x", "a/b", "a\\b", "", ".hidden", "x" * 101, None, 5])
def test_unsafe_names_are_refused(manager, name):
    with pytest.raises(ValueError, match="Pool names"):
        manager.load_pool(name)


def test_generated_ids_skip_taken_ones():
    pool = Pool("p", test_cases=[Case("p_002", "x")])
    assert pool.add_test_case("y").id == "p_003"


def test_invalid_cases():
    with pytest.raises(ValueError, match="case_type"):
        Pool("p").add_test_case("x", case_type="other")
    with pytest.raises(ValueError, match="weight"):
        Pool("p").add_test_case("x", weight=0)


def test_selection():
    pool = Pool("p")
    assert pool.average_weight == 0
    with pytest.raises(ValueError):
        pool.get_random_case()
    light = pool.add_test_case("a", tags=["t"], weight=0.5)
    edge = pool.add_test_case("b", weight=3, case_type="edge_cases")
    negative = pool.add_test_case("c", weight=2, case_type="negative_cases")
    assert pool.get_cases_by_tag("t") == [light]
    assert pool.get_cases_by_weight_range(1, 5) == [edge, negative]
    assert pool.get_random_case(include_edge=False, include_negative=False) is light
    assert pool.get_random_case() in pool.all_cases


def test_unknown_fields_in_a_file_are_ignored(manager):
    manager.pools_dir.mkdir()
    case = {"id": "1", "input": "a", "future_field": 1}
    (manager.pools_dir / "p_test_cases.json").write_text(json.dumps({"test_cases": [case]}))
    assert manager.load_pool("p").all_cases == [Case("1", "a")]
