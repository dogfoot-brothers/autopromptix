# Token usage, cost and budgets

AutoPromptix records the tokens of the LLM calls it sees, computes what they cost from prices that
you enter, and stops testing when a budget is used up.

- [What is recorded](#what-is-recorded)
- [Prices](#prices)
- [Statistics, reports and suggestions](#statistics-reports-and-suggestions)
- [Budgets](#budgets)
- [In CI](#in-ci)
- [API](#api)
- [Limits](#limits)

## What is recorded

Every call through `ask_llm()` with the provider, the model, input and output tokens, how long it
took, the function, the test run and what it was for:

| Purpose | Calls |
|---|---|
| `function` | of a function while it is tested |
| `judge` | of a scorer, for example `scorer="llm"` |
| `improver` | to write a better prompt for a function |
| `optimizer` | of the prompt optimizer |
| `test_data` | that write or sort test cases for a pool |
| `analysis` | that explain failed cases |
| `call` | everything else, such as your application calling a decorated function |

The tokens are those that the provider reports. OpenAI, Anthropic, Gemini and LangChain models
do, if the server or the chat model tells them. **What is not reported is unknown, and never counted
as 0.** Answers from the [cache](CONFIGURATION.md#model) use nothing; they appear as saved. The mock
provider is not recorded.

**A function that uses an SDK directly** has to report its tokens itself:

```python
from autopromptix.core import report_usage

@autopromptix.test(test_cases=[...])
def answer(question):
    reply = client.chat.completions.create(model="my-model", messages=[...])
    report_usage(reply.usage.prompt_tokens, reply.usage.completion_tokens, model="my-model")
    return reply.choices[0].message.content
```

`input_tokens` is all of the input. `cached_tokens` and `cache_write_tokens` say how much of it the
provider read from or wrote to its prompt cache. Anthropic counts these separately, so add them up.

**Your own provider** calls `report_usage(input_tokens, output_tokens)` in `ask()`. Without that it
works as before, and its tokens are unknown.

Usage is deleted together with old runs, but never before it is 31 days old, because budgets for a
month need it.

## Prices

AutoPromptix ships no prices: they change, and depend on your contract. Copy them from your
provider, in US dollars for a million tokens:

```bash
autopromptix price my-model --input 1.5 --output 6
autopromptix price my-model --input 1.5 --output 6 --cached-input 0.15 --cache-write 1.9
autopromptix prices
autopromptix price my-model --remove
```

Use the model name that `autopromptix usage` shows. Admins can also enter prices on the page
**Usage** of the dashboard.

- Prices apply to all recorded usage, also from before. The report of a test run keeps the cost as it
  was at the time of the run.
- A model without a price has tokens, but its cost is unknown. A sum that includes it says "at
  least".
- Cached input without a price of its own is charged like other input, which is too much rather than
  too little. Writing to a prompt cache costs more than other input, so without a price the cost is
  unknown.
- A price of 0 is right for a model on your own computer.
- One price per model: discounts for batches and higher prices for long inputs are not considered.
- Anthropic does not bill some requests that a model declined before it wrote anything, but reports
  their tokens all the same. They count in full.

## Statistics, reports and suggestions

The page **Usage** shows tokens and cost in one table. **View** chooses what a row is: a day, a call,
a model, a function or a purpose. On the command line:

```bash
autopromptix usage                            # the last 30 days, by model
autopromptix usage --days 7 --by function     # or purpose, day, call
autopromptix usage --function app.answer --json
autopromptix usage --output usage.html        # or .md, .csv, .json
```

**Per call** lists the newest 100 calls. All that a function asked the LLM in one call is one row,
in ordinary calls and in test runs, where scoring an answer has a row of its own. Other work, such as
improving a prompt, has a row for each LLM call, and so has usage that an earlier version recorded.
"LLM time" adds up the requests, also those at the same time. It is missing if one of them failed or
did not come from `ask_llm()`. The files of `--output` have no list of calls.

Every test run has its own usage, in the dashboard, on the command line and in its reports. Its
versions show the tokens that the function alone needed, as if nothing came from the cache, so that
they can be compared.

**Suggestions** name the numbers behind them. They need no LLM. From the newest complete run of each
function with a real LLM:

| Suggestion | When |
|---|---|
| Fewer tokens | A version scores at most 0.02 less with at least 20% fewer tokens |
| Expensive gain | The best version scores at most 0.02 more, but needs at least 20% more tokens |
| Faster | A version that scores at most 0.02 less is at least 20% and half a second faster |
| Slow cases | Cases take three times as long as the median, and at least half a second more |
| Costly scoring | At least half of the tokens went into scoring |

Times are only compared for at least three cases (five for slow cases) that did not come from the cache.

From the newest 1000 ordinary calls of the last 30 days, if there are at least 50 and they used an LLM:

| Suggestion | When |
|---|---|
| Repeated calls | At least 20% had the same input as another call within `AUTOPROMPTIX_CACHE_SECONDS`, the cache is off, and the function uses `ask_llm()`. Calls with objects of your own do not count as the same |
| Long input | An LLM call reads at least 2000 tokens on average, less than 10% of them from the provider's prompt cache. Only if the provider reports that |
| Slow code | A call takes at least a second, and less than half of it is spent waiting for the LLM |
| Calls in turn | A call takes at least a second and asks the LLM several times, and these requests together take about as long as the call |

The last two need the time of every request. So there are none if requests failed, or if the function
has fewer LLM calls than calls.

From the newest [comparison](MONITORING.md#comparing-prompts-and-models) with at least five cases: a
prompt or model that scores at most 0.02 less than the best one and costs at least 20% less, or is at
least 20% and half a second faster. The cost needs [prices](#prices). There is none if that is already
the prompt in the code with the usual model.

## Budgets

A budget limits tokens or US dollars for each run, day or month (UTC), for everything or for one
function:

```bash
autopromptix budget add 100000 --per day
autopromptix budget add 5 --unit cost --per month --warn-at 0.5
autopromptix budget add 20000 --per run --function app.answer
autopromptix budget list
autopromptix budget change 1 --amount 200000
autopromptix budget remove 1
```

In the dashboard, admins manage them on the page **Usage**.

**What counts:** tests, scoring, improving, optimizing, writing or sorting test cases, and explaining
failures. Ordinary calls (`call`) are neither counted nor stopped, so that a budget for testing cannot
break your application. [A budget of their own](MONITORING.md#cost-of-ordinary-calls), added with
`--for calls`, warns and stops nothing. For budgets per run, one optimization, one comparison and one refactoring
are a run each. Writing test cases and explaining failures belong to no run, so only budgets per day
and month limit them.

**When a budget is used up**, the next LLM call is not made and the run ends:

- What was measured is kept, and the report says why the run ended.
- If the unchanged function was not measured on every case, the run is *incomplete*: it does not pass,
  whatever the score is, and is left out of trends and of the prompt history.
- If only the search for better versions was cut short, the result of the function and the best
  version confirmed so far stand.

The budget is checked before each call, and nobody knows before a call how much it will use. A run can
therefore go over by the calls that are under way: one, or as many as `concurrency` allows.

**When tokens or prices are unknown**, a budget cannot be kept. By default it then stops:

- A budget in dollars stops before the first call of a model without a price.
- Any budget stops after a call that did not tell its tokens.

With `--allow-unknown` the work goes on, unknown usage counts as nothing, and the report says so.

**Alerts:** at 80% of a budget (`--warn-at`) the event `budget.warning` is sent, and at 100%
`budget.exceeded`, once for each period or run. They go to [webhooks](API.md#webhooks) and open
dashboards. Webhooks from before this version keep their list of events; add them again to get
these.

## In CI

`--max-tokens` and `--max-cost` limit one command, all functions together:

```bash
autopromptix test my_app.py --max-tokens 50000
autopromptix optimize "Write a product description" --max-cost 0.50
```

| Exit code | Meaning |
|---|---|
| 0 | All functions reached their target |
| 1 | At least one did not |
| 2 | Something could not be loaded or tested |
| 3 | A budget ended a run early |

If several apply, 2 comes before 3, and 3 before 1. `autopromptix budget check` ends with 3 when a
budget for the day or the month allows no more calls, for example to skip a job.

The [GitHub Action](../action.yml) has the inputs `max-tokens` and `max-cost`, the
[Jenkins step](../integrations/jenkins/README.md) `maxTokens` and `maxCost`. A CI job usually starts
with an empty database, so budgets for a day or a month and prices need a shared one
(`AUTOPROMPTIX_DATABASE_URL`).

## API

Reading needs the role `viewer`, changing `admin`.

| Endpoint | |
|---|---|
| `GET /api/usage?days=30&function_id=` | `totals`, `by_day`, `by_model`, `by_function`, `by_purpose`, `models_without_price` |
| `GET /api/usage/calls?days=30&function_id=&limit=100` | `calls`, the newest first, and `more` if there are others. At most 500 |
| `GET /api/usage/suggestions?function_id=` | `suggestions` with `kind` and `message` |
| `GET /api/usage/report?format=html&days=30&function_id=` | A file: `html`, `md`, `csv` or `json` |
| `GET /api/usage/prices` | `prices` |
| `POST /api/usage/prices` | `{"model", "input_price", "output_price", "cached_input_price", "cache_write_price"}`, the last two optional (201). Replaces an earlier price |
| `DELETE /api/usage/prices/{model}` | |
| `GET /api/budgets` | `budgets` with `spent` and `state`: `ok`, `warning`, `exceeded` or `unknown` |
| `POST /api/budgets` | `{"amount", "unit", "period", "function_id", "warn_at", "unknown_usage", "covers"}`, all but `amount` optional (201). `covers` is `tests` or `calls` |
| `PATCH /api/budgets/{id}` | `amount`, `warn_at`, `unknown_usage` |
| `DELETE /api/budgets/{id}` | |

In all sums, `null` means unknown, and `cost_complete` is false when a cost is only a part.

The report of a run has `usage`, `stopped` (the reason, or `null`) and `incomplete`.
`POST /api/prompt-optimization/optimize` answers 402 when a budget does not allow even the first
result; otherwise the result has `usage` and `stopped`.

## Limits

- Calls that neither go through `ask_llm()` nor are reported with `report_usage()` are invisible, and
  no budget can stop them. The report of a run says so if a budget applies and no call was seen.
- A function that reports its own usage is stopped between test cases, not between its calls.
- A function that starts its own threads loses the connection to its test run, unless it runs them in
  a copy of the context (`contextvars.copy_context().run`). Its calls then count as ordinary ones.
- A request that fails without telling its tokens counts as a failed call without tokens. If the
  provider charges for it, the sum is too low.
- GraphQL does not offer usage and budgets.
