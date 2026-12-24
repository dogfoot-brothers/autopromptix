# Writing tests

How to make a function testable, where its test cases come from, and every setting of the decorator.
If you are new here, start with [Getting started](GETTING_STARTED.md).

## Make your function testable

Suppose you have this function:

```python
from openai import OpenAI

client = OpenAI()


def summarize(text):
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "Summarize the text in one sentence."},
            {"role": "user", "content": text},
        ],
    )
    return response.choices[0].message.content
```

Two changes are enough. Wrap the prompt in `use_prompt()`, and add the decorator:

```python
from autopromptix import autopromptix, use_prompt


@autopromptix.test(
    test_cases=[("The meeting on Monday was moved to Tuesday.", "The meeting is on Tuesday.")],
    scorer="llm",
)
def summarize(text):
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": use_prompt("Summarize the text in one sentence.")},
            {"role": "user", "content": text},
        ],
    )
    return response.choices[0].message.content
```

The model call stays yours; below, `my_model(prompt, input)` stands for it. AutoPromptix only sees what goes in and what comes out, so any provider,
model or framework works. The examples show it for [OpenAI](../examples/openai_function.py),
[Anthropic](../examples/anthropic_function.py) and [LangChain](../examples/langchain_model.py).

### How AutoPromptix finds the prompt

It can try other prompts if the function gets its prompt in one of these ways:

- `use_prompt("...")` in the function body
- a `system_prompt` argument
- a `prompt` or `prompt_template` argument with a default text

Without any of them the function is tested all the same, but only as it is.

The text given to `use_prompt()` has to be the same for every case. If a part of it varies, mark that
part and fill it in afterwards. New prompts keep names in `{braces}`:

```python
@autopromptix.test(test_cases=[({"text": "Good morning", "language": "German"}, "Guten Morgen")])
def translate(text, language):
    prompt = use_prompt("Translate the text into {language}.").replace("{language}", language)
    return my_model(prompt, text)
```

Use `replace()` as above and not `format()`, which fails when a new prompt contains other braces, for
example a piece of JSON.

### Temperature and other parameters

`use_param("temperature", 0.7)` or a `temperature` argument allows `test_types=["temperature"]`, which
tries several values. `top_k` works alike. A parameter that the provider does not accept is not
tried: neither of them for Claude, `top_k` for OpenAI.

### What can be decorated

Functions, async functions, generators that stream their answer, and methods. The pieces of a stream
are collected first. For a method, a test run makes a new object without arguments for every case. If
your class needs arguments, decorate a small function that creates the object and calls the method.

The order of several decorators does not matter for AutoPromptix. One of your own between two of ours
is tested too, if it uses `functools.wraps`.

A decorated function behaves like the original. Calls are logged when they are finished; of a
stream, the log keeps the first 1000 parts.

### What to watch out for

- **The function really runs**, once per case and prompt. If it sends mail or writes to a database, put
  the part that asks the model into a function of its own and decorate that one.
- **Secrets.** Every call of a decorated function is recorded with its arguments and result in your
  database, also in normal use. Do not decorate functions that handle secrets.
- **An error is a result.** A function that raises an error scores 0 for that case, and the other
  cases go on.

## Test cases

| Form | Meaning |
|---|---|
| `"text"` | Only an input |
| `("input", "expected")` | An input and the expected output. In JSON and YAML: `["input", "expected"]` |
| `{"input": ..., "expected_output": ..., "weight": 2}` | The same with more settings: `id`, `weight`, `priority`, `tags`, `category`, `description` |

The input is passed as the function's first argument, not counting the prompt and the parameters
under test. If it is a dict whose keys are all parameters of the function, it is passed as keyword
arguments. A list always means a pair; to pass a list to the function, write `{"input": [...]}`.

The score of a run is the average over its cases. A case with `weight` 2 counts twice.

A case without an expected output, in a function without a scorer, counts as 1 if the function runs
without an error. That finds crashes, but says nothing about the answers. The report says so.

