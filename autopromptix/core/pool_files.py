"""Moves test cases between pools and files."""

import csv
import io
import json
from typing import Any, Optional

import yaml

from .test_data_pool import (
    CASE_FIELDS,
    CASE_FORMATS,
    CASE_GROUPS,
    TestCase,
    TestDataPool,
    TestDataPoolManager,
    _to_data,
    parse_cases,
)
from .values import to_json, to_plain

EXPORT_FORMATS = {
    "json": "application/json",
    "jsonl": "application/x-ndjson",
    "yaml": "application/yaml",
    "csv": "text/csv",
}


def add_case(pool: TestDataPool, data: Any) -> TestCase:
    """Add a case that is a dict, as in a file or a request."""
    if not isinstance(data, dict) or "input" not in data:
        raise ValueError("Every test case must be an object with an 'input'")
    weight = data.get("weight")
    case_id = data.get("id")
    return pool.add_test_case(
        data["input"],
        data.get("expected_output", data.get("expected")),
        data.get("description") or "",
        1.0 if weight is None else weight,
        data.get("tags") or [],
        None if case_id in (None, "") else str(case_id),
        data.get("type") or "test_cases",
        data.get("priority") or "normal",
        data.get("category") or "",
    )


# Export ---------------------------------------------------------------------


def export_pool(pool: TestDataPool, format: str) -> str:
    """The pool as text. JSON is a complete pool file, the others are lists of cases."""
    if format not in EXPORT_FORMATS:
        raise ValueError(f"Unknown format '{format}'. Choose one of: {', '.join(EXPORT_FORMATS)}")
    if format == "json":
        return to_json(_to_data(pool), indent=2) + "\n"
    cases = [to_plain({"id": id, **case}) for id, case in pool.cases_by_id().items()]
    if format == "jsonl":
        return "".join(to_json(case) + "\n" for case in cases)
    if format == "yaml":
        return yaml.safe_dump(cases, allow_unicode=True, sort_keys=False)
    return _csv(cases)


def _csv(cases: list[dict[str, Any]]) -> str:
    file = io.StringIO()
    columns = ("id", *CASE_FIELDS, "json_fields")
    # Quotes everywhere, since some characters count as line breaks only for some programs.
    writer = csv.DictWriter(file, columns, quoting=csv.QUOTE_ALL)
    writer.writeheader()
    for case in cases:
        row, as_json = {}, []
        for name in ("id", *CASE_FIELDS):
            value = case[name]
            if name == "tags":
                plain = all(tag == tag.strip() != "" and ";" not in tag for tag in value)
                text: Optional[str] = ";".join(value) if plain else None
            elif name == "weight":
                text = str(value)
            elif value is None and name == "expected_output":
                text = ""
            else:
                text = value if isinstance(value, str) else None
            # What text cannot tell apart is written as JSON, and also what a spreadsheet would
            # run as a formula: in JSON it starts with a quotation mark.
            empty = text == "" and name in ("input", "expected_output") and value is not None
            if text is None or empty or text.startswith(("=", "+", "-", "@", "\t", "\r")):
                text = to_json(value)
                as_json.append(name)
            row[name] = text
        writer.writerow({**row, "json_fields": ";".join(as_json)})
    # The first character tells Excel that this is UTF-8.
    return "\ufeff" + file.getvalue()


# Import ---------------------------------------------------------------------


