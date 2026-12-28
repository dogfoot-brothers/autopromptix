"""Describes the API for machines, in OpenAPI 3.1.

Addresses, methods, roles and descriptions come from the endpoints themselves.
Only what they read from a request is written down here.
"""

import inspect
import re
from typing import Any

from flask import Flask

from ..core.accounts import ROLES
from ..core.budgets import COVERS, PERIODS, UNITS, UNKNOWN
from ..core.comparison import GROUPINGS
from ..core.prompt_improver import IMPROVEMENT_TYPES
from ..core.pool_assistant import MAX_GENERATED, METHODS
from ..core.pool_files import EXPORT_FORMATS
from ..core.pool_templates import TEMPLATES
from ..core.period_report import FORMATS as PERIOD_FORMATS
from ..core.period_report import MAX_DAYS
from ..core.reports import MIME_TYPES
from ..core.test_data_pool import PRIORITIES
from ..core.usage_report import FORMATS as USAGE_FORMATS
from ..core.webhooks import EVENTS
from ..version import __version__
from .common import API_VERSION, SESSION_COOKIE, needed_role

STRING = {"type": "string"}
STRINGS = {"type": "array", "items": STRING}
INTEGER = {"type": "integer", "minimum": 1}
SCORE = {"type": "number", "minimum": 0, "maximum": 1}
ANY: dict[str, Any] = {}


def _object(required: tuple = (), **properties: Any) -> dict[str, Any]:
    schema = {"type": "object", "properties": properties}
    return {**schema, "required": list(required)} if required else schema


CASE = _object(
    ("input",),
    input=ANY,
    expected_output=ANY,
    description=STRING,
    weight={"type": "number", "exclusiveMinimum": 0},
    tags=STRINGS,
    id=STRING,
    type={"enum": ["test_cases", "edge_cases", "negative_cases"]},
    priority={"enum": list(PRIORITIES)},
    category=STRING,
)
# Which version the person had on the screen, to notice changes by others.
_CHANGE = {"note": STRING, "base_version": INTEGER}
_CASE_FIELDS = {k: v for k, v in CASE["properties"].items() if k != "id"}
OPTIMIZATION = _object(
    ("user_input",),
    user_input=STRING,
    expected_output=STRING,
    product_name=STRING,
    exclude_keywords=STRINGS,
    custom_mutators=STRINGS,
    evaluation_weights={"type": "object", "additionalProperties": {"type": "number"}},
)
IMPROVE = _object(prompt=STRING, improvement_type={"enum": list(IMPROVEMENT_TYPES)})
ROLE = {"enum": list(ROLES)}
PRICE = {"type": "number", "minimum": 0}
OPTIONAL_PRICE = {"type": ["number", "null"], "minimum": 0}
AMOUNT = {"type": "number", "exclusiveMinimum": 0}
WARN_AT = {"type": "number", "exclusiveMinimum": 0, "maximum": 1}

