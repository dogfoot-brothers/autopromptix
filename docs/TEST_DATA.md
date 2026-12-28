# Test data pools

A pool is a named set of test cases that people edit together: in the dashboard, on the command
line, over the API or in Python. The function with the same name uses it automatically; any other
function names it with `test_data_pool="..."`.

```bash
autopromptix pool create classify_review --template classification
autopromptix pool show classify_review
autopromptix test my_app.py
```

Each pool is one JSON file in `test_data_pools/` (`AUTOPROMPTIX_POOLS_DIR`). Keep these files in
Git, so that everybody and the CI test the same cases.

## Test cases

| Field | Meaning |
|---|---|
| `id` | Made from the pool's name if you give none |
| `input` | Text or any JSON value. Required |
| `expected_output` | Text or any JSON value. Nothing, or an empty text in the dashboard: nothing is expected |
| `type` | `test_cases` (usual), `edge_cases` (unusual but valid) or `negative_cases` (to be refused) |
| `priority` | `high`, `normal` or `low` |
| `weight` | Greater than 0, by default 1 |
| `category`, `tags`, `description` | For people, to find cases and see what is covered |

### Priority or weight?

They are independent:

- The **weight** says how much a case counts in the score. With weight 2 it counts twice.
- The **priority** says when a case runs, and whether it runs at all. It never changes the score of
  a run with the same cases.

High ones run first. `--priority` leaves out those that are less important:

```bash
autopromptix test my_app.py --priority high      # only high, for example on every commit
autopromptix test my_app.py --priority normal    # high and normal
autopromptix test my_app.py                      # all, for example every night
```

A score from fewer cases is another score; the report has a note about it. Functions without any
such case are skipped, and if that is true for all of them, the exit code is 2.

AutoPromptix can propose priorities, without an LLM, from the last 20 test runs with the pool:

```bash
autopromptix pool prioritize greet --review
```

| Proposal | Why |
|---|---|
| `high` | It failed in one of these runs, or it tries to change the instructions |
| `high` | It stands for its category and type, if no other case of them is high |
| `low` | It has almost the same input as another case and the same expected output. One of them is never lowered for this |
| `low` | It passed in all of at least 10 runs, and is not the only one of its kind |

Nothing changes until you accept it, here or on the tab "Priorities". Priorities that somebody chose
stay unless you add `--overwrite`. A case that always passed can still fail tomorrow, so run the low
ones too, for example every night.

Priorities also work in `test_cases` of the decorator: `{"input": "...", "priority": "high"}`.

## Editing

In the dashboard, open a pool under Test Pools. On the command line:

```bash
autopromptix pool add greet --input "Ann" --expected "Hello Ann" --priority high --tag names
autopromptix pool edit-case greet greet_001 --expected "Hi Ann" --note "less formal"
autopromptix pool add greet --input-json '{"name": "Ann", "age": 5}' --expected "Hello Ann"
autopromptix pool remove-case greet greet_001
autopromptix pool edit greet --description "Greetings"
```

`autopromptix pool --help` lists all commands.

In Python, everything inside one `with` block becomes one change, or none if there is an error:

```python
from autopromptix.core import test_data_manager

with test_data_manager.edit("greet", author="ann", note="less formal") as pool:
    pool.update_test_case("greet_001", {"expected_output": "Hi Ann"})
    pool.add_test_case("Bob", "Hi Bob", priority="high")
```

### Several people at once

Changes to different cases are all kept, also from several programs at the same time. If somebody
else changed the **same** case after you opened it, yours is refused with an explanation and your
text stays in the dialog. In Python and over the API this check needs the version that you started
from, as `base_version`.

This works between programs that share one pool folder. Servers with separate folders do not see
each other's changes.

## Templates

`pool templates`, or "Start with example cases" when you create a pool in the dashboard:
`classification`, `extraction`, `summary`, `translation`, `question_answering` and `safety`. They
show which kinds of cases such a task needs. Labels, language and wording have to be adapted, and
each template says which scorer fits.

## Files

```bash
autopromptix pool export greet --output greet.csv
autopromptix pool import greet greet.csv
```

