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
They end with 0 on success and with 2 after an error. `test` also uses 1.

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
| `--fail-under SCORE` | Target from 0 to 1 for all functions, in place of the decorator's |
| `--report FILE` | Also write a report. The ending chooses `html`, `md`, `csv`, `json` or `xml`. Repeatable |
| `--json` | Print full reports as JSON |

Exit codes: 0 all functions reached the target, 1 at least one did not, 2 something could not be loaded
or tested. [Reading a run report](RUN_REPORTS.md) explains the output.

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
| `--output FILE` | the screen, as Markdown | The ending chooses the format, as for `test --report` |

## autopromptix insights

Shows what stands out in the recorded runs: falling scores, slower calls, failing and unstable cases.

```bash
autopromptix insights --function my_app.classify_review
```

| Option | Default | Meaning |
|---|---|---|
| `--function ID` | all | Only this function, by its full id |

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
| `--json` | | Print the full result as JSON |

The progress goes to standard error, so `> prompt.txt` saves only the result.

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