# Name of the endpoint's function -> schema of the JSON body.
BODIES = {
    "test_function": _object(
        max_iterations=INTEGER,
        target_score=SCORE,
        auto_improve={"type": "boolean"},
        test_cases={"type": "array"},
        concurrency=INTEGER,
        repeat=INTEGER,
        priority={"enum": list(PRIORITIES)},
        holdout={"type": "number", "minimum": 0, "maximum": 0.5},
    ),
    "explain_run": _object(),
    "compare_versions": _object(
        versions={"type": "array", "items": INTEGER},
        models=STRINGS,
        group_by={"enum": list(GROUPINGS)},
        test_cases={"type": "array"},
        concurrency=INTEGER,
        repeat=INTEGER,
    ),
    "test_refactoring": _object(
        version=INTEGER, use_llm={"type": "boolean"}, concurrency=INTEGER, repeat=INTEGER
    ),
    "accept_alert": _object(),
    "improve_function": IMPROVE,
    "improve_function_v0": IMPROVE,
    "save_prompt": _object(("prompt",), prompt=STRING, note=STRING),
    "test_prompt": _object(),
    "create_pool": _object(
        ("name",),
        name=STRING,
        description=STRING,
        category=STRING,
        test_cases={"type": "array", "items": CASE},
        template={"enum": list(TEMPLATES)},
    ),
    "add_pool_case": CASE,
    "change_pool": _object(description=STRING, category=STRING, **_CHANGE),
    "change_pool_case": _object(**_CASE_FIELDS, **_CHANGE),
    "change_pool_cases": _object(
        add={"type": "array", "items": CASE},
        update={"type": "array", "items": _object(("id",), id=STRING, **_CASE_FIELDS)},
        remove=STRINGS,
        **_CHANGE,
    ),
    "import_test_pool": _object(
        ("content", "format"),
        content=STRING,
        format={"enum": ["csv", "json", "jsonl", "yaml"]},
        replace={"type": "boolean"},
        **_CHANGE,
    ),
    "generate_cases": _object(
        count={"type": "integer", "minimum": 1, "maximum": MAX_GENERATED},
        function_id=STRING,
        instructions=STRING,
    ),
    "check_outputs": _object(function_id=STRING),
    "prioritize_cases": _object(overwrite={"type": "boolean"}),
    "cases_from_calls": _object(
        count={"type": "integer", "minimum": 1, "maximum": MAX_GENERATED},
        function_id=STRING,
        only_failed={"type": "boolean"},
    ),
    "classify_cases": _object(method={"enum": list(METHODS)}, overwrite={"type": "boolean"}),
    "restore_pool_version": _object(base_version=INTEGER),
    "optimize": OPTIMIZATION,
    "optimize_batch": _object(("requests",), requests={"type": "array", "items": OPTIMIZATION}),
    "login": _object(("username", "password"), username=STRING, password=STRING),
    "logout": _object(),
    "change_password": _object(
        ("current_password", "new_password"), current_password=STRING, new_password=STRING
    ),
    "create_token": _object(("name",), name=STRING),
    "add_user": _object(("username", "password"), username=STRING, password=STRING, role=ROLE),
    "change_user": _object(role=ROLE, password=STRING),
    "add_comment": _object(("text",), text=STRING),
    "add_webhook": _object(
        ("url",), url=STRING, events={"type": "array", "items": {"enum": list(EVENTS)}}
    ),
    "test_webhook": _object(),
    "set_price": _object(
        ("model", "input_price", "output_price"),
        model=STRING,
        input_price=PRICE,
        output_price=PRICE,
        cached_input_price=OPTIONAL_PRICE,
        cache_write_price=OPTIONAL_PRICE,
    ),
    "add_budget": _object(
        ("amount",),
        amount=AMOUNT,
        unit={"enum": list(UNITS)},
        period={"enum": list(PERIODS)},
        function_id=STRING,
        warn_at=WARN_AT,
        unknown_usage={"enum": list(UNKNOWN)},
        covers={"enum": list(COVERS)},
    ),
    "change_budget": _object(
        amount=AMOUNT, warn_at=WARN_AT, unknown_usage={"enum": list(UNKNOWN)}
    ),
    "batch": _object(
        ("operations",),
        operations={
            "type": "array",
            "items": _object(
                ("path",),
                method={"enum": ["GET", "POST", "PATCH", "DELETE"]},
                path=STRING,
                body={"type": "object"},
            ),
        },
    ),
    "graphql": _object(
        ("query",), query=STRING, variables={"type": "object"}, operationName=STRING
    ),
}

