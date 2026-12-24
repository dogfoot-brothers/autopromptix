# Writing a plugin

A plugin adds scorers, LLM providers, databases or report formats that can then be used by name. You need
one only for that: a scorer for a single project can also be passed as a function, and a provider with
`set_provider()`.

## A first plugin

A plugin is a function that gets the registry and adds to it. Save this as `my_plugin.py`:

```python
def exact(output, expected):
    """1 if both are the same apart from case and spaces."""
    return float(str(output).strip().lower() == str(expected).strip().lower())


def setup(plugins):
    plugins.add_scorer("exact", exact)
```

Use it in `my_app.py`:

```python
import autopromptix


@autopromptix.test(test_cases=[("hello", "HELLO")], scorer="exact")
def shout(text):
    return text.upper()
```

Name the plugin in `AUTOPROMPTIX_PLUGINS`, here for one command. You can also put the variable into `.env`:

```bash
AUTOPROMPTIX_PLUGINS=my_plugin:setup autopromptix test my_app.py
```

```text
PASS  my_app.shout  score 1.00 (target 0.85, 1 cases)
      How far to trust the score: low (0.17)
        1 case: with so few, the share of passed cases in real use can be anywhere from 21% to 100%.

1 passed, 0 failed
```

In PowerShell, write `$env:AUTOPROMPTIX_PLUGINS = "my_plugin:setup"` on a line of its own first. Several
plugins are separated by commas. `:setup` can be left out, since `setup` is the default name.

Python has to find the module: it lies in the folder of `my_app.py`, or it is installed. Plugins are
loaded when a name is first looked up. A plugin that raises an error is logged and skipped, so if a name is
unknown, look for `The plugin ... could not be loaded` above it.

## Scorers

`add_scorer(name, function)`. The function gets the output and the expected output and returns a number
from 0 to 1. [Scoring](SCORING.md#a-scorer-of-your-own) has examples.

## Providers

`add_provider(name, factory)`. The factory is called without arguments and returns an `LLMProvider`, so a
subclass can be passed as it is:

```python
import asyncio

from autopromptix import LLMProvider, ask_llm, plugins


class ShoutingProvider(LLMProvider):
    name = "shouting"
    # Settings that the API rejects. They are left out, and test runs do not try them.
    unsupported = ("top_k",)

    async def ask(self, system_prompt, user_input, **kwargs):
        # Call your model here. kwargs holds what was given to ask_llm(), such as temperature.
        return user_input.upper()


plugins.add_provider("shouting", ShoutingProvider)
print(asyncio.run(ask_llm("Answer loudly.", "hello", "shouting")))
```

`AUTOPROMPTIX_PROVIDER=shouting` makes it the default for everything. `client="shouting"` in the decorator
uses it only to write better prompts and to grade.

- Let errors of the API pass. A failed case shows them, and the run goes on.
- `ask()` can run in several threads and event loops at the same time. Create the client of an async SDK
  inside `ask()`, not once in `__init__`.
- Set `is_mock = True` if the answers are made up. The provider is then not asked to write better prompts, and
  the dashboard says that no real model answers.

A LangChain chat model needs no plugin:

```python
from langchain_core.language_models import FakeListChatModel

from autopromptix import LangChainProvider, set_provider

my_chat_model = FakeListChatModel(responses=["positive"])  # or ChatOpenAI(...), ChatOllama(...)
set_provider(LangChainProvider(my_chat_model))
```

## Report formats

`add_report(name, function)`. The function gets a list of run reports as dicts and returns the text of the
file. The name is the ending: this one is used for `--report result.txt`.

```python
from autopromptix import plugins, render_reports, test_runner


def as_text(reports):
    lines = []
    for report in reports:
        if "error" in report:  # The function could not be tested.
            lines.append(f"{report['function_id']}: {report['error']}")
        else:
            lines.append(f"{report['function_id']}: {report['initial_score']:.0%}")
    return "\n".join(lines) + "\n"


plugins.add_report("txt", as_text)
report = test_runner.run("my_app.classify_review")
print(render_reports([report.to_dict()], "txt"))
```

[The Python reference](PYTHON.md#testrunreport) lists the fields of a report.

## Databases

`add_storage(scheme, factory)`. The factory gets the address in `AUTOPROMPTIX_DATABASE_URL` and returns a
`Backend`. This one keeps SQLite, but takes the path of the file from the address:

```python
from pathlib import Path

from autopromptix import StorageManager, plugins
from autopromptix.core.backends import SQLiteBackend, open_backend

plugins.add_storage("file", lambda url: SQLiteBackend(Path(url.removeprefix("file://"))))

# The same happens for AUTOPROMPTIX_DATABASE_URL=file://results.db
storage = StorageManager(backend=open_backend("file://results.db"))
print(storage.get_summary())
```

For a database of another kind, subclass `Backend` in
[autopromptix/core/backends.py](../autopromptix/core/backends.py) and write its methods: `insert`, `find`,
`count`, `average`, `distinct`, `update`, `delete`, `delete_before` and, if there is something to close,
`close`. `TABLES` lists the tables, and `UNIQUE` the values that may occur only once; raise
`DuplicateError` when one does. Then run the tests in
[tests/unit/test_storage.py](../tests/unit/test_storage.py) with your backend.

## Offer it as a package

In a package of your own, an entry point replaces the variable. In its `pyproject.toml`:

```toml
[project.entry-points."autopromptix.plugins"]
my-plugin = "my_plugin:setup"
```

Everybody who installs the package can use the plugin at once.

## Test it

Plugins are remembered for the whole process. `plugins.reset()` forgets them, so call it before and after
each test:

```python
from autopromptix import plugins

plugins.reset()
plugins.add_scorer("exact", lambda output, expected: float(output == expected))
assert plugins.get("scorer", "exact")("a", "a") == 1
plugins.reset()
```
