# Analysis and monitoring

What a score is worth, why cases fail, which prompt is better, and how your functions do in daily
use. Everything here is in the dashboard, the API and the command line.

| Question | Dashboard | Command |
|---|---|---|
| Can I trust this score? | A function's page, under a test run | `autopromptix test` |
| Why did this case fail? | The same place | `autopromptix failures --run RUN_ID` |
| What do the failures have in common? | Insights, and a function's page | `autopromptix failures` |
| Which prompt or model is better, and where? | A function's page | `autopromptix compare my_app.py` |
| Can the prompt be tidied up? | A function's page | `autopromptix refactor my_app.py` |
| Does it still work in daily use? | Monitoring | `autopromptix monitor` |

Nothing here changes your code, and only what is marked with **LLM** asks one.

## Can I trust this score?

A score of 1.0 from three cases is weak evidence. Each run is therefore rated from 0 to 1:

- The basis is the width of the 95% interval (Wilson) around the share of passed cases. Three of
  three passed cases could still mean 44% in real use, twenty of twenty at least 84%. Cases with
  the same input count once, and one heavy case among light ones makes them count like fewer.
- Cases that compare nothing lower it: no expected output and no scorer, a scorer that failed, a
  function that raised an error. Free text that was only compared by its words counts half.
- The spread between attempts lowers it. If each case ran only once, the spread is unknown, which
  costs a fifth.
- Answers of the mock provider are worth nothing.

From 0.75 the rating is high, from 0.5 medium, below that low. It rates the evidence, not the
prompt: a function that fails 50 stable cases has a trustworthy bad score.

**Repeat cases** to measure the spread: `repeat=3` in the decorator, `--repeat 3`, or `"repeat": 3`
in the API, up to 20. The score of a case is then the average, the output shown is that of the worst
attempt, and one attempt with an error fails the case. Every attempt costs a call. Repeated
cases do not use the cache of LLM replies. Earlier runs with the same prompt and the same cases count
as attempts too; with `AUTOPROMPTIX_CACHE` they can look more stable than they are.

## Why did this case fail?

| Diagnosis | Meaning |
|---|---|
| Extra text around the right answer | The expected answer is there, but not alone |
| Wrong format | Not JSON, other fields, other capitals or punctuation |
| Wrong language | Told by the script, or by frequent words in longer texts of six European languages |
| Empty answer, The model declined | |
| Wrong content | None of the above |
| The function raised an error, The answer could not be scored | The prompt was not judged |

Each comes with a suggestion. These are fixed rules and can be wrong. **LLM:** "Ask the LLM" in the
dashboard, or `--llm`, has it explain up to ten failed cases in one request. It is never asked by
itself. Without an API key you get the rules, and a note that says so.

## What do failures have in common?

The failed cases of the newest ten runs are grouped by diagnosis, tag, type (ordinary, edge or
negative cases), expected output, and function. A warning appears where failures concentrate. To
avoid false alarms:

- A case counts once, however often it ran, and as failed if it failed at least every second time.
- A group needs at least three cases inside and three outside.
- The difference must be unlikely to be chance (Fisher's exact test, 5%, divided by the number of
  groups). For two groups that takes about four failing cases against four passing ones.

Runs from before this version have no tags and types. They are grouped by the rest.

## Comparing prompts and models

```bash
autopromptix compare my_app.py --function classify_review --prompts 2 3 --by tag --repeat 3
autopromptix compare my_app.py --function classify_review --model openai:gpt-4o-mini --model anthropic
```

This runs all cases with the prompt in the code and with each saved version, for each model, up to
12 combinations. The table shows the score per **scenario**: a tag of the cases, or their type. A
case with several tags counts in each.

