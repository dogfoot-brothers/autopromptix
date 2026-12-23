# AutoPromptix

Test AI functions like ordinary code, and let AutoPromptix look for better prompts.

You decorate a function and give it a few inputs with the output you expect. AutoPromptix runs
the function, scores what comes back, tries other prompts, and keeps one only if it measured
better. Every run is stored, so you can see how a function's quality changes over time.

- **Decorators** that add tests to existing functions, sync or async
- **Test and improve loop** that compares every new prompt with the unchanged function on the same cases
- **Scoring** by text similarity, by your own function, or by an LLM judge
- **Prompt optimizer** that turns a short request into a better prompt, with live progress
- **Web dashboard**, REST API and Socket.IO API
- **Command line** with exit codes for CI
- **Local storage** in SQLite; no account or server needed

## Installation

Python 3.11 or newer. From a checkout:

```bash
pip install -e ".[ai]"
```

`[ai]` adds the OpenAI and Anthropic SDKs. Use `[openai]` or `[anthropic]` for only one of them.

The dashboard's web page has to be built once, with Node.js 22.12 or newer:

```bash
cd dashboard/frontend
npm ci
npm run build
```

To use a real model, copy `.env.example` to `.env` and set `OPENAI_API_KEY` or
`ANTHROPIC_API_KEY`. Without a key a mock model answers: fine for trying things out, but its
answers ignore the prompt.

## Quick start

```python
# my_app.py
import asyncio

from autopromptix.core import ask_llm, autopromptix, use_prompt


@autopromptix.test(
    test_cases=[
        ("I love this phone", "positive"),
        ("It broke after two days", "negative"),
    ],
    target_score=0.9,
)
def classify_review(review: str) -> str:
    prompt = use_prompt("Classify the review as positive or negative.")
    return asyncio.run(ask_llm(prompt, review))
```

`use_prompt()` returns your text in normal use. During a test run it returns the prompt being
tried, which is how AutoPromptix can test prompts without editing your code.

```bash
autopromptix test my_app.py             # test; exit code 1 when a function misses its target
autopromptix test my_app.py --improve   # also look for a better prompt
autopromptix serve --load my_app.py     # dashboard on http://127.0.0.1:8001, API on port 8000
```

[examples/unified_example.py](examples/unified_example.py) is a complete example that also works
without an API key.

## Writing tests

### Test cases

| Form | Meaning |
|---|---|
| `"text"` | Only an input |
| `("input", "expected")` | An input and the expected output. In JSON and YAML: `["input", "expected"]` |
| `{"input": ..., "expected_output": ..., "weight": 2}` | The same with more settings |

The input is passed as the function's first argument, not counting the prompt and the parameters
under test. If it is a dict whose keys are all parameters of the function, it is passed as keyword
arguments. A list always means a pair; to pass a list to the function, write `{"input": [...]}`.

If the function yields its answer in pieces, they are collected first. Cases can also come from a **test data pool**, a JSON file in `test_data_pools/` that you
can edit in the dashboard. The pool named like the function is used automatically; name another one
with `test_data_pool="..."`.

### Scoring

| `scorer=` | Score |
|---|---|
| not given | Similarity to the expected output: 1 if equal, otherwise the mean of word-count cosine and ROUGE-L |
| a function | `scorer(output, expected)` returns 0 to 1 |
| `"llm"` | The configured LLM grades the output by meaning |

The default compares **words, not meaning**: a correct paraphrase scores low. Use `"llm"` for free
text. A case with neither an expected output nor a scorer counts as 1 if the function runs without
an error, and the report says so.

If a scorer raises an error, for example because of a rate limit, that version is left out of the
comparison. If this happens for the unchanged function, the case counts as 0 and nothing else is
tried.

### Making the prompt replaceable

AutoPromptix can try prompts that the function gets in one of these ways:

- `use_prompt("...")` in the function body
- a `system_prompt` argument
- a `prompt` or `prompt_template` argument with a default text

In the same way, `use_param("temperature", 0.7)` or a `temperature` argument allows
`test_types=["temperature"]`, which tries several values. `top_k` works alike. A parameter that the
provider does not accept is not tried: neither of them for Claude, `top_k` for OpenAI.

### All settings of `@autopromptix.test`