Cases with `"priority": "high"` run first, and `autopromptix test --priority high` runs only them, see
[Priority or weight?](TEST_DATA.md#priority-or-weight)

### From a file

`test_cases` can be the path of a `.csv`, `.json`, `.jsonl` or `.yaml` file. A CSV file needs a column
`input`; `expected_output`, `weight`, `priority`, `tags` (separated by `;`), `category`, `id` and
`description` are optional.
For example `tickets.csv`:

```csv
input,expected_output,weight,tags
I was charged twice this month,billing,2,payment;urgent
The app crashes when I log in,technical,1,login
```

```python
@autopromptix.test(test_cases="tickets.csv")
def route_ticket(ticket):
    return my_model(use_prompt("Billing, technical or other?"), ticket)
```

A relative path counts from the folder in which you start the command. To make it independent of that,
build it from `__file__`, as in [this example](../examples/cases_from_file.py).

`test_cases` can also be a function without arguments that returns a list or a path, for example to
read cases from a database.

### From a test data pool

A pool is a JSON file in `test_data_pools/` that you can edit in the dashboard. The pool named like the
function is used automatically, in addition to `test_cases`. `test_data_pool="..."` names another one.

```python
from autopromptix import TestDataPool, test_data_manager

pool = TestDataPool("route_ticket", description="Typical tickets")
pool.add_test_case("Where is my invoice?", "billing", tags=["short"])
pool.add_test_case("", "other", case_type="edge_cases")
test_data_manager.create_pool(pool)
```

This writes `test_data_pools/route_ticket_test_cases.json`. Put the pools into Git, so that everybody
tests with the same cases. [Test data pools](TEST_DATA.md) shows how to edit, generate, check and
compare them.

## All settings of `@autopromptix.test`

| Setting | Default | Meaning |
|---|---|---|
| `test_cases` | none | [See above](#test-cases) |
| `test_data_pool` | the function's name | Pool to take more cases from |
| `expected_output` | none | For cases without their own: a text, a file path, or `file.txt/@L31` for one line |
| `scorer` | similarity | How outputs are scored, see [Scoring](SCORING.md) |
| `target_score` | `0.85` | Average score to reach |
| `max_iterations` | `10` | Most prompt versions per run |
| `auto_improve` | `True` | Whether a run looks for better prompts. `autopromptix test` does so only with `--improve` |
| `concurrency` | `1` | Cases to run at the same time, up to 64. The function must allow that |
| `repeat` | `1` | How often to run each case, up to 20. Its score is the average, see [Can I trust this score?](MONITORING.md#can-i-trust-this-score) |
| `holdout` | `0.25` from 8 cases on, else `0` | Share of the cases, up to `0.5`, that the LLM does not see when it writes prompts, see [Improving prompts](IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see) |
| `test_types` | none | Also try `system_prompt` variations, `temperature` or `top_k` values |
| `prompt_variations` | three built-in additions | Complete prompts to try with `test_types=["system_prompt"]` |
| `client` | by API key | Provider that writes improved prompts and grades with `scorer="llm"`: `openai`, `anthropic`, `gemini`, `claude-code`, `codex`, `mock`, or one from a plugin |
| `config_file` | none | JSON or YAML file with any of these settings. Its values win |

`@autopromptix(role=..., temperature=..., max_tokens=..., top_k=...)` accepts the same settings and
makes the model settings available through `use_param()`.

A setting that can never work, such as `target_score=85`, is an error as soon as the module is
loaded. Without settings, the parentheses are optional.

With `config_file`, people who do not write Python can change the tests. For example `route.yaml`:

```yaml
target_score: 0.8
test_cases:
  - ["Where is my invoice?", "billing"]
  - input: The app crashes
    expected_output: technical
    weight: 2
```

```python
@autopromptix.test(config_file="route.yaml")
def route_by_file(ticket):
    return my_model(use_prompt("Billing, technical or other?"), ticket)
```

## Run it

```bash
autopromptix test my_app.py
```

[The command line](CLI.md#autopromptix-test) describes the options. From Python:

```python
from autopromptix import test_runner

report = test_runner.run("my_app.route_ticket", auto_improve=False)
report.passed          # does the function reach the target as it is?
report.initial_score   # its score
report.best_score      # the best score of any version tried
report.best_prompt     # the prompt behind it
```

[Reading a run report](RUN_REPORTS.md) explains the rest of it.
