"""The GraphQL view of the data. Needs graphql-core."""

import logging
from typing import Any, Optional

from graphql import (
    ExecutionResult,
    GraphQLError,
    build_schema,
    execute_sync,
    parse,
    validate,
)

from ..core import insights, storage, test_data_manager
from ..core.values import to_plain

logger = logging.getLogger(__name__)

# A query can repeat an expensive field under many names. This keeps it affordable.
MAX_TOKENS = 1000
MAX_LIMIT = 200

SCHEMA = build_schema(
    '''
    """Any JSON value."""
    scalar JSON

    type Query {
      stats: Stats!
      functions: [Function!]!
      function(id: String!): Function
      "Newest first."
      runs(function_id: String, limit: Int = 20): [Run!]!
      run(id: String!): Run
      test_pools: [TestPool!]!
      test_pool(name: String!): TestPool
      insights(function_id: String): [Insight!]!
      timeline(function_id: String, days: Int = 30): [Day!]!
      activity(limit: Int = 50): [Activity!]!
    }

    type Stats {
      total_calls: Int!
      failed_calls: Int!
      total_runs: Int!
      total_results: Int!
      passed_results: Int!
    }

    type Function {
      id: String!
      execution_count: Int!
      failure_count: Int!
      avg_execution_time: Float
      avg_score: Float!
      runs(limit: Int = 20): [Run!]!
      prompts: [Prompt!]!
    }

    type Run {
      run_id: String!
      function_id: String!
      timestamp: String!
      initial_score: Float!
      best_score: Float!
      target_score: Float!
      case_count: Int!
      "The pool that cases came from: name, version, modified, digest."
      test_pool: JSON
      "The cases that the LLM did not see: cases, initial_score, best_score."
      held_out: JSON
      passed: Boolean!
      improved: Boolean!
      initial_prompt: String
      best_prompt: String
      best_parameters: JSON
      notes: [String!]!
      results: [Result!]!
      comments: [Comment!]!
    }

    type Result {
      test_name: String!
      prompt_version: String!
      input: JSON
      expected_output: JSON
      actual_output: JSON
      score: Float!
      passed: Boolean!
      error: String
      duration: Float!
    }

    type Prompt {
      version: Int!
      prompt: String!
      source: String!
      note: String
      username: String
      score: Float
      run_id: String
      timestamp: String!
    }

    type TestPool {
      name: String!
      description: String!
      category: String!
      total_cases: Int!
      version: Int!
      cases: [Case!]!
    }

    type Case {
      id: String!
      input: JSON
      expected_output: JSON
      weight: Float!
      tags: [String!]!
      description: String!
      priority: String!
      category: String!
    }

    type Insight {
      kind: String!
      severity: String!
      function_id: String
      run_id: String
      message: String!
    }

    type Day {
      date: String!
      runs: Int!
      average_score: Float!
      average_best_score: Float!
      success_rate: Float!
    }

    type Comment { username: String, text: String!, timestamp: String! }
    type Activity {
      username: String
      action: String!
      target: String!
      detail: String
      timestamp: String!
    }
    '''
)


def _limit(value: Optional[int], maximum: int = MAX_LIMIT) -> int:
    if value is None or not 1 <= value <= maximum:
        raise GraphQLError(f"The number must be between 1 and {maximum}")
    return value


# The library calls a function in place of a value with (info, **arguments).


def _run(report: dict[str, Any]) -> dict[str, Any]:
    return {**report, "comments": lambda info: storage.get_comments(report["run_id"])}


def _runs(function_id: Optional[str], limit: Optional[int]) -> list[dict[str, Any]]:
    return [_run(report) for report in storage.get_run_reports(function_id, _limit(limit))]


def _function(function_id: str) -> dict[str, Any]:
    return {
        "id": function_id,
        **storage.get_function_stats(function_id),
        "runs": lambda info, limit: _runs(function_id, limit),
        "prompts": lambda info: storage.get_prompt_versions(function_id),
    }


def _find_function(info, id: str) -> Optional[dict[str, Any]]:
    return _function(id) if id in storage.get_all_functions() else None


def _find_run(info, id: str) -> Optional[dict[str, Any]]:
    report = storage.get_run(id)
    return _run(report) if report else None


def _find_pool(info, name: str) -> Optional[dict[str, Any]]:
    pool = test_data_manager.load_pool(name)
    if pool is None:
        return None
    return {
        "name": pool.name,
        "description": pool.description,
        "category": pool.category,
        "total_cases": pool.total_cases,
        "version": pool.version,
        "cases": [to_plain(vars(case)) for case in pool.all_cases],
    }


ROOT = {
    "stats": lambda info: storage.get_summary(),
    "functions": lambda info: [_function(name) for name in storage.get_all_functions()],
    "function": _find_function,
    "runs": lambda info, limit, function_id=None: _runs(function_id, limit),
    "run": _find_run,
    "test_pools": lambda info: [_find_pool(info, n) for n in test_data_manager.list_pools()],
    "test_pool": _find_pool,
    "insights": lambda info, function_id=None: insights.find(function_id),
    "timeline": lambda info, days, function_id=None: insights.timeline(
        function_id, _limit(days, 3650)
    ),
    "activity": lambda info, limit: storage.get_activity(_limit(limit)),
}


def execute(query: str, variables: Optional[dict], operation: Optional[str]) -> dict[str, Any]:
    """Answer a query in the form that GraphQL prescribes: ``data`` and ``errors``."""
    try:
        document = parse(query, max_tokens=MAX_TOKENS)
        errors = validate(SCHEMA, document)
    except GraphQLError as error:
        errors = [error]
    if errors:
        return {"errors": [error.formatted for error in errors]}
    result = execute_sync(
        SCHEMA, document, ROOT, variable_values=variables, operation_name=operation
    )
    return _format(result)


def _format(result: ExecutionResult) -> dict[str, Any]:
    answer: dict[str, Any] = {"data": result.data}
    if result.errors:
        answer["errors"] = [_explain(error) for error in result.errors]
    return answer


def _explain(error: GraphQLError) -> dict[str, Any]:
    cause = error.original_error
    if cause is None or isinstance(cause, (GraphQLError, ValueError)):
        return dict(error.formatted)
    # As in the rest of the API, the details of a failure stay in the server's log.
    logger.error("A GraphQL field failed", exc_info=cause)
    return {**error.formatted, "message": "Internal server error. See the server log."}
