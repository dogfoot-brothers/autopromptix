"""Test data pools: cases, files, quality, proposals and versions."""

from typing import Any, Optional
from urllib.parse import quote

from flask import Response, abort, jsonify, request

from ..core import NotInPoolError, check_pool, pool_assistant, test_data_manager
from ..core.pool_files import EXPORT_FORMATS, add_case, export_pool, import_file
from ..core.pool_quality import MIN_CASES
from ..core.pool_templates import describe_templates, fill_from_template
from ..core.test_data_pool import CASE_FIELDS, TestDataPool
from ..core.values import check_known, is_number
from .common import api, body, integer, record, username

MAX_CHANGES = 1000


def _describe_pool(pool: TestDataPool) -> dict[str, Any]:
    return {
        "name": pool.name,
        "description": pool.description,
        "category": pool.category,
        "version": pool.version,
        # The file was edited by hand since that version.
        "modified": pool.modified,
        "stats": test_data_manager.get_statistics(pool.name),
    }


def _with_cases(pool: TestDataPool) -> dict[str, Any]:
    return {
        "name": pool.name,
        "description": pool.description,
        "category": pool.category,
        "test_cases": [{"id": id, **case} for id, case in pool.cases_by_id().items()],
    }


def _clean(data: Any) -> Any:
    """An empty field in the web form means that nothing is expected."""
    if isinstance(data, dict) and data.get("expected_output") == "":
        return {**data, "expected_output": None}
    return data


def _text(data: dict[str, Any], name: str) -> str:
    value = data.get(name)
    if value is not None and not isinstance(value, str):
        abort(400, f"{name} must be a text")
    return value or ""


def _items(data: dict[str, Any], name: str) -> list[Any]:
    value = data.get(name) or []
    if not isinstance(value, list) or len(value) > MAX_CHANGES:
        abort(400, f"{name} must be a list of at most {MAX_CHANGES} entries")
    return value


def _base_version(data: dict[str, Any]) -> Optional[int]:
    """The version that the person had on the screen."""
    value = data.get("base_version")
    if value is not None and (not is_number(value) or value != int(value)):
        abort(400, "base_version must be a whole number")
    return value


def _edit(name: str, data: dict[str, Any], note: str = ""):
    return test_data_manager.edit(
        name,
        author=username(),
        note=_text(data, "note") or note,
        base_version=_base_version(data),
    )


def _update(pool: TestDataPool, case_id: str, data: dict[str, Any]):
    empty = {"description": "", "category": "", "tags": [], "priority": "normal"}
    changes = {k: empty.get(k) if v is None else v for k, v in _clean(data).items()}
    return pool.update_test_case(case_id, changes)


@api.get("/test-pools")
def list_pools():
    pools = [
        _describe_pool(test_data_manager.require_pool(name))
        for name in test_data_manager.list_pools()
    ]
    return jsonify({"pools": pools, "total": len(pools)})


@api.get("/pool-templates")
def list_pool_templates():
    """Ready-made cases for common tasks, to start a pool with."""
    return jsonify({"templates": describe_templates()})


@api.get("/test-pools/<name>")
def get_pool(name):
    pool = test_data_manager.require_pool(name)
    return jsonify({**_describe_pool(pool), **_with_cases(pool)})


@api.post("/test-pools")
def create_pool():
    """Create a pool, optionally with the cases of a template."""
    data = body()
    name = data.get("name")
    if not name:
        abort(400, "Pool name is required")
    if test_data_manager.load_pool(name):
        abort(409, "Test data pool already exists")
    cases = data.get("test_cases") or []
    if not isinstance(cases, list):
        abort(400, "test_cases must be a list")
    pool = TestDataPool(name, _text(data, "description"), _text(data, "category") or "general")
    template = _text(data, "template")
    if template:
        fill_from_template(pool, template)
    for case in cases:
        add_case(pool, _clean(case))
    note = f"Created from the template {template}" if template else "Created"
    test_data_manager.create_pool(pool, replace=False, author=username(), note=note)
    record("pool.created", name)
    return jsonify({"message": "Test data pool created", "pool": _describe_pool(pool)}), 201


@api.patch("/test-pools/<name>")
def change_pool(name):
    """Change a pool's description or category."""
    data = body()
    check_known(data, ("description", "category", "note", "base_version"), "fields of a pool")
    with _edit(name, data, "Details changed") as pool:
        if "description" in data:
            pool.description = _text(data, "description")
        if "category" in data:
            pool.category = _text(data, "category") or "general"
    record("pool.changed", name, "details")
    return jsonify(_describe_pool(pool))