| Setting | Default | Meaning |
|---|---|---|
| `test_cases` | none | See above |
| `test_data_pool` | the function's name | Pool to take more cases from |
| `expected_output` | none | For cases without their own: a text, a file path, or `file.txt/@L31` for one line |
| `scorer` | similarity | See above |
| `target_score` | `0.85` | Average score to reach |
| `max_iterations` | `10` | Most prompt versions per run |
| `auto_improve` | `True` | Whether a run looks for better prompts. `autopromptix test` does so only with `--improve` |
| `test_types` | none | Also try `system_prompt` variations, `temperature` or `top_k` values |
| `prompt_variations` | three built-in additions | Complete prompts to try with `test_types=["system_prompt"]` |
| `client` | by API key | Provider that writes improved prompts: `openai`, `anthropic`, `mock` |
| `config_file` | none | JSON or YAML file with any of these settings |

`@autopromptix(role=..., temperature=..., max_tokens=...)` accepts the same settings and makes the
model settings available through `use_param()`.

### From Python

```python
from autopromptix.core import test_runner

report = test_runner.run("my_app.classify_review")
report.passed          # does the function reach the target as it is?
report.initial_score   # its score
report.best_score      # the best score of any version tried
report.best_prompt     # the prompt behind it
```

AutoPromptix never edits your source. To use a better prompt, copy it into your code.

## How prompts are improved

With an LLM, AutoPromptix sends it the current prompt and the weakest results and asks for a
rewrite. It stops at the target score, after `max_iterations`, or after two rewrites in a row that
did not score better. Without an LLM it tries a few fixed additions (a role, an output format, and
so on).

The search uses the same cases that measure the result, so a prompt can fit those cases too
closely. Use enough varied cases, and check the new prompt on others before you rely on it.

## Optimizing a single prompt

When you have a request rather than a function, use the Optimize page of the dashboard, the
[API](docs/API.md), or:

```bash
autopromptix optimize "Write an apology email" --product Acme --exclude impossible --require "Offer a refund"
```

It generates variations, scores the answer to each one, and has the LLM refine the best one.

## In CI

```yaml
- run: pip install "./autopromptix[ai]"
- run: autopromptix test my_app.py --fail-under 0.8
  env:
    OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

Exit codes: 0 all functions reached the target, 1 at least one did not, 2 the file could not be
loaded or a function could not be tested. The other functions are tested all the same.
`--json` prints full reports. A function that could not be tested has only `function_id`, `passed`
and `error`.

## Configuration

Set these in the environment or in `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | none | Enables the provider. OpenAI wins if both are set |
| `AUTOPROMPTIX_PROVIDER` | by key | Force `openai`, `anthropic` or `mock` |
| `OPENAI_MODEL` | `gpt-4o-mini` | |
| `OPENAI_BASE_URL` | OpenAI | A compatible server such as Ollama (set any `OPENAI_API_KEY`) |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | |
| `AUTOPROMPTIX_HOST` | `127.0.0.1` | Address to listen on |
| `AUTOPROMPTIX_API_PORT`, `AUTOPROMPTIX_DASHBOARD_PORT` | `8000`, `8001` | |
| `AUTOPROMPTIX_STORAGE_DIR` | `autopromptix_data` | Database folder |
| `AUTOPROMPTIX_POOLS_DIR` | `test_data_pools` | Pool folder |
| `AUTOPROMPTIX_ALLOWED_HOSTS` | none | Names under which the server may be reached, besides `localhost`, IP addresses and `AUTOPROMPTIX_HOST`, comma-separated |
| `AUTOPROMPTIX_CORS_ORIGINS` | port 3000 on this computer | Other websites that may call the API, comma-separated |

For any other model, subclass `LLMProvider` and pass an instance to `set_provider()`.

**There is no login.** By default only your own computer can connect. Read
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) before you change `AUTOPROMPTIX_HOST`.

Calls to decorated functions are logged with their arguments and results in the local database. Do
not decorate functions that handle secrets.

## Documentation

- [API reference](docs/API.md)
- [Deployment and Docker](docs/DEPLOYMENT.md)
- [Dashboard development](dashboard/README.md)
- [Upgrading from 1.0](MIGRATION_GUIDE.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## License

Apache License 2.0, see [LICENSE](LICENSE).