The ending chooses the format: `.json` (the complete pool), `.csv`, `.jsonl` or `.yaml`. Import
creates the pool if it does not exist.

- A case with the `id` of an existing one takes its place. Fields that the file lacks get their
  default.
- A case without an `id` is added, unless the pool has the same input, output and type already. So
  the same file can be imported twice.
- `--replace` deletes the cases that are not in the file.

CSV only knows text. The column `json_fields` therefore names the fields of a row that are written
as JSON, for example numbers and objects, separated by `;`. The export also uses it for text that a
spreadsheet would run as a formula. Files without this column work too.

## Quality check

```bash
autopromptix pool check                       # all pools
autopromptix pool check greet --fail-on warning --min-cases 10
```

| Severity | What it finds |
|---|---|
| error | No cases, an id used twice, equal inputs that expect different outputs |
| warning | Repeated inputs, missing expected outputs, fewer than 5 cases, at least 80% of the labels are the same |
| info | Almost equal inputs, no edge and no negative cases |

The exit code is 1 if there is something at least as serious as `--fail-on` (default: `error`;
`never` turns it off), 2 if a pool does not exist, otherwise 0. In CI, run it before the tests:

```yaml
- run: autopromptix pool check --fail-on warning
```

These are fixed rules. They cannot tell whether an expected output is right, and "almost equal"
compares letters, not meaning. An LLM can look for both:

```bash
autopromptix pool check greet --ask-llm --load my_app.py
```

It adds the warning that an expected output may be wrong, and the info that cases may test the same
in other words. In the dashboard, this is a button on the tab "Quality". **These are doubts, not
facts**: look at the case before you change it, since a wrong correction is worse than none. The LLM
sees up to 200 cases, 40 at a time, so it only finds cases with the same meaning among those 40.
Without an LLM the exit code is 2.

## Generating cases

With an LLM API key, the LLM writes new cases, about half of them edge and negative cases. It
gets the description, the prompt and the arguments of the function that uses the pool, and up to ten
existing cases of each type.

```bash
autopromptix pool generate greet --load my_app.py --count 10 --review
autopromptix pool generate greet --load my_app.py --instructions "rare names" --output new.jsonl
```

**They are proposals.** The LLM can be wrong about the output that it expects, and a wrong
expectation makes a good prompt look bad. So nothing enters the pool until a person accepts it: with
`--review` at the keyboard, by correcting the file and importing it, or by ticking cases in the
dashboard. Accepted cases have the tag `generated`.

Without a key nothing is generated, and AutoPromptix says so.

## Cases from real calls

What users really send is the best source of cases. AutoPromptix records the calls of decorated
functions, and proposes the newest 1000 as cases, without an LLM:

```bash
autopromptix pool from-calls greet --review
autopromptix pool from-calls greet --load my_app.py --failed --output failed.jsonl
```

In the dashboard this is the tab "From calls". Calls that raised an error come first and fill up to
half of the cases, as edge cases without an expected output. Then different kinds of input take
turns, so that the usual kind does not crowd out the rest. Inputs that the pool has are left out.
Accepted cases have the tag `from-calls`.

**The expected output is what the function answered.** It is right only if that answer was, so
correct it before you accept it. Otherwise the pool only checks that nothing changes. If the function
returned an object without a text of its own, the case expects nothing.

**Calls can hold personal data.** AutoPromptix says how many of the cases seem to have an e-mail
address or a long number, in the input or in the answer. It does not recognize names or addresses, and it removes nothing.

Not every call can become a case: not one with an argument that JSON cannot store as it is, such as a
date, an object of your own or a dict with numbers as keys, and not one with several unnamed arguments
if the function is not loaded or does not take them by name.
Calls that were recorded before this version do not say whether a text was a date. Such a case fails
when it runs, so remove it.

## Classifying cases

```bash
autopromptix pool classify greet --review
```

This proposes a category and tags. Without an LLM, rules look at the form of the input: question,
code, structured data, prompt injection and so on, with tags for its length, its language, and
numbers, addresses or several lines in it. With an LLM, categories say what a case is about.
`--method rules` never asks the LLM. Existing tags stay, and cases with a category are left alone
unless you add `--overwrite`.