@api.delete("/test-pools/<name>")
def delete_pool(name):
    """Delete a pool. Its versions can be restored, unless purge=true deletes them too."""
    purge = request.args.get("purge") == "true"
    if not test_data_manager.delete_pool(name, purge):
        abort(404, "Test data pool not found")
    record("pool.deleted", name, "with all versions" if purge else "")
    return jsonify({"message": "Test data pool deleted", "pool_name": name})


# Cases ----------------------------------------------------------------------


@api.post("/test-pools/<name>/cases")
def add_pool_case(name):
    data = body()
    with _edit(name, {}, "Case added") as pool:
        case = add_case(pool, _clean(data))
    record("pool.changed", name, "case added")
    return jsonify(vars(case)), 201


@api.patch("/test-pools/<name>/cases/<path:case_id>")
def change_pool_case(name, case_id):
    """Change fields of a case. Fields that are not sent stay as they are."""
    data = body()
    check_known(data, (*CASE_FIELDS, "note", "base_version"), "fields of a case")
    changes = {key: value for key, value in data.items() if key in CASE_FIELDS}
    with _edit(name, data, f"Changed {case_id}") as pool:
        _update(pool, case_id, changes)
    record("pool.changed", name, f"case {case_id} changed")
    return jsonify({"id": case_id, **pool.cases_by_id()[case_id]})


@api.delete("/test-pools/<name>/cases/<path:case_id>")
def delete_pool_case(name, case_id):
    base = integer("base_version", 1, 10**9) if "base_version" in request.args else None
    with _edit(name, {"base_version": base}, f"Deleted {case_id}") as pool:
        pool.remove_test_case(case_id)
    record("pool.changed", name, f"case {case_id} deleted")
    return jsonify({"message": "Test case deleted", "id": case_id})


@api.post("/test-pools/<name>/changes")
def change_pool_cases(name):
    """Add, update and remove several cases at once.

    All of it becomes one version, or nothing if one change is not possible.
    """
    data = body()
    check_known(data, ("add", "update", "remove", "note", "base_version"), "fields")
    added, updated, removed = (_items(data, kind) for kind in ("add", "update", "remove"))
    if not all(isinstance(item, dict) and isinstance(item.get("id"), str) for item in updated):
        abort(400, "Every entry of update must be an object with the id of a case")
    if not all(isinstance(item, str) for item in removed):
        abort(400, "remove must be a list of case ids")
    summary = ", ".join(
        f"{len(items)} {label}"
        for items, label in ((added, "added"), (updated, "changed"), (removed, "deleted"))
        if items
    )
    with _edit(name, data, f"Cases: {summary or 'nothing'}") as pool:
        for case_id in removed:
            pool.remove_test_case(case_id)
        for item in updated:
            _update(pool, item["id"], {k: v for k, v in item.items() if k != "id"})
        for item in added:
            add_case(pool, _clean(item))
    record("pool.changed", name, f"cases: {summary or 'nothing'}")
    return jsonify({**_describe_pool(pool), **_with_cases(pool)})


# Files ----------------------------------------------------------------------