It also shows the seconds per call and, if the [prices](USAGE_AND_BUDGETS.md#prices) are known, the cost of
all cases. The page **Usage** says so if a cheaper or faster one did as well as the best.

A lead is only called clear if it is unlikely to be chance (5%). That takes at least five cases that
all favour the same side.

Models can be compared if the function calls `ask_llm()` without naming a provider. Otherwise you get
an error, not a meaningless table. A comparison is kept, but does not count as a test run, so an
experiment with a weak model does not look like a regression.

## Tidying up a prompt

```bash
autopromptix refactor my_app.py --function classify_review          # only look
autopromptix refactor my_app.py --function classify_review --test   # measure and save
```

| Finding | Rewritten by |
|---|---|
| The same demand twice | a rule |
| Long-winded phrases | a rule |
| Contradictions, such as a short and a detailed answer | the **LLM** |
| Placeholders that the function does not fill in | you |
| More than 400 words | the **LLM** |

With `--test` each rewrite is measured on all cases, starting from the best one so far. It is adopted
only if it scores **at least as well**, and then saved in the prompt history. Copy it into your code
if you like it. Nothing is adopted if the mock provider answered or if no case is judged, since a
worse prompt would then go unnoticed. With few cases "at least as well" can be luck: add `--repeat`.

## Monitoring

Decorated functions record their calls. The server looks for new ones every two seconds and shows
them on the page **Monitoring**, with failures, durations and unusual answers. Test runs are not
included.

The server reads the calls from the database, so your functions can run in other programs and on
other computers, as long as they use the same database. **The monitoring does nothing inside your
functions' process**, so it cannot slow them down or break them. Neither arguments nor answers are
shown or sent, and of an error only its type.

### What is judged, and when

A function is only compared with its own past: the **last 20 calls** with up to 200 before them, of
which there must be **at least 30**. So it takes **50 calls** until anything is judged. The only
exception: **five failures in a row** are reported at once. If a function often fails anyway, it
takes more in a row, up to 14.

| Problem | Reported when |
|---|---|
| Fails more often | The share rose by at least 10 points and is unlikely to be chance (0.01%), or failures in a row |
| More empty answers, more refusals | The same rule |
| Much longer or shorter answers | The same rule for answers that are at least four times as long or short as usual |
| Slower | Half of the calls take longer than nine of ten did before, at least 1.5 times and 0.2 s more than usual |
| More tokens | The same rule for the tokens of all LLM calls inside a call, input and output together: at least 1.5 times and 100 tokens more than usual |

What is normal for a function is no problem: one that usually returns nothing is not reported for
empty answers. In a simulation of 120,000 calls of steady functions that fail in 0 to 50% of the
calls, there was one false alarm.

### Alerts

A problem opens **one** alert, however many calls it affects and however many servers watch the
database. It is sent as the event `alert.opened` to webhooks and open dashboards. When the calls are
halfway back to what was usual, `alert.resolved` follows. A webhook that was added before this
version does not get these events; add it again.

An alert does not close because time passes and the problem becomes the past. If the change is
intended, for example because of a new prompt, choose **Accept as normal**. The function is then
compared only with calls from that moment on, so it takes another 50 until it is judged again.

### Cost of ordinary calls

"More tokens" compares a function with its own past. For a fixed limit, add a budget that is for
calls instead of tests:

```bash
autopromptix budget add 20 --unit cost --per month --for calls
autopromptix budget add 500000 --per day --for calls --function app.answer
```

**It only warns.** At 80% (`--warn-at`) `budget.warning` is sent, and at 100% `budget.exceeded`, once
for each day or month, to webhooks and open dashboards. Your functions go on, and so do tests. The
server looks at it every 30 seconds. The page **Monitoring** shows how much is used.

A limit in dollars needs the [prices of the models](USAGE_AND_BUDGETS.md#prices). What has no price counts
as nothing: the page then says "at least", but there is no warning.

### Limits

- Tokens are known for calls through `ask_llm()` and those reported with `report_usage()`. Others are
  not seen, neither by "More tokens" nor by a budget.
- "More tokens" only looks at calls whose LLM calls all told their tokens, among the newest 2000 LLM
  calls of the function. It starts with the calls that this version records.
- Alerts need a running server, or `autopromptix monitor --watch`.
- An alert is only looked at again when new calls come. If nobody calls the function, it stays open.
- Problems from before the server started are reported with the next call.
- After an incident, its calls are part of the function's past. For the next 200 calls, a similar
  problem has to be more pronounced to be noticed.
- A function that returns a stream is recorded without its text, so its answers cannot be judged.
- More than 500 calls within two seconds are counted, but not all shown one by one.

| Variable | Default | Meaning |
|---|---|---|
| `AUTOPROMPTIX_MONITOR_SECONDS` | `2` | How often the server looks for new calls. `0` turns it off |

`autopromptix monitor` prints the same numbers. It exits with 1 if there are open alerts or a budget
for ordinary calls is used up, for use in scripts.

## API

| Request | Result |
|---|---|
| `GET /api/runs/{run_id}/analysis` | `quality` with `trust`, `level`, `pass_interval`, `spread` and `reasons`, and `diagnoses` |
| `POST /api/runs/{run_id}/explain` | `diagnoses` by the LLM, and a `note` if rules had to help |
| `GET /api/analytics/failures?function_id=&runs=10` | `diagnoses`, `groups` and `concentrations` |
| `POST /api/functions/{id}/comparisons` | `{"versions", "models", "group_by", "test_cases", "concurrency", "repeat"}`. `group_by` is `tag` or `type` |
| `GET /api/functions/{id}/comparisons` | The newest 20, without their cases |
| `GET /api/comparisons/{comparison_id}` | One with all answers side by side |
| `GET /api/functions/{id}/refactoring?version=` | `suggestions`. Without `version`, for the prompt in the code |
| `POST /api/functions/{id}/refactoring` | `{"version", "use_llm", "concurrency", "repeat"}`. Measures and adopts |
| `GET /api/monitoring?minutes=60&function_id=` | `total`, `functions`, `timeline`, `recent_calls`, open `alerts`, and the `budgets` for ordinary calls |
| `GET /api/monitoring/alerts?function_id=&limit=50` | All alerts, newest first |
| `POST /api/monitoring/alerts/{id}/accept` | Accepts the present state as normal |

`POST /api/functions/{id}/test` takes `repeat` as well.

Live calls come over [Socket.IO](API.md#live-progress-with-socketio): send `watch_calls`, then receive
`calls` with a list of `calls`. `missed` is `true` if there were too many to send all.