## Versions

Every change makes a version with its time, author and note.

```bash
autopromptix pool versions greet
autopromptix pool diff greet 3        # from version 3 to now
autopromptix pool diff greet 3 5
autopromptix pool restore greet 3     # becomes a new version, so nothing is lost
```

A test run records the version it used: in its report, on the command line and in the dashboard.
Compare scores only between runs with the same version, or the same cases.

- Versions are complete copies in `test_data_pools/.history/`. Git already keeps the history of the
  pool files, so you can leave this folder out of it. Version numbers are in the pool files
  themselves.
- You can still edit the JSON file by hand. AutoPromptix notices it, marks runs as "edited by hand
  since version 3", and keeps that state as a version of its own at the next change.
- Files from before there were versions count as version 1.
- A deleted pool can be restored with `pool restore`. `pool delete greet --purge` also deletes all
  versions, for example because they hold personal data.
- The author is your user name on the server, or on the command line the one of the computer unless
  you give `--author`.

## API

As everywhere, reading needs the role `viewer` and everything else `member`. See
[API.md](API.md) for login and errors, and `GET /api/openapi.json` for all fields.

| Request | Result |
|---|---|
| `GET /api/pool-templates` | `templates` with `name`, `title`, `description`, `advice`, `total_cases` |
| `POST /api/test-pools` | Creates a pool (201). `template` fills it |
| `PATCH /api/test-pools/{name}` | Changes `description` and `category` |
| `DELETE /api/test-pools/{name}?purge=true` | Deletes a pool. Without `purge` its versions stay |
| `POST /api/test-pools/{name}/cases` | Adds one case (201) |
| `PATCH /api/test-pools/{name}/cases/{id}` | Changes the fields that you send |
| `DELETE /api/test-pools/{name}/cases/{id}` | Deletes a case. `?base_version=` is optional |
| `POST /api/test-pools/{name}/changes` | `add` (cases), `update` (cases with `id`) and `remove` (ids) in one version, all or nothing |
| `GET /api/test-pools/{name}/export?format=csv` | A file: `json`, `jsonl`, `yaml` or `csv` |
| `POST /api/test-pools/{name}/import` | `{"format", "content", "replace"}`. Answers how many were `added`, `updated`, `unchanged` |
| `GET /api/test-pools/{name}/quality?min_cases=5` | `issues` with `kind`, `severity`, `message`, `case_ids` |
| `POST /api/test-pools/{name}/quality` | Asks the LLM. `{"function_id"}` is optional. Answers with `issues` of the same form |
| `POST /api/test-pools/{name}/prioritize` | `{"overwrite"}`, optional. Answers with `changes` (`id`, `before`, `priority`, `why`) and stores nothing |
| `POST /api/test-pools/{name}/generate` | `{"count", "function_id", "instructions"}`, all optional. Answers with `cases` and stores nothing; `is_mock` means that there is no LLM. Send the good ones to `/changes` |
| `POST /api/test-pools/{name}/from-calls` | `{"count", "function_id", "only_failed"}`, all optional. Answers like `generate`, with cases from recorded calls |
| `POST /api/test-pools/{name}/classify` | `{"method", "overwrite"}`, both optional. Answers with `changes` and stores nothing |
| `GET /api/test-pools/{name}/versions` | `versions`, newest first, `current`, and `modified` if the file was edited by hand |
| `GET /api/test-pools/{name}/versions/{number}` | One version with its cases |
| `GET /api/test-pools/{name}/versions/compare?from=1&to=2` | `added`, `removed`, `changed`, `details`. Without `to`: up to now |
| `POST /api/test-pools/{name}/versions/{number}/restore` | Makes it the present state |

Requests that change something may have a `note`, and the `base_version` that you started from. If
somebody else changed the same case since then, the answer is 409. `POST
/api/functions/{id}/test` takes a `priority`, and its report has `test_pool` with `name`, `version`,
`modified` and `digest`, which identifies the content.
