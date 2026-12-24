# Tests in CI

A changed prompt, another model or an update of a package can make answers worse without any error.
Running the prompt tests for every change shows it before your users do.

`autopromptix test` ends with an exit code that every CI system understands:

| Exit code | Meaning |
|---|---|
| 0 | All functions reached their target |
| 1 | At least one function missed its target |
| 2 | A file could not be loaded, or a function could not be tested. The other functions are tested all the same |
| 3 | A [budget](USAGE_AND_BUDGETS.md#in-ci) ended a run early |

In CI, functions are only tested, not improved, unless you ask for it with `--improve`. To limit what
that costs, use `--max-tokens` or `--max-cost`, and [`--priority high`](TEST_DATA.md#priority-or-weight)
for the most important cases only.

## GitHub

Use the action of this repository:

```yaml
name: Prompt tests
on:
  pull_request:
  schedule:
    - cron: '0 3 * * 1'   # every Monday: the model behind the API can change too

permissions:
  contents: read

jobs:
  prompts:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dogfoot-brothers/autopromptix@dev
        with:
          targets: my_app.py
          fail-under: 0.8
          python-version: '3.13'
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

It shows the report on the page of the run and uploads it as HTML, JSON and JUnit. If your functions
need other packages, set up Python and install them first, and leave out `python-version`.
[action.yml](../action.yml) lists all settings.

GitHub gives no secrets to pull requests from forks. The functions then get the mock model, whose
answers miss the target. Skip the job for them:

```yaml
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
```

## Jenkins

See [integrations/jenkins](../integrations/jenkins/README.md).

## Anywhere else

The command line is enough. Install the package:

```bash
pip install "autopromptix[ai] @ git+https://github.com/dogfoot-brothers/autopromptix"
```

Then test, and keep the reports:

```bash
autopromptix test my_app.py --fail-under 0.8 --report report.xml --report report.html
```

`report.xml` is in the JUnit format, which GitLab, Jenkins, Azure DevOps and others can display.
`--json` prints full reports for your own scripts. A function that could not be tested has only
`function_id`, `passed` and `error` there.

## Together with pytest

If your project already runs pytest, a prompt test can be one of its tests:

```python
import my_app  # noqa: F401  (its functions register when it is imported)
from autopromptix import test_runner


def test_prompt_quality():
    report = test_runner.run("my_app.classify_review", auto_improve=False)
    assert report.passed, f"{report.initial_score:.2f} is below {report.target_score}"
```

## A test that does not cry wolf

A model does not answer the same way each time. A test that fails now and then for no reason is soon
ignored.

- **Set the target below the usual score**, not at the best one. `--fail-under` sets it for all functions
  of the command, `target_score` in the decorator for one.
- **Use enough cases.** With 5 cases, a single odd answer costs 0.20.
- **Name the exact model** if your provider offers dated versions, and update it on purpose.
- **Score with code** where you can. [A judge](SCORING.md#an-llm-as-the-judge) adds its own variation.

## Time and cost

Each case is one paid call, and one more with `scorer="llm"`.

- `--concurrency 8` runs eight cases at the same time. The function must allow that, and so must the
  rate limit of your provider.
- `--function NAME` tests one function only.
- `AUTOPROMPTIX_CACHE=redis://...` reuses replies to equal requests, also between runs. Then only changed
  prompts and cases cost something, but a model that changed behind the API goes unnoticed. `memory`
  works only within one run.

## Keep the history

A CI job starts with an empty folder, so its results are gone afterwards, except for the reports. To
see them in the dashboard and in `autopromptix insights`, let the job write to a database that the server
uses too: set `AUTOPROMPTIX_DATABASE_URL` as a secret, and add the extra `postgres` or `mongodb`. See
[Databases](DEPLOYMENT.md#databases).
