# API reference

`autopromptix serve` starts the API on `http://127.0.0.1:8000`. The dashboard server on port 8001
offers the same API next to the web page.

- `POST` requests need `Content-Type: application/json`.
- Errors have a matching status code and the body `{"error": "explanation"}`: 400 invalid input,
  404 not found, 409 already exists, 415 not JSON, 500 server error, 502 the LLM failed.
- Scores are numbers from 0 to 1. Timestamps from the database are UTC, `YYYY-MM-DD HH:MM:SS`.
- There is no authentication.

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
        "latest_run": {"initial_score": 0.5, "best_score": 1.0, "timestamp": "2026-01-01 12:00:00"}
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
| `notes` | Anything that limits what the scores mean |

### `POST /api/improve/{id}`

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

## Results

| Request | Result |
|---|---|
| `GET /api/results?function_id=&page=1&limit=20` | Single results, newest first, with `pagination`. `limit` is at most 200 |
| `GET /api/runs/{run_id}` | A stored run report |
| `GET /api/analytics/summary` | Totals, `functions` with average score and success rate, and the 20 `recent_runs` |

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
| `GET /api/prompt-optimization/examples` | Example requests |
| `GET /api/prompt-optimization/status` | Active provider and model |

### Live progress with Socket.IO

This is the Socket.IO protocol, not a bare WebSocket: use a Socket.IO client.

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
