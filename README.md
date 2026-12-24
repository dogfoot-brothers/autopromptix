# AutoPromptix

Test AI functions like ordinary code, and let AutoPromptix look for better prompts.

You decorate a function and give it a few inputs with the output you expect. AutoPromptix runs
the function, scores what comes back, tries other prompts, and keeps one only if it measured
better. Every run is stored, so you can see how a function's quality changes over time.

- **Decorators** that add tests to existing functions, sync or async
- **Test and improve loop** that compares every new prompt with the unchanged function on the same cases
- **Scoring** by text similarity, by your own function, or by an LLM judge
- **Prompt optimizer** that turns a short request into a better prompt, with live progress
- **Prompt history** with comparisons, **reports** as HTML, Markdown, CSV, JSON and JUnit, and
  **insights** into regressions and unstable cases
- **Web dashboard** that installs like an app on phones and computers, REST, GraphQL and Socket.IO API
- **For teams**: login with roles, API tokens, comments, an activity log and webhooks
- **In CI**: exit codes, a GitHub Action and a Jenkins step
- **Local storage** in SQLite; no account or server needed. PostgreSQL and MongoDB work too
- **OpenAI, Anthropic, Gemini**, any LangChain chat model, and plugins for everything else

## Installation

Python 3.11 or newer. From a checkout:

```bash
pip install -e ".[ai]"
```

The extras in brackets add optional packages. Combine them with commas.

| Extra | Adds |
|---|---|
| `openai`, `anthropic`, `gemini` | The SDK of that provider |
| `langchain` | Use of LangChain chat models |
| `postgres`, `mongodb`, `redis`, `graphql` | That database, the shared cache, the GraphQL endpoint |
| `ai`, `server`, `all` | The three providers, everything in the row above, everything |

The dashboard's web page has to be built once, with Node.js 22.12 or newer:

```bash
cd dashboard/frontend
npm ci
npm run build
```

To use a real model, copy `.env.example` to `.env` and set `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`
or `GEMINI_API_KEY`. Without a key a mock model answers: fine for trying things out, but its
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

If the function yields its answer in pieces, they are collected first.

Instead of a list, `test_cases` can be a function that returns one, or the path of a `.csv`,
`.json`, `.jsonl` or `.yaml` file. A CSV file needs a column `input`; `expected_output`, `weight`,
`tags` and `description` are optional.

Cases can also come from a **test data pool**, a JSON file in `test_data_pools/` that you can edit
in the dashboard. The pool named like the function is used automatically; name another one with
`test_data_pool="..."`.

### Scoring

| `scorer=` | Score |
|---|---|
| not given | Similarity to the expected output: 1 if equal, otherwise the mean of word-count cosine and ROUGE-L |
| a function | `scorer(output, expected)` returns 0 to 1 |
| `"llm"` | The configured LLM grades the output by meaning |
| another name | A scorer from a [plugin](#plugins) |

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

### What can be decorated

Functions, async functions, generators that stream their answer, and methods. For a method, a test
run makes a new object without arguments for every case. If your class needs arguments, decorate a
small function that creates the object and calls the method.

The order of several decorators does not matter for AutoPromptix. One of your own between two of ours
is tested too, if it uses `functools.wraps`.

A decorated function behaves like the original. Calls are logged when they are finished; of a
stream, the log keeps the first 1000 parts.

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
| `concurrency` | `1` | Cases to run at the same time, up to 64. The function must allow that |
| `test_types` | none | Also try `system_prompt` variations, `temperature` or `top_k` values |
| `prompt_variations` | three built-in additions | Complete prompts to try with `test_types=["system_prompt"]` |
| `client` | by API key | Provider that writes improved prompts: `openai`, `anthropic`, `gemini`, `mock`, or one from a plugin |
| `config_file` | none | JSON or YAML file with any of these settings |

`@autopromptix(role=..., temperature=..., max_tokens=..., top_k=...)` accepts the same settings and
makes the model settings available through `use_param()`.

A setting that can never work, such as `target_score=85`, is an error as soon as the module is
loaded. Without settings, the parentheses are optional.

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
so on). Additions that helped in earlier runs are tried first.

The highest of several scores is often luck. A version that scores higher is therefore measured a
second time, together with the version it has to beat, and is adopted only if its lead is larger than
what two measurements of the same version differ by. The report shows the second score. This takes
two more rounds of calls per winner. Luck still wins now and then: in a simulation with 12 cases and
equally good prompts, about 1 run in 10 reported an improvement instead of 5 in 10. With more cases
or `repeat`, smaller real improvements are found.

The search uses the same cases that measure the result, so a prompt can fit those cases too
closely. Use enough varied cases, and check the new prompt on others before you rely on it.

## Optimizing a single prompt

When you have a request rather than a function, use the Optimize page of the dashboard, the
[API](docs/API.md), or:

```bash
autopromptix optimize "Write an apology email" --product Acme --exclude impossible --require "Offer a refund"
```

It generates variations, scores the answer to each one, and has the LLM refine the best one.