# Name of the endpoint's function -> parameters after the question mark.
QUERIES = {
    "list_results": {"function_id": STRING, "page": INTEGER, "limit": INTEGER},
    "run_report": {"format": STRING},
    "reports": {"format": STRING, "function_id": STRING, "limit": INTEGER},
    "period": {
        "format": {"enum": list(PERIOD_FORMATS)},
        "function_id": STRING,
        "days": {"type": "integer", "minimum": 1, "maximum": MAX_DAYS},
    },
    "timeline": {"function_id": STRING, "days": INTEGER},
    "list_insights": {"function_id": STRING},
    "compare_prompts": {"from": INTEGER, "to": INTEGER},
    "list_activity": {"limit": INTEGER},
    "failure_patterns": {"function_id": STRING, "runs": INTEGER},
    "suggest_refactoring": {"version": INTEGER},
    "monitoring": {"function_id": STRING, "minutes": INTEGER},
    "list_alerts": {"function_id": STRING, "limit": INTEGER},
    "delete_pool": {"purge": {"type": "boolean"}},
    "delete_pool_case": {"base_version": INTEGER},
    "export_test_pool": {"format": {"enum": list(EXPORT_FORMATS)}},
    "pool_quality": {"min_cases": INTEGER},
    "list_pool_versions": {"limit": INTEGER},
    "compare_pool_versions": {"from": INTEGER, "to": INTEGER},
    "get_usage": {"function_id": STRING, "days": INTEGER},
    "usage_calls": {"function_id": STRING, "days": INTEGER, "limit": INTEGER},
    "usage_suggestions": {"function_id": STRING},
    "usage_report": {"format": STRING, "function_id": STRING, "days": INTEGER},
}

_FILES = {
    "run_report": MIME_TYPES, "reports": MIME_TYPES, "export_test_pool": EXPORT_FORMATS,
    "usage_report": {name: MIME_TYPES[name] for name in USAGE_FORMATS},
    "period": {name: MIME_TYPES[name] for name in PERIOD_FORMATS},
}  # fmt: skip
_CREATE = (
    "create_pool", "add_pool_case", "save_prompt", "create_token", "add_user", "add_comment",
    "add_webhook", "set_price", "add_budget",
)  # fmt: skip


def _operation(view: Any, name: str, method: str, arguments: dict[str, str]) -> dict[str, Any]:
    text = inspect.getdoc(view) or f"{name.replace('_', ' ').capitalize()}."
    summary, _, details = text.partition("\n\n")
    role = needed_role(view, method)
    parameters = [
        {
            "name": argument,
            "in": "path",
            "required": True,
            "schema": {"type": "integer"} if kind == "int" else STRING,
        }
        for argument, kind in arguments.items()
    ] + [
        {"name": parameter, "in": "query", "schema": schema}
        for parameter, schema in QUERIES.get(name, {}).items()
    ]
    kinds = _FILES[name].values() if name in _FILES else ["application/json"]
    error = {"$ref": "#/components/responses/Error"}
    operation = {
        "operationId": name,
        "summary": " ".join(summary.split()),
        "description": f"{details}\n\nNeeds: {role}.".strip(),
        "parameters": parameters,
        "responses": {
            "201" if name in _CREATE and method == "POST" else "200": {
                "description": "Success",
                "content": {kind: {"schema": ANY} for kind in kinds},
            },
            "default": error,
        },
    }
    if name in BODIES:
        content = {"application/json": {"schema": BODIES[name]}}
        operation["requestBody"] = {"required": True, "content": content}
    if role == "anyone":
        operation["security"] = []
    if getattr(view, "deprecated", False):
        operation["deprecated"] = True
    return operation


def describe(app: Flask) -> dict[str, Any]:
    prefix = f"/api/v{API_VERSION}"
    paths: dict[str, Any] = {}
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith(f"{prefix}/"):
            continue
        view = app.view_functions[rule.endpoint]
        arguments = {
            name: kind for kind, name in re.findall(r"<(?:(\w+):)?(\w+)>", rule.rule)
        }
        path = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", rule.rule.removeprefix(prefix))
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            name = rule.endpoint.rpartition(".")[2]
            paths.setdefault(path, {})[method.lower()] = _operation(view, name, method, arguments)
    return {
        "openapi": "3.1.0",
        "info": {"title": "AutoPromptix API", "version": __version__},
        "servers": [{"url": prefix}],
        "security": [{"token": []}, {"session": []}],
        "paths": dict(sorted(paths.items())),
        "components": {
            "securitySchemes": {
                "token": {"type": "http", "scheme": "bearer"},
                "session": {"type": "apiKey", "in": "cookie", "name": SESSION_COOKIE},
            },
            "responses": {
                "Error": {
                    "description": "What went wrong",
                    "content": {
                        "application/json": {"schema": _object(("error",), error=STRING)}
                    },
                }
            },
        },
    }
