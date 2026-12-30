# The command line

```bash
autopromptix --version
autopromptix test --help     # every command has --help
```

`python -m autopromptix` is the same command, for when the folder of scripts is not in your `PATH`.

`FILE_OR_MODULE` is a Python file such as `my_app.py`, or a module such as `my_package.prompts`. It is
imported, so code at its top level runs. The **full id** of a function is `module.name`, for a file its name
without `.py`: `my_app.classify_review`.

All commands use the settings in the environment and in `.env`, see [Configuration](CONFIGURATION.md).
They end with 0 on success and with 2 after an error. `test`, `monitor` and `pool check` also use 1.
Commands that call the model end with 3 when a [budget](USAGE_AND_BUDGETS.md#budgets) is used up.

## autopromptix test

Tests the decorated functions of one or more files or modules.

```bash
autopromptix test my_app.py
autopromptix test my_app.py --function classify_review --improve --max-iterations 5
```

| Option | Meaning |
|---|---|
| `--function NAME` | Only this function: its name, `Class.method` or full id |
| `--improve` | Also look for a better prompt. This calls the LLM more often |
| `--max-iterations N` | Most prompt versions to try. Default: the decorator's, or 10 |
| `--concurrency N` | Cases to run at the same time. Default: the decorator's, or 1 |
| `--repeat N` | How often to run each case. Its score is the average. Default: the decorator's, or 1 |
| `--holdout SHARE` | With `--improve`: share of the cases, 0 to 0.5, that the LLM [does not see](IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see). Default: the decorator's, or 0.5 from 8 cases on |
| `--priority LEVEL` | Only cases that are at least `high`, `normal` or `low`. Functions without any are skipped |
| `--max-tokens N`, `--max-cost USD` | Stop when this command has used that much |
| `--fail-under SCORE` | Target from 0 to 1 for all functions, in place of the decorator's |
| `--report FILE` | Also write a report. The ending chooses `html`, `md`, `csv`, `json` or `xml`. Repeatable |
| `--json` | Print full reports as JSON |

Exit codes: 0 all functions reached the target, 1 at least one did not, 2 something could not be loaded
or tested, 3 a budget ended a run early. [Reading a run report](RUN_REPORTS.md) explains the output.

## autopromptix improve

Measures the prompt in a text file and looks for a better one. No Python code is needed. See
[Claude Code and Codex](CODING_AGENTS.md#improve-claudemd-agentsmd-and-skills).

```bash
autopromptix improve triage.md --cases cases.yaml --provider claude-code
```

| Option | Default | Meaning |
|---|---|---|
| `--cases FILE` | this or `--tasks` | Inputs and expected outputs as `.csv`, `.json`, `.jsonl` or `.yaml`, see [Test cases](WRITING_TESTS.md#test-cases) |
| `--tasks FILE` | this or `--cases` | Jobs that Claude Code does in practice folders, as `.yaml` or `.json`, see [Test what the agent does](CODING_AGENTS.md#test-what-the-agent-does) |
| `--provider NAME[:MODEL]` | the configured one | Who answers the cases: `claude-code`, `codex`, `openai`, `anthropic`, `gemini` or a plugin's |
| `--writer NAME[:MODEL]` | the provider | Who writes better prompts, and grades with `--scorer llm` |
| `--scorer NAME` | what fits the expected outputs | [`similarity`, `exact`, `contains`, `json`, `llm`](SCORING.md#scorers-by-name) or a plugin's. Free text is graded by an LLM, which is one more request for each answer |
| `--target SCORE` | `0.85` | Score to reach, 0 to 1 |
| `--check` | off | Only measure the prompt |
| `--write` | off | Put a better prompt into the file. Without it, the difference is only printed |

`--max-iterations`, `--concurrency`, `--repeat`, `--holdout`, `--json`, `--report`, `--max-tokens` and `--max-cost`
work as for `autopromptix test`. Exit code 0: the prompt or the better one reaches the target. The others are
those of `autopromptix test`.

## autopromptix mcp

Serves Claude Code, Codex and other MCP clients over standard input and output. They start it themselves, see
[MCP server](CODING_AGENTS.md#mcp-server). Files or modules after the command offer their decorated functions:
`autopromptix mcp my_app.py`.

## autopromptix serve

Starts the API and the dashboard, until you press Ctrl+C.

```bash
autopromptix serve --load my_app.py
```

| Option | Default | Meaning |
|---|---|---|
| `--load FILE_OR_MODULE` | none | Load these functions, so that they can be tested in the dashboard. Repeatable |
| `--mode MODE` | `full` | `api`, `dashboard` or `full` for both. The dashboard's port offers the API too |
| `--host ADDRESS` | `127.0.0.1` | Address to listen on. Read [Deployment](DEPLOYMENT.md) before you change it |
| `--api-port PORT` | `8000` | |
| `--dashboard-port PORT` | `8001` | |

The server does not notice when you edit your file. Restart it.

## autopromptix report

Writes a report about recorded runs, newest first.

```bash
autopromptix report --function my_app.classify_review --limit 5 --output report.html
```

| Option | Default | Meaning |
|---|---|---|
| `--function ID` | all | Only this function, by its full id |
| `--limit N` | `20` | How many runs |
| `--days N` | none | [Sum up](RUN_REPORTS.md#one-report-for-a-period) the last N days instead of showing single runs |
| `--output FILE` | the screen, as Markdown | The ending chooses the format, as for `test --report`. With `--days`: `.html`, `.md` or `.json` |

## autopromptix insights

Shows what stands out in the recorded runs: falling scores, slower calls, failing and unstable cases.

```bash
autopromptix insights --function my_app.classify_review
```

| Option | Default | Meaning |
|---|---|---|
| `--function ID` | all | Only this function, by its full id |

## autopromptix failures

Shows what the failed cases of the newest runs have in common, or why each case of one run failed. See
[Why did this case fail?](MONITORING.md#why-did-this-case-fail)

```bash
autopromptix failures --function my_app.classify_review
```

| Option | Default | Meaning |
|---|---|---|
| `--function ID` | all | Only this function, by its full id |
| `--runs N` | `10` | How many of the newest runs to look at |
| `--run RUN_ID` | none | Explain each failed case of this run |
| `--llm` | | With `--run`: ask the LLM as well |

## autopromptix monitor

Shows the calls of decorated functions in daily use, see [Monitoring](MONITORING.md#monitoring). The exit
code is 1 if there are open alerts or a budget for ordinary calls is used up.

| Option | Default | Meaning |
|---|---|---|
| `--function ID` | all | Only this function, by its full id |
| `--minutes N` | `60` | How far back |
| `--watch` | | Keep showing new calls and send alerts, without a server |

## autopromptix prompts

Shows the prompts that a function had or that were found for it.

```bash
autopromptix prompts my_app.classify_review
autopromptix prompts my_app.classify_review --show 2
autopromptix prompts my_app.classify_review --diff 1 2
```

| Option | Meaning |
|---|---|
| `--show VERSION` | Print this prompt |
| `--diff OLD NEW` | Print what changed between two versions |

In the list, `code` marks a prompt that was in your code, `run` one that a test run found, and `user` one
that somebody saved in the dashboard.

## autopromptix compare

Runs all cases with the prompt in the code and with others, and compares the scores for each kind of
case. See [Comparing prompts and models](MONITORING.md#comparing-prompts-and-models).

```bash
autopromptix compare my_app.py --prompts 2
```

| Option | Default | Meaning |
|---|---|---|
| `--function NAME` | the only one | Needed if there are several functions |
| `--prompts VERSION ...` | none | Versions from `autopromptix prompts` |
| `--model MODEL` | the configured one | `openai`, or `openai:gpt-4o` for a certain model. Repeatable |
| `--by GROUP` | `tag` | Compare by `tag` or by `type` of the cases |
| `--concurrency N`, `--repeat N` | the decorator's | As for `test` |
| `--max-tokens N`, `--max-cost USD` | none | Stop when this command has used that much |
| `--json` | | Print the comparison as JSON |

## autopromptix refactor

Suggests how to tidy up a prompt, see [Tidying up a prompt](MONITORING.md#tidying-up-a-prompt).

```bash
autopromptix refactor my_app.py
```

| Option | Default | Meaning |
|---|---|---|
| `--function NAME` | the only one | Needed if there are several functions |
| `--prompt VERSION` | the one in the code | Look at this saved version |
| `--test` | | Measure the suggestions and save what does no harm |
| `--concurrency N`, `--repeat N` | the decorator's | As for `test` |
| `--max-tokens N`, `--max-cost USD` | none | Stop when this command has used that much |

## autopromptix optimize

Turns a request into a better prompt, see [Optimizing a single prompt](IMPROVING_PROMPTS.md#optimizing-a-single-prompt).

```bash
autopromptix optimize "Write a project plan" --expected "Plan with timeline" --require "Include milestones"
```

| Option | Default | Meaning |
|---|---|---|
| `--expected TEXT` | none | What a good result looks like |
| `--product NAME` | none | A name that has to appear |
| `--exclude WORD` | none | A word that must not appear. Repeatable |
| `--require TEXT` | none | A further requirement. Repeatable |
| `--file FILE` | none | Read several requests from a JSON, JSON Lines or YAML file, in place of one |
| `--concurrency N` | `3` | Requests at the same time, with `--file` |
| `--max-tokens N`, `--max-cost USD` | none | Stop when this command has used that much |
| `--json` | | Print the full result as JSON |

The progress goes to standard error, so `> prompt.txt` saves only the result.

## autopromptix pool

Edits and checks [test data pools](TEST_DATA.md).

```bash
autopromptix pool create greet --description "Greetings"
autopromptix pool add greet --input "Ann" --expected "Hello Ann" --priority high --tag names
autopromptix pool show greet
autopromptix pool check greet --fail-on never
```

| Command | Meaning |
|---|---|
| `autopromptix pool list` | All pools |
| `autopromptix pool show NAME` | One pool with its cases. `--version N` shows an earlier state, `--json` prints everything |
| `autopromptix pool create NAME` | A new pool, with `--description` and `--category`. `--template` fills it: `classification`, `extraction`, `summary`, `translation`, `question_answering` or `safety` |
| `autopromptix pool templates` | What the templates contain |
| `autopromptix pool edit NAME` | Change `--description` or `--category` |
| `autopromptix pool delete NAME` | Delete it. Its versions can be restored, unless you add `--purge` |
| `autopromptix pool add NAME` | Add a case, see below |
| `autopromptix pool edit-case NAME CASE_ID` | Change a case, with the same options |
| `autopromptix pool remove-case NAME CASE_ID ...` | Remove cases |
| `autopromptix pool import NAME FILE` | Add and update cases from a file. `--replace` deletes those that are not in it |
| `autopromptix pool export NAME` | Write the cases to `--output FILE` or the screen. `--format` is `json`, `jsonl`, `yaml` or `csv` |
| `autopromptix pool check [NAME ...]` | Look for mistakes and gaps. Exit code 1 from the level `--fail-on`: `error` (default), `warning`, `info` or `never`. `--min-cases N` is the number of cases to expect, `--json` prints everything. `--ask-llm` also looks for wrong expected outputs; `--load FILE_OR_MODULE` shows the LLM the prompt of the function |
| `autopromptix pool generate NAME` | Have the LLM write cases, see below |
| `autopromptix pool from-calls NAME` | Propose cases from recorded calls, without an LLM, see below |
| `autopromptix pool classify NAME` | Give each case a category. `--method` is `auto`, `rules` or `llm`; `--overwrite` includes cases that have one; `--review` asks about each |
| `autopromptix pool prioritize NAME` | Propose priorities from recorded runs. `--overwrite` includes cases with another priority than `normal`; `--review` asks about each |
| `autopromptix pool versions NAME` | Earlier states, the newest `--limit N` |
| `autopromptix pool diff NAME OLD [NEW]` | What changed between two versions, or since one |
| `autopromptix pool restore NAME VERSION` | Bring a version back, as a new one |

Commands that change a pool take `--note TEXT`, the reason for the list of versions (not `restore`), and
`--author NAME`, by default your user name on this computer.

### Options of autopromptix pool add and autopromptix pool edit-case

| Option | Meaning |
|---|---|
| `--input TEXT` or `--input-json JSON` | The input, as text or for example as a number or an object |
| `--expected TEXT` or `--expected-json JSON` | The expected output. `null` as JSON: nothing is expected |
| `--id ID` | Only for `add`. Default: made from the name of the pool |
| `--type TYPE` | `usual`, `edge` or `negative` |
| `--priority LEVEL` | `high`, `normal` or `low`: which cases run first, or at all |
| `--weight N` | How much the case counts in the score |
| `--category TEXT`, `--description TEXT` | For people |
| `--tag TAG` | Repeatable. For `edit-case`, these replace the present tags |

### Options of autopromptix pool generate

| Option | Default | Meaning |
|---|---|---|
| `--count N` | `10` | How many cases to ask for |
| `--load FILE_OR_MODULE` | none | Import the function that is tested, so that the LLM sees its prompt |
| `--function ID` | the loaded one that uses the pool | Which function that is |
| `--instructions TEXT` | none | What the cases should be about |
| `--review` | | Ask about each case, then add it |
| `--output FILE` | none | Write the cases to a file for editing and do not add them |

### Options of autopromptix pool from-calls

| Option | Default | Meaning |
|---|---|---|
| `--count N` | `10` | How many cases to propose |
| `--function ID` | the one that uses the pool | Whose calls to look at |
| `--load FILE_OR_MODULE` | none | Import that function. Needed if it has several arguments or is a method |
| `--failed` | | Only calls that raised an error |
| `--review` | | Ask about each case, then add it |
| `--output FILE` | none | Write the cases to a file for editing and do not add them |

## autopromptix usage

Shows the tokens and the cost of LLM calls, see [Token usage, cost and budgets](USAGE_AND_BUDGETS.md).

```bash
autopromptix usage --days 7 --by function
```

| Option | Default | Meaning |
|---|---|---|
| `--days N` | `30` | How far back |
| `--function ID` | all | Only this function, by its full id |
| `--by GROUP` | `model` | `model`, `function`, `purpose` or `day`, or `call` for the newest 100 calls one by one |
| `--output FILE` | the screen | Write a report. The ending chooses `html`, `md`, `csv` or `json` |
| `--json` | | Print everything as JSON |

## autopromptix price

Sets what a model costs, in US dollars for a million tokens. `autopromptix prices` lists all of them.

```bash
autopromptix price my-model --input 1.5 --output 6
autopromptix prices
```

| Option | Meaning |
|---|---|
| `--input USD`, `--output USD` | For input and output tokens |
| `--cached-input USD`, `--cache-write USD` | For tokens read from and written to the provider's prompt cache |
| `--remove` | Forget the price of this model |

## autopromptix budget

Limits what testing may use, see [Budgets](USAGE_AND_BUDGETS.md#budgets).

```bash
autopromptix budget add 100000 --per day
autopromptix budget list
```

| Command | Meaning |
|---|---|
| `autopromptix budget list` | All budgets, with what is used |
| `autopromptix budget check` | Exit code 3 if a budget for the day or the month allows no more calls. Those for ordinary calls do not matter here |
| `autopromptix budget add AMOUNT` | `--unit` is `tokens` (default) or `cost` in US dollars, `--per` is `run` (default), `day` or `month`. `--for calls` is for the ordinary calls of your functions instead of tests and only warns. `--function ID` limits it to one function, `--warn-at SHARE` warns earlier or later than at 0.8, `--allow-unknown` goes on when tokens or prices are unknown |
| `autopromptix budget change ID` | Change `--amount`, `--warn-at`, or with `--unknown stop` or `--unknown allow` what happens when usage is unknown |
| `autopromptix budget remove ID` | Remove it |

## autopromptix user

Manages who may use the server, see [Working as a team](TEAMS.md#login-and-roles). Run it with the same
settings as the server, so that it changes the same database.

| Command | Meaning |
|---|---|
| `autopromptix user list` | All users |
| `autopromptix user add NAME --role ROLE` | Add one. `ROLE` is `viewer`, `member` (default) or `admin`. The first user must be an admin and turns the login on |
| `autopromptix user role NAME ROLE` | Change the role |
| `autopromptix user password NAME` | Set a new password. This ends the user's sessions |
| `autopromptix user remove NAME` | Remove the user and their tokens |
| `autopromptix user token NAME --name PURPOSE` | Print a new API token. It is not shown again |

`add` and `password` ask for the password. With `--password-stdin` they read it from the input, for
scripts:

```bash
echo "$ADMIN_PASSWORD" | autopromptix user add ann --role admin --password-stdin
```