For several requests, `autopromptix optimize --file requests.yaml` reads a list. Each entry has
`user_input` and, if needed, the other fields of the [API](docs/API.md#prompt-optimization).

## Looking back

```bash
autopromptix prompts my_app.classify_review              # every prompt so far, with its score
autopromptix prompts my_app.classify_review --diff 1 3   # what changed
autopromptix insights                                    # regressions, unstable and failing cases
autopromptix report --output report.html                 # or .md, .csv, .json, .xml (JUnit)
```

The dashboard shows the same. There you can also save a prompt of your own and test it against the
one in your code.

Insights come from the recorded runs by fixed rules, without an LLM. Scores are compared only
between runs with the same cases.

## In CI

On GitHub, use the action of this repository:

```yaml
- uses: actions/checkout@v7
- uses: dogfoot-brothers/autopromptix@dev
  with:
    targets: my_app.py
    fail-under: 0.8
    python-version: '3.13'
  env:
    OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

It shows the report on the page of the run and uploads it. If your functions need other packages,
set up Python and install them first, and leave out `python-version`. [action.yml](action.yml)
lists all settings. For Jenkins, see [integrations/jenkins](integrations/jenkins/README.md).

Anywhere else, the command line is enough:

```bash
pip install "autopromptix[ai] @ git+https://github.com/dogfoot-brothers/autopromptix"
autopromptix test my_app.py --fail-under 0.8 --report report.xml --report report.html
```

Exit codes: 0 all functions reached the target, 1 at least one did not, 2 the file could not be
loaded or a function could not be tested, 3 a budget ended a run early. The other functions are tested all the same.
`--json` prints full reports. A function that could not be tested has only `function_id`, `passed`
and `error`.

## For a team

Everybody who works on the same prompts can use one server with one database. Login is off until you
add the first user, on the computer where the server runs:

```bash
autopromptix user add ann --role admin    # asks for a password
autopromptix user token ann --name ci     # a token for scripts
```

| Role | May |
|---|---|
| `viewer` | See everything, download reports |
| `member` | Also run tests, optimize, save prompts, edit pools, comment |
| `admin` | Also manage users and webhooks |

One server is one workspace: everybody sees all of its functions. Teams that must not see each
other's data need servers with separate databases.

**Webhooks** tell other systems when a function passes or misses its target, a better prompt is
found, or somebody comments. Add them under Settings. **Notifications** of the same events appear on
your device while the dashboard is open, also in the background; use the bell in the top bar.

Read [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) before other computers can reach the server.

## Plugins

A plugin adds scorers, LLM providers, databases or report formats by name:

```python
# my_plugin.py
def setup(plugins):
    plugins.add_scorer("exact", lambda output, expected: float(output == expected))
    plugins.add_provider("my-model", MyProvider)       # a subclass of LLMProvider
    plugins.add_report("txt", lambda reports: ...)     # for --report result.txt
    plugins.add_storage("mydb", MyBackend)             # for mydb:// addresses
```

Set `AUTOPROMPTIX_PLUGINS=my_plugin:setup`, or offer it in a package of your own through the entry
point group `autopromptix.plugins`. Then use `scorer="exact"` or `client="my-model"`.

A LangChain chat model needs no plugin:

```python
from autopromptix.core import LangChainProvider, set_provider

set_provider(LangChainProvider(my_chat_model))
```

## Configuration

Set these in the environment or in `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | none | Enables the provider. If several are set, the first in this order wins |
| `AUTOPROMPTIX_PROVIDER` | by key | Force `openai`, `anthropic`, `gemini`, `mock` or one from a plugin |
| `OPENAI_MODEL` | `gpt-4o-mini` | |
| `OPENAI_BASE_URL` | OpenAI | A compatible server such as Ollama (set any `OPENAI_API_KEY`) |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | |
| `GEMINI_MODEL` | `gemini-3.8-flash` | |
| `AUTOPROMPTIX_HOST` | `127.0.0.1` | Address to listen on |
| `AUTOPROMPTIX_API_PORT`, `AUTOPROMPTIX_DASHBOARD_PORT` | `8000`, `8001` | |
| `AUTOPROMPTIX_STORAGE_DIR` | `autopromptix_data` | Folder of the SQLite database |
| `AUTOPROMPTIX_DATABASE_URL` | SQLite | `postgresql://user:password@host/name` or `mongodb://host/name` |
| `AUTOPROMPTIX_CACHE` | off | Reuse LLM replies to equal requests: `memory`, or `redis://host:6379/0` to share them. Hides that a model answers differently each time |
| `AUTOPROMPTIX_CACHE_SECONDS` | one day | How long replies are kept |
| `AUTOPROMPTIX_AUTH` | off | `required`: refuse everybody until the first user exists |
| `AUTOPROMPTIX_PLUGINS` | none | Plugins as `module:function`, comma-separated |
| `AUTOPROMPTIX_POOLS_DIR` | `test_data_pools` | Pool folder |
| `AUTOPROMPTIX_ALLOWED_HOSTS` | none | Names under which the server may be reached, besides `localhost`, IP addresses and `AUTOPROMPTIX_HOST`, comma-separated |
| `AUTOPROMPTIX_CORS_ORIGINS` | port 3000 on this computer | Other websites that may call the API, comma-separated |

For any other model, subclass `LLMProvider` and pass an instance to `set_provider()`, or write a
[plugin](#plugins).

**Without users there is no login**, and by default only your own computer can connect. Read
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) before you change `AUTOPROMPTIX_HOST`.

Calls to decorated functions are logged with their arguments and results in the database. Do
not decorate functions that handle secrets.

## Documentation

- [Test data pools](docs/TEST_DATA.md): edit, generate, check and compare test cases
- [API reference](docs/API.md)
- [Analysis and monitoring](docs/MONITORING.md): trust in scores, failures, comparing prompts, alerts
- [Token usage, cost and budgets](docs/USAGE_AND_BUDGETS.md)
- [Deployment and Docker](docs/DEPLOYMENT.md), [Kubernetes](deploy/kubernetes/README.md)
- [Jenkins](integrations/jenkins/README.md)
- [Dashboard development](dashboard/README.md)
- [Upgrading from 1.0](MIGRATION_GUIDE.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## License

Apache License 2.0, see [LICENSE](LICENSE).
