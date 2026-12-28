# API reference

`autopromptix serve` starts the API on `http://127.0.0.1:8000`. The dashboard server on port 8001
offers the same API next to the web page.

- The addresses below start with `/api`, which is always the current version. `/api/v1` is the same
  with a fixed version; use it in programs. Every answer names its version in `API-Version`.
- An outdated endpoint keeps working and answers with a `Deprecation` header and a `Link` to its
  successor.
- `GET /api/openapi.json` describes all endpoints for machines (OpenAPI 3.1).
- `POST` and `PATCH` requests need `Content-Type: application/json`.
- Errors have a matching status code and the body `{"error": "explanation"}`: 400 invalid input,
  401 not logged in, 403 not allowed, 404 not found, 409 already exists, 415 not JSON, 429 too many
  login attempts, 500 server error, 501 an optional package is missing, 502 the LLM failed.
- Scores are numbers from 0 to 1. Timestamps from the database are UTC, `YYYY-MM-DD HH:MM:SS`.

## Login

Without users, everybody who can reach the server may do everything. With users, a program sends an
API token with each request, and a browser its session cookie:

```bash
curl -H "Authorization: Bearer apx_..." http://127.0.0.1:8000/api/v1/functions
```

Reading needs the role `viewer`, everything else `member`, unless noted.

| Request | Result |
|---|---|
| `GET /api/auth/me` | `login_required`, and `user` with `username` and `role`, or `null`. For everybody |
| `POST /api/auth/login` | `{"username", "password"}`. Sets the session cookie. For everybody |
| `POST /api/auth/logout` | Ends the session |
| `POST /api/auth/password` | `{"current_password", "new_password"}`. Ends all sessions of the user |
| `GET /api/auth/tokens` | Your API tokens, without their values |
| `POST /api/auth/tokens` | `{"name"}`. The answer has the `token`, only this once |
| `DELETE /api/auth/tokens/{id}` | Deletes one |
| `GET`, `POST /api/users` | Users; add one with `{"username", "password", "role"}`. Admins only |
| `PATCH`, `DELETE /api/users/{name}` | Change `role` or `password`; remove. Admins only |

Send `{}` as the body of a `POST` that needs no fields.

## System

| Request | Result |
|---|---|
| `GET /` | Version and list of endpoints (API server only) |
| `GET /health` | `{"status": "healthy", "timestamp": ...}` |
| `GET /api/stats` | Totals, and the active LLM `provider` with `is_mock` |

## Functions

A function id is `module.name`, for example `my_app.classify_review`. Only functions in modules
given to `--load` can be run. Others are listed with `"registered": false` if the database holds
earlier activity.

### `GET /api/functions`

```json
{
  "total": 1,
  "functions": [
    {
      "id": "my_app.classify_review",
      "name": "classify_review",
      "module": "my_app",
      "registered": true,
      "metadata": {"description": "", "target_score": 0.9, "test_cases": [["I love it", "positive"]]},
      "stats": {
        "execution_count": 12, "failure_count": 0, "avg_execution_time": 0.8,
        "improvement_count": 1, "test_count": 30, "avg_score": 0.71,
        "latest_run": {"initial_score": 0.5, "best_score": 1.0, "target_score": 0.8, "timestamp": "2026-01-01 12:00:00"}
      },
      "has_test_pool": false,
      "test_pool_info": null
    }
  ]
}
```

### `GET /api/functions/{id}`

The same fields, plus `current_prompt`, `performance`, `runs` (newest first) and `improvements`.
An improvement with `"baseline_score": null` was proposed but never measured.

### `POST /api/functions/{id}/test`

Runs the test and answers when it is finished, which can take minutes with a real LLM. All fields
are optional and default to the decorator's settings:

```json
{
  "auto_improve": true,
  "max_iterations": 5,
  "target_score": 0.9,
  "concurrency": 4,
  "holdout": 0.25,
  "test_cases": [{"input": "Great!", "expected_output": "positive", "weight": 1}]
}
```

`test_cases` replaces the function's own cases for this run. The result is a run report:

| Field | Meaning |
|---|---|
| `run_id` | For `GET /api/runs/{run_id}` |
| `passed` | Whether the unchanged function reached `target_score` |
| `initial_score`, `best_score` | The unchanged function, and the best version tried |
| `improved` | Whether `best_score` is higher |
| `initial_prompt`, `best_prompt`, `best_parameters` | |
| `versions` | Every version with `version`, `score`, `passed_cases`, `scoring_errors`, `prompt`, `parameters`. One with scoring errors is never the best. `v0` is the unchanged function |
| `results` | Every case of every version with `input`, `expected_output`, `actual_output`, `score`, `passed`, `error`, `duration` |
| `held_out` | The cases that the LLM [did not see](IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see) when it wrote prompts, with `initial_score` and `best_score` on them. `null` if there were none |
| `notes` | Anything that limits what the scores mean |

