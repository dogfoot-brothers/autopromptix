# Reading a run report

A run report is what one test of one function found out. You see it on the command line, in the
dashboard, as a [file](#reports-as-files), and in Python as the result of `test_runner.run()`.

## On the command line

```text
FAIL  my_app.route_ticket  score 0.27 (target 0.90, 3 cases)
      case_1: score 0.27
        Extra text around the right answer. Say: reply with only "billing" or the like, no explanation.
      case_2: ConnectionError: the model did not answer
      How far to trust the score: low (0.23)
        3 cases: with so few, the share of passed cases in real use can be anywhere from 0% to 56%.
        The function raised an error in 1 of 3 cases. Their score of 0 says nothing about the prompt.
      Best version found: 1.00
      Prompt:
        Decide which team gets the ticket. Answer with one word.
      Note: temperature was not tested: the LLM provider does not accept it.
```

1. **PASS or FAIL**, and the score, are about your function **as it is in the code**. A better version that
   was found does not turn FAIL into PASS.
2. **The cases listed** are those below the target, with their score or their error. A run can pass
   although some are listed, since the target is compared with the average. The line below a case is
   [what probably went wrong](MONITORING.md#why-did-this-case-fail).
3. **How far to trust the score** rates the evidence and not the prompt, see
   [Can I trust this score?](MONITORING.md#can-i-trust-this-score)
4. **Best version found** appears only if something scored better, with the prompt or the parameter
   behind it. Copy it into your code to use it.
5. **Notes** say what limits the meaning of the scores. Read them before you trust a number.

With a pool, the first line also names the pool and its version. If the LLM reported its tokens, a line
`Usage` shows [what the run needed](USAGE_AND_BUDGETS.md).

`STOP` in place of PASS or FAIL means that a [budget](USAGE_AND_BUDGETS.md#budgets) ended the run before
every case was measured. A function that could not be tested at all is shown as `ERROR` with the
reason, and one without a case of the wanted priority as `SKIP`.

## The scores

| Field in Python and JSON | Meaning |
|---|---|
| `initial_score` | The function as it is, version `v0` |
| `best_score` | The best version tried. The same as `initial_score` if nothing was better |
| `target_score` | What the function has to reach |
| `passed` | `initial_score` reached the target |
| `improved` | `best_score` is higher than `initial_score` |
| `initial_prompt`, `best_prompt` | The prompts behind the two scores |
| `best_parameters` | For example `{"temperature": 0.3}`, if another value scored better |
| `repeat` | How often each case ran |
| `held_out` | `cases`: the names of those that the LLM [did not see](IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see) when it wrote prompts. `initial_score` and `best_score`: the two scores on them alone. `null` if there were none |
| `test_pool` | Name, version and digest of the [pool](TEST_DATA.md) that the cases came from |
| `usage` | Tokens and cost of the whole run |
| `stopped`, `incomplete` | Why a budget ended the run, and whether cases of your unchanged function are missing |
| `is_mock` | The mock model answered, so the scores mean nothing |

Each score is the average over the cases, taking their `weight` into account.

How much is a difference worth? With 5 cases, one single case moves the score by up to 0.20. And a
model can answer the same question differently each time. `--repeat 3` runs each case three times and
takes the average, so that you see how much the scores vary.

## The versions

`versions` lists everything that was tried, each measured with the same cases:

| Version | What it is |
|---|---|
| `v0` | Your unchanged function |
| `v0.1`, `v0.2`, ... | A complete prompt that was given: from `prompts=[...]`, `prompt_variations` or the built-in additions |
| `v1`, `v2`, ... | A prompt written during the run, from the best one so far |
| `temperature=0.3`, `top_k=10` | The best prompt with this parameter |

`passed_cases` counts the cases that reached the target. `scoring_errors` counts those that could not be
scored; a version with any is never the best one. `confirmed` tells whether a higher score
[lasted when it was measured again](IMPROVING_PROMPTS.md#why-a-winner-is-measured-twice): `true`,
`false`, or `null` if it was not higher. `score` is then the one of the second measurement. `overfitted` is
`true` if the version was higher in total, but not [clearly higher on the held-out
cases](IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see). It is not adopted then.

## The results

`results` has one entry for each case and version, with `test_name`, `prompt_version`, `input`,
`expected_output`, `actual_output`, `score`, `passed`, `error`, `duration` in seconds, `input_tokens` and
`output_tokens`. If cases were repeated, these are averages, the output is that of the worst attempt,
and `metadata` has all `attempts`. To see what a new prompt changed, compare the entries of the same `test_name`:

```python
from autopromptix import test_runner

report = test_runner.run("my_app.classify_review")
for result in report.results:
    print(result.test_name, result.prompt_version, f"{result.score:.2f}", result.actual_output)
```

Look at the outputs, not only at the scores. Three patterns are common:

- **Right answer, extra words.** The prompt should ask for the bare answer.
- **Right answer, other words.** The [scorer](SCORING.md) does not fit, not the prompt.
- **Wrong in one kind of case.** The prompt lacks a rule for it, or the expected output is wrong.

## The notes

| Note | What it means |
|---|---|
| Some cases have no expected output and no scorer | These cases count as 1 as soon as the function runs |
| Every case failed with an error | Nothing was compared. Repair the function first |
| ... cases could not be scored | The scorer raised an error, see [When scoring fails](SCORING.md#when-scoring-fails) |
| The prompt cannot be replaced during a test | Wrap it in `use_prompt()`, see [how AutoPromptix finds the prompt](WRITING_TESTS.md#how-autopromptix-finds-the-prompt) |
| The prompt differs between test cases | Mark only the fixed part, see the same page |
| The built-in rules have no further suggestion | There is no LLM, and the few fixed additions are used up |
| No improved prompt could be written | The provider for improvements is missing or not set up |
| temperature was not tested | The function does not use it, or the provider does not accept it |
| Only the ... cases with the priority ... or higher ran | The score says nothing about the others |
| The run was stopped early | A [budget](USAGE_AND_BUDGETS.md#budgets) was used up. What was measured until then is kept |

## Reports as files

```bash
autopromptix test my_app.py --report result.html --report result.xml   # of this run
autopromptix report --function my_app.classify_review --output history.html   # of recorded runs
```

| Ending | For |
|---|---|
| `.html` | People. All cases, all versions, and what the best prompt changes |
| `.md` | Pull requests and chats. Only the cases below the target |
| `.csv` | Spreadsheets. One line per case and version |
| `.json` | Programs. Everything |
| `.xml` | CI systems (JUnit). Cases count as failed only if the function missed its target |

A [plugin](PLUGINS.md) can add more. The dashboard and the
[API](API.md#results) offer the same files. Reports contain the inputs and outputs of your cases, so
think about who may read them.

## One report for a period

```bash
autopromptix report --days 30 --output month.html      # or .md, .json
```

It joins what is otherwise on several pages: for every function the first and the last score, the days on
which its prompt changed and what that did to the score, why cases failed, its ordinary calls, and its
tokens and cost, also compared with as many days before. Then follow the
[insights](#over-time) and the [suggestions](USAGE_AND_BUDGETS.md#statistics-reports-and-suggestions). In
the dashboard, it is on the page **Insights**, and in the API at `GET /api/reports/period?days=30&format=html`.

- **It holds no inputs, outputs or prompts**, but names of functions and test cases. So it can go to
  people who may not see your data.
- A change of the score is only given if both runs had the same test cases. Even then a small one can be
  chance.
- A case counts as failed if it failed in at least half of the runs with it.
- Runs with the mock provider and runs that were stopped early do not count. The report says how many.
- The first run of the period is compared with the last one before it, to see whether the prompt changed.
- It reads at most the newest 100 runs of a function and 10,000 calls, and says so if there were more.

## Over time

```bash
autopromptix insights
```

This compares the last ten runs of each function: a score that fell, calls that became slower, cases that
always fail, and cases that pass and fail with the same prompt. It looks only at runs with the same
cases, and says something only once there are at least three or four of them. Runs with the mock do not count.
No LLM is involved. The dashboard shows the scores as a chart.