def read_cases(text: str, format: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The cases in the text of a file, and the description and category if it is a pool."""
    if format not in CASE_FORMATS:
        raise ValueError(f"Unknown format '{format}'. Choose one of: {', '.join(CASE_FORMATS)}")
    try:
        content = parse_cases(text.removeprefix("\ufeff"), format, "The file")
    except json.JSONDecodeError as error:
        raise ValueError(f"The file is not valid JSON: {error}") from error
    details = {}
    if isinstance(content, dict) and any(group in content for group in CASE_GROUPS):
        details = {name: content[name] for name in ("description", "category") if content.get(name)}
        if not all(isinstance(value, str) for value in details.values()):
            raise ValueError("description and category must be texts")
        cases = []
        for group in CASE_GROUPS:
            if not isinstance(content.get(group) or [], list):
                raise ValueError(f"{group} must be a list")
            for case in content.get(group) or []:
                cases.append({**case, "type": group} if isinstance(case, dict) else case)
    elif isinstance(content, list):
        cases = content
    else:
        raise ValueError("The file must contain a list of test cases or a pool")
    return [_to_dict(case, number) for number, case in enumerate(cases, 1)], details


def _to_dict(case: Any, number: int) -> dict[str, Any]:
    """The forms that ``test_cases`` of the decorator allows, as a dict."""
    if isinstance(case, dict) and "input" in case:
        pass
    elif isinstance(case, list) and len(case) == 2:
        case = {"input": case[0], "expected_output": case[1]}
    elif isinstance(case, str):
        case = {"input": case}
    else:
        raise ValueError(
            f"Case {number} must be a text, an [input, expected] pair or an object with an 'input'"
        )
    return to_plain(case)


def import_cases(
    pool: TestDataPool, cases: list[dict[str, Any]], replace: bool = False
) -> dict[str, int]:
    """Put cases into a pool and tell how many were ``added``, ``updated`` and ``unchanged``.

    A case with the id of an existing one takes its place. One without an id is
    left out if the same case exists, so that a file can be imported twice.
    With ``replace`` the pool holds only the imported cases afterwards.
    """
    before = pool.cases_by_id()
    present = {} if replace else dict(before)
    if replace:
        for group in CASE_GROUPS:
            setattr(pool, group, [])

    def content(case: dict[str, Any]) -> str:
        return to_json([case[name] for name in ("input", "expected_output", "type")])

    # Read all ids of the file first: a new case without one must not get any of them.
    parsed: list[tuple[Optional[str], dict[str, Any]]] = []
    given: dict[str, dict[str, Any]] = {}
    for number, data in enumerate(cases, 1):
        scratch = TestDataPool(pool.name)
        has_id = data.get("id") not in (None, "")
        try:
            case_id = add_case(scratch, data).id
            if has_id and case_id in given:
                raise ValueError(f"the id {case_id} is there twice")
        except ValueError as error:
            raise ValueError(f"Case {number}: {error}") from error
        fields = {name: scratch.cases_by_id()[case_id][name] for name in CASE_FIELDS}
        parsed.append((case_id if has_id else None, fields))
        if has_id:
            given[case_id] = fields

    contents = {content(case): case_id for case_id, case in {**before, **given}.items()}
    result = {"added": 0, "updated": 0, "unchanged": 0}
    for case_id, fields in parsed:
        if case_id is None:
            case_id = contents.get(content(fields)) or pool.free_id({**before, **given, **present})
            if case_id in present or case_id in given:
                result["unchanged"] += 1
                continue
        if case_id in present:
            pool.update_test_case(case_id, fields)
        else:
            add_case(pool, {"id": case_id, **fields})
        old, new = before.get(case_id), {"id": case_id, **fields}
        result["added" if old is None else "unchanged" if old == new else "updated"] += 1
        present[case_id] = new
        contents[content(fields)] = case_id
    return result


def import_file(
    manager: TestDataPoolManager,
    name: str,
    text: str,
    format: str,
    *,
    replace: bool = False,
    author: Optional[str] = None,
    note: str = "",
    base_version: Optional[int] = None,
) -> tuple[TestDataPool, dict[str, int]]:
    """Put the cases of a file into a stored pool, or into a new one if there is none."""
    cases, details = read_cases(text, format)
    note = note or f"Imported from {format.upper()}"
    if manager.load_pool(name) is None:
        pool = TestDataPool(name, **details)
        result = import_cases(pool, cases)
        manager.create_pool(pool, replace=False, author=author, note=note)
        return pool, result
    with manager.edit(name, author=author, note=note, base_version=base_version) as pool:
        result = import_cases(pool, cases, replace)
    return pool, result