### `POST /api/functions/{id}/improve`

Proposes a better prompt without running the function. Optional fields: `prompt` (default: the
function's) and `improvement_type`: `auto`, `clarity`, `specificity`, `completeness` or
`performance`.

```json
{
  "original_prompt": "Classify the review.",
  "improved_prompt": "You are a careful, knowledgeable assistant. Classify the review.",
  "changed": true,
  "reason": "Added missing roles (completeness)",
  "confidence": 0.4,
  "method": "rules",
  "analysis": {"clarity_score": 0.5, "specificity_score": 0.0, "completeness_score": 0.25,
               "potential_issues": ["..."], "suggested_improvements": ["..."]}
}
```

`method` is `llm`, `rules` or `none`. `confidence` is a fixed estimate, not a measurement.

`POST /api/improve/{id}` is the outdated address of the same.

### Prompt history

A version is recorded when a test run meets a new prompt in the code, when a run finds a better one,
and when somebody saves one.

| Request | Result |
|---|---|
| `GET /api/functions/{id}/prompts` | `prompts`, newest first, with `version`, `prompt`, `source`, `note`, `username`, `score`, `timestamp` |
| `POST /api/functions/{id}/prompts` | Saves `{"prompt", "note"}` (201). Your code is not changed |
| `GET /api/functions/{id}/prompts/diff?from=1&to=2` | Both versions and their `diff` |
| `POST /api/functions/{id}/prompts/{version}/test` | Tests it against the prompt in the code. The result is a run report |

## Results

| Request | Result |
|---|---|
| `GET /api/results?function_id=&page=1&limit=20` | Single results, newest first, with `pagination`. `limit` is at most 200 |
| `GET /api/runs/{run_id}` | A stored run report |
| `GET /api/analytics/summary` | Totals, `functions` with average score and success rate, and the 20 `recent_runs` |
| `GET /api/analytics/timeline?function_id=&days=30` | Per day: `runs`, `average_score`, `average_best_score`, `success_rate` |
| `GET /api/analytics/insights?function_id=` | What stands out, with `kind`, `severity` (`warning` or `info`), `function_id`, `message` |
| `GET /api/runs/{run_id}/report?format=html` | The run as a file: `html`, `md`, `csv`, `json`, `xml` (JUnit), or a format from a plugin |
| `GET /api/reports?format=html&function_id=&limit=20` | The same for the newest runs |
| `GET /api/reports/period?format=html&function_id=&days=30` | [One report for a period](RUN_REPORTS.md#one-report-for-a-period), as `html`, `md` or `json` |
| `GET /api/runs/{run_id}/comments` | `comments` |
| `POST /api/runs/{run_id}/comments` | Adds `{"text"}` (201) |
| `GET /api/activity?limit=50` | Who did what, newest first |

## Test data pools

| Request | Result |
|---|---|
| `GET /api/test-pools` | All pools with `stats` |
| `POST /api/test-pools` | Creates a pool (201), or 409 if the name is taken |
| `GET /api/test-pools/{name}` | The pool with its `test_cases` |
| `POST /api/test-pools/{name}/cases` | Adds one case (201) |
| `DELETE /api/test-pools/{name}` | Deletes the pool |

```json
{
  "name": "classify_review",
  "description": "Typical reviews",
  "category": "general",
  "test_cases": [
    {"input": "Great!", "expected_output": "positive", "description": "", "weight": 1.0,
     "tags": ["short"], "type": "test_cases"}
  ]
}
```

[TEST_DATA.md](TEST_DATA.md#api) lists the requests to edit, import, check, generate and compare.

Only `name`, and `input` in each case, are required. `type` is `test_cases`, `edge_cases` or
`negative_cases`. Names may contain letters, digits, spaces, `-` and `_`.

## Prompt optimization

### `POST /api/prompt-optimization/optimize`

```json
{
  "user_input": "Write a project plan",
  "expected_output": "Plan with timeline and resources",
  "product_name": "Acme",
  "exclude_keywords": ["maybe"],
  "custom_mutators": ["Include milestones"],
  "evaluation_weights": {"exclude_keywords": 30, "product_name": 20, "expected_output": 30, "custom_requirements": 20}
}
```

Only `user_input` is required. Criteria that do not apply, such as `product_name` without a product,
are left out of the score. The result:

| Field | Meaning |
|---|---|
| `best_prompt`, `best_output`, `best_score`, `best_variant` | The winner |
| `initial_score`, `score_improvement` | The plain request, and the difference. `null` if the plain request itself failed |
| `all_trials` | Every variation with `name`, `prompt`, `output`, `score`, `breakdown`, `reasoning` |
| `evaluation_method` | `llm`, or `heuristic` (word overlap) |
| `is_mock` | `true`: no real LLM answered, so the scores say nothing about the prompts |
| `errors` | Variations that failed |

| Request | Result |
|---|---|
| `POST /api/prompt-optimization/batch` | `{"requests": [...]}`, up to 20 objects as above. `results` in the same order; a failed one has only `error` |
| `GET /api/prompt-optimization/examples` | Example requests |
| `GET /api/prompt-optimization/status` | Active provider and model |

### Live progress with Socket.IO

This is the Socket.IO protocol, not a bare WebSocket: use a Socket.IO client. With login, connect
with the header `Authorization: Bearer <token>`.

| Send | Data |
|---|---|
| `start_optimization` | The same object as above. Replaces a running optimization of this connection |
| `stop_optimization` | none. Takes effect after the current LLM call |

| Receive | Data |
|---|---|
| `connected` | `message` |
| `optimization_update` | `type`, `data` (always with a readable `message`), `timestamp` |
| `optimization_complete` | Sent after the last update |
| `optimization_stopped` | |
| `optimization_error` | `error` |
| `event` | Everything that webhooks report too: `event`, `text`, `data` |

The update types, in order: `status`, `analysis`, `mutations`, then per variation
`evaluation_start`, `llm_response`, and `evaluation_result` (with `trial`) or `evaluation_error`.
`final_results` holds the fields of the REST result.

```python
import socketio

client = socketio.Client()


@client.event
def optimization_update(update):
    print(update["data"]["message"])
    if update["type"] == "final_results":
        print(update["data"]["best_prompt"])


@client.event
def optimization_complete(data):
    client.disconnect()


client.connect("http://127.0.0.1:8000")
client.emit("start_optimization", {"user_input": "Write a project plan"})
client.wait()
```

## Webhooks

AutoPromptix sends a `POST` request to an address of yours when something happens. Admins only.

| Request | Result |
|---|---|
| `GET /api/webhooks` | `webhooks` with `last_status`, and all `events` |
| `POST /api/webhooks` | `{"url", "events"}` (201). Without `events`, all of them. The answer has the `secret`, only this once |
| `POST /api/webhooks/{id}/test` | Sends a `ping` now and answers with the `status` |
| `DELETE /api/webhooks/{id}` | Deletes it |

The events are `run.passed`, `run.failed`, `prompt.improved`, `optimization.completed`,
`budget.warning`, `budget.exceeded` ([budgets](USAGE_AND_BUDGETS.md#budgets)) and
`comment.added`.

```json
{
  "event": "run.failed",
  "text": "my_app.classify_review missed its target: 0.50 instead of 0.90",
  "created": "2026-01-01T12:00:00+00:00",
  "data": {"run_id": "...", "function_id": "my_app.classify_review", "score": 0.5,
           "target_score": 0.9, "best_score": 0.5, "case_count": 2}
}
```

Answer with a 2xx status within 10 seconds. After 5xx, 429 or no answer there are two more attempts.
Redirects are not followed. `text` is a readable sentence, for example for a chat.

Check that a request really comes from AutoPromptix:

```python
import hashlib
import hmac
import time


def is_genuine(headers, body: bytes, secret: str) -> bool:
    sent = headers["X-AutoPromptix-Timestamp"]
    expected = hmac.new(secret.encode(), sent.encode() + b"." + body, hashlib.sha256).hexdigest()
    signature = headers["X-AutoPromptix-Signature"]
    return abs(time.time() - int(sent)) < 300 and hmac.compare_digest(signature, f"sha256={expected}")
```

## Several operations in one request

`POST /api/batch` runs up to 50 operations in order. Each has your rights and a status of its own.
One that fails does not stop the others, and nothing is undone.

```json
{
  "operations": [
    {"path": "/functions"},
    {"method": "POST", "path": "/test-pools", "body": {"name": "reviews"}}
  ]
}
```

The answer is `{"results": [{"status": 200, "body": {...}}, ...]}`. Paths are those of this page
without `/api`. `/auth/...` and `/batch` cannot be part of it.

## GraphQL

`POST /api/graphql` with `{"query", "variables"}` reads exactly the fields you ask for. It needs the
extra `graphql` and cannot change anything.

```graphql
{
  functions {
    id
    avg_score
    runs(limit: 5) { timestamp initial_score passed comments { username text } }
  }
}
```

The other starting points are `function`, `runs`, `run`, `test_pools`, `test_pool`, `insights`,
`timeline`, `activity` and `stats`. GraphQL tools can load the whole schema by introspection.