@api.get("/test-pools/<name>/export")
def export_test_pool(name):
    """The pool as a file: json (complete), or its cases as jsonl, yaml or csv."""
    pool = test_data_manager.require_pool(name)
    format = request.args.get("format", "json")
    text = export_pool(pool, format)
    response = Response(text, mimetype=EXPORT_FORMATS[format])
    # Names can hold any letters, but HTTP headers cannot. Hence this form (RFC 6266).
    response.headers["Content-Disposition"] = (
        f"attachment; filename*=UTF-8''{quote(name, safe='')}.{format}"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@api.post("/test-pools/<name>/import")
def import_test_pool(name):
    """Put the cases of a file into a pool, which is created if it does not exist.

    A case with the id of an existing one takes its place. With "replace" the
    pool holds only the cases of the file afterwards.
    """
    data = body()
    content, format = data.get("content"), data.get("format")
    if not isinstance(content, str) or not isinstance(format, str):
        abort(400, "content and format are required and must be texts")
    if not isinstance(data.get("replace", False), bool):
        abort(400, "replace must be true or false")
    pool, result = import_file(
        test_data_manager,
        name,
        content,
        format.lower(),
        replace=data.get("replace", False),
        author=username(),
        note=_text(data, "note"),
        base_version=_base_version(data),
    )
    record("pool.changed", name, f"{sum(result.values())} cases imported")
    return jsonify({**result, "pool": _describe_pool(pool)})


# Quality and proposals ------------------------------------------------------


@api.get("/test-pools/<name>/quality")
def pool_quality(name):
    """Duplicates, contradictions, missing outputs and other weaknesses of the cases."""
    pool = test_data_manager.require_pool(name)
    issues = check_pool(pool, integer("min_cases", MIN_CASES, 10_000))
    return jsonify({"issues": issues, "version": pool.version})


@api.post("/test-pools/<name>/quality")
def check_outputs(name):
    """Let the LLM look for wrong expected outputs, and for cases that test the same."""
    data = body(required=False)
    check_known(data, ("function_id",), "settings")
    pool = test_data_manager.require_pool(name)
    return _propose(pool_assistant.check_outputs, pool, _text(data, "function_id") or None)


@api.post("/test-pools/<name>/prioritize")
def prioritize_cases(name):
    """Propose priorities from recorded runs. Nothing is stored: send the good ones to /changes."""
    data = body(required=False)
    check_known(data, ("overwrite",), "settings")
    if not isinstance(data.get("overwrite", False), bool):
        abort(400, "overwrite must be true or false")
    pool = test_data_manager.require_pool(name)
    return _propose(pool_assistant.prioritize, pool, data.get("overwrite", False))


@api.post("/test-pools/<name>/generate")
def generate_cases(name):
    """Let the LLM propose new cases. Nothing is stored: send the good ones to /changes."""
    data = body(required=False)
    check_known(data, ("count", "function_id", "instructions"), "settings")
    count = data.get("count", 10)
    if not isinstance(count, int) or isinstance(count, bool):
        abort(400, "count must be a whole number")
    pool = test_data_manager.require_pool(name)
    return _propose(
        pool_assistant.generate,
        pool,
        count,
        _text(data, "function_id") or None,
        _text(data, "instructions"),
    )


@api.post("/test-pools/<name>/from-calls")
def cases_from_calls(name):
    """Propose cases from recorded calls. Nothing is stored: send the good ones to /changes."""
    data = body(required=False)
    check_known(data, ("count", "function_id", "only_failed"), "settings")
    count, only_failed = data.get("count", 10), data.get("only_failed", False)
    if not isinstance(count, int) or isinstance(count, bool):
        abort(400, "count must be a whole number")
    if not isinstance(only_failed, bool):
        abort(400, "only_failed must be true or false")
    pool = test_data_manager.require_pool(name)
    return _propose(
        pool_assistant.from_calls, pool, count, _text(data, "function_id") or None, only_failed
    )


@api.post("/test-pools/<name>/classify")
def classify_cases(name):
    """Propose categories and tags. Nothing is stored: send the good ones to /changes."""
    data = body(required=False)
    check_known(data, ("method", "overwrite"), "settings")
    if not isinstance(data.get("overwrite", False), bool):
        abort(400, "overwrite must be true or false")
    pool = test_data_manager.require_pool(name)
    return _propose(
        pool_assistant.classify, pool, _text(data, "method") or "auto", data.get("overwrite", False)
    )


def _propose(action, pool: TestDataPool, *arguments: Any):
    try:
        proposal = action(pool, *arguments)
    except RuntimeError as error:
        abort(502, str(error))
    except ImportError as error:
        abort(501, str(error))
    return jsonify({**proposal, "version": pool.version})


# Versions -------------------------------------------------------------------


@api.get("/test-pools/<name>/versions")
def list_pool_versions(name):
    """The newest versions first. Also for a deleted pool, whose current version is null."""
    versions = test_data_manager.get_versions(name, integer("limit", 50, 500))
    pool = test_data_manager.load_pool(name)
    if pool is None and not versions:
        raise NotInPoolError(f"Test data pool not found: {name}")
    return jsonify(
        {
            "current": pool.version if pool else None,
            "modified": bool(pool and pool.modified),
            "versions": versions,
        }
    )


@api.get("/test-pools/<name>/versions/<int:number>")
def get_pool_version(name, number):
    version = test_data_manager.get_version(name, number)
    if version is None:
        abort(404, f"The pool {name} has no version {number}")
    return jsonify({**version, "pool": _with_cases(version["pool"])})


@api.get("/test-pools/<name>/versions/compare")
def compare_pool_versions(name):
    """What changed from one version to another, by default to the present state."""
    old = integer("from", 1, 10**9)
    new = integer("to", 1, 10**9) if "to" in request.args else None
    return jsonify({"from": old, "to": new, **test_data_manager.compare_versions(name, old, new)})


@api.post("/test-pools/<name>/versions/<int:number>/restore")
def restore_pool_version(name, number):
    """Make an old version the present one. It becomes a new version, so nothing is lost."""
    data = body(required=False)
    pool = test_data_manager.restore_version(
        name, number, author=username(), base_version=_base_version(data)
    )
    record("pool.changed", name, f"version {number} restored")
    return jsonify({**_describe_pool(pool), **_with_cases(pool)})
