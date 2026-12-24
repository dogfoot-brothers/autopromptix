# Upgrading from 1.0 to 1.1

1.1 repairs the parts of 1.0 that could not run, and moves all code into one installable package.
Most documented imports (`from autopromptix.core import ...`) stay the same; in 1.0 they failed.

## Steps

1. Use Python 3.11 or newer.
2. Install: `pip install -e ".[ai]"`
3. Build the dashboard: `npm --prefix dashboard/frontend ci`, then
   `npm --prefix dashboard/frontend run build`
4. Start with `autopromptix serve --load your_module.py`. `python run.py` still works and takes the
   same options.

Existing databases and pool files keep working. The database gets its new columns on first use.

## What changed

| 1.0 | 1.1 |
|---|---|
| `core/`, `api/` at the top level | `autopromptix/core/`, `autopromptix/api/` |
| `dashboard/backend/server.py` | `autopromptix.api.DashboardServer`, or `autopromptix serve --mode dashboard` |
| Server on `0.0.0.0` | `127.0.0.1`. Set `AUTOPROMPTIX_HOST` to change it, see [deployment](docs/DEPLOYMENT.md) |
| Any website could call the API | Only those in `AUTOPROMPTIX_CORS_ORIGINS` |
| Reachable under any host name | `localhost`, IP addresses and the names in `AUTOPROMPTIX_ALLOWED_HOSTS` |
| A list as a test case was the input | It is an `(input, expected)` pair. Write `{"input": [...]}` for a list |
| Methods were recorded as `module.method` | `module.Class.method`. Their earlier history stays under the old name |
| `HOST`, `PORT` in Docker | `AUTOPROMPTIX_HOST`, `AUTOPROMPTIX_API_PORT`, `AUTOPROMPTIX_DASHBOARD_PORT` |
| Functions appeared after their first call | They are registered when they are decorated |
| A function that raised an error passed | It scores 0 |
| An equal output scored 0.8 | It scores 1.0 |
| Prompts were "improved" without being run | A prompt is adopted only if it measured better |
| `evaluate_prompt_quality(prompt, output, ...)` | `evaluate_prompt_quality(output, ...)`; the prompt was never used |
| `create_greeting_test_pool()`, `create_sentiment_test_pool()` | Removed. Use `TestDataPool(...)` and `add_test_case(...)` |
| `eventlet`, `rouge-score` | No longer needed |
| `POST /api/improve/{id}` | `POST /api/functions/{id}/improve`. The old address still works |
| `StorageManager(db_path)` with SQLite only | The same, or a `postgresql://` or `mongodb://` address |

Scores from 1.0 and 1.1 are not comparable: the metrics were corrected.

## Make your functions testable

1.0 could not really try another prompt. Wrap the prompt so that a test run can replace it:

```python
@autopromptix.test(test_cases=[("I love it", "positive")])
def classify(text):
    prompt = use_prompt("Classify the sentiment.")  # was: prompt = "Classify the sentiment."
    return call_my_model(prompt, text)
```

[Writing tests](docs/WRITING_TESTS.md#make-your-function-testable) describes the other ways.
