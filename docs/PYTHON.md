<!-- Written by tools/python_reference.py from the docstrings. Change those, then run it again. -->

# Python reference

Everything here can be imported from `autopromptix`, and from `autopromptix.core` just as well:

```python
from autopromptix import autopromptix, test_runner, use_prompt
```

The names on this page are the public ones. Others can change without notice.

## Decorators

`autopromptix.test` is the same function as `test`. [Writing tests](WRITING_TESTS.md) explains how to use it.

### `autopromptix`

```python
autopromptix(
    role: Optional[str] = None,
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    test_data_pool: Optional[str] = None,
    *,
    top_k: Optional[int] = None,
    config_file: Optional[str] = None,
    **options,
) -> Callable
```

Register a function with its model settings.

The function reads them with `use_param("temperature")` and so on, which also lets a test run vary them. Any option of `test()` is accepted too.

Without a value, `role` is `"assistant"`, `temperature` 0.7 and `max_tokens` 100.

### `test`

```python
test(
    expected_output: Optional[str] = None,
    test_types: Optional[list[str]] = None,
    client: Optional[str] = None,
    max_iterations: Optional[int] = None,
    target_score: Optional[float] = None,
    auto_improve: Optional[bool] = None,
    prompt_variations: Optional[list[str]] = None,
    config_file: Optional[str] = None,
    test_cases: Union[list, Callable[[], Any], str, None] = None,
    test_data_pool: Optional[str] = None,
    scorer: Union[Callable[[Any, Any], float], str, None] = None,
    concurrency: Optional[int] = None,
    repeat: Optional[int] = None,
    holdout: Optional[float] = None,
) -> Callable
```

Register a function for automated testing.

- `expected_output`: Expected text, a path to a file holding it, or one line of a file (`./output.txt/@L31`). Used for cases without their own.
- `test_types`: Extra sweeps: `system_prompt`, `temperature`, `top_k`.
- `client`: Provider that writes improved prompts (`openai`, `anthropic`, `gemini`, `claude-code`, `codex`, `mock` or a plugin's), also with a model like `openai:gpt-4o`. Default: chosen from the available API keys.
- `max_iterations`: Most prompt versions to try (default 10).
- `target_score`: Stop improving at this average score (default 0.85).
- `auto_improve`: Whether a run may try improved prompts (default True).
- `prompt_variations`: Complete alternative prompts to try.
- `config_file`: JSON or YAML file with any of these settings. Its values win.
- `test_cases`: A list, a function that returns one, or a CSV, JSON, JSON Lines or YAML file. It holds inputs, `(input, expected)` pairs, or dicts with `input` and `expected_output`. A dict input is passed as keyword arguments. Any list counts as a pair, so write a list input as `{"input": [...]}`.
- `test_data_pool`: Pool to take cases from (default: one named like the function, if it exists).
- `scorer`: `scorer(output, expected) -> 0..1`, or a name: `"exact"`, `"contains"`, `"json"` for its fields, `"llm"` to have the provider grade each output, or the one of a plugin.
- `concurrency`: Cases to run at the same time (default 1). The function must then be safe to call from several threads.
- `repeat`: How often to run each case (default 1). Its score is the average.
- `holdout`: Share of the cases, up to 0.5, that an LLM does not see when it writes a better prompt. It is only adopted if it clearly helps with them too. Default: 0.5 from 8 cases on, else 0.

### `test_config`

```python
test_config(config_path: str) -> Callable
```

Register a function with settings from a JSON or YAML file.

### `prompt_template`

```python
prompt_template(template_path: str) -> Callable
```

Register a function with a prompt template file.

The file may hold `prompt` (returned by `use_prompt()`), `variations`, `expected_output` and `test_types`.

### `auto_test`

```python
auto_test(func: Callable) -> Callable
```

Register a function, detecting a prompt written in its source.

### `test_context`

```python
test_context()
```

Undo every registration made inside the `with` block.

### `use_prompt`

```python
use_prompt(default: str) -> str
```

Mark `default` as the prompt AutoPromptix may test and improve.

### `use_param`

```python
use_param(name: str, default: Any = None) -> Any
```

Return the value to use for `name` in the current call.

Order: the value under test, then the decorator's configuration, then `default`.

## Older decorator names

They still work. New code should use `@autopromptix.test(...)`.

### `selftest`

Another name for [`test`](#test).

### `desiredoutput`

```python
desiredoutput(path: str) -> Callable
```

`test` with an `expected_output`, which can be the path of a file.

### `self_test_system_prompt`

```python
self_test_system_prompt(func: Callable) -> Callable
```

`test` that also tries variations of the system prompt.

### `self_test_temperature`

```python
self_test_temperature(func: Callable) -> Callable
```

`test` that also tries several temperatures.

### `self_test_k`

```python
self_test_k(func: Callable) -> Callable
```

`test` that also tries several values of `top_k`.

### `client`

```python
client(client_type: str) -> Callable
```

`test` with this provider for writing better prompts and for `scorer="llm"`.

## Registry

### `get_test_registry`

```python
get_test_registry() -> dict[str, Any]
```

The decorated functions that were loaded, by full id: `function` and `metadata`.

### `get_function_metadata`

```python
get_function_metadata(func_id: str) -> dict[str, Any]
```

The settings of a decorated function. Empty if it is not loaded.

### `clear_test_registry`

```python
clear_test_registry()
```

Forget all decorated functions, for example between tests of your own.

## Shared instances

Ready to use, with the settings in the [configuration](CONFIGURATION.md). They touch the disk on first use, not on import.

- `storage`: [`StorageManager`](#storagemanager)
- `accounts`: [`Accounts`](#accounts)
- `prompt_improver`: [`PromptImprover`](#promptimprover)
- `test_runner`: [`TestRunner`](#testrunner)
- `test_data_manager`: [`TestDataPoolManager`](#testdatapoolmanager)
- `pool_assistant`: [`PoolAssistant`](#poolassistant)
- `insights`: [`Insights`](#insights)

`period_report` offers:

- `collect(days: int = 30, function_id: Optional[str] = None) -> Period`: The last `days` days, today included, in UTC. Usage also of as many days before.

- `webhooks`: [`Webhooks`](#webhooks)
- `failure_analysis`: [`FailureAnalysis`](#failureanalysis)
- `prompt_comparison`: [`PromptComparison`](#promptcomparison)
- `refactoring`: [`Refactoring`](#refactoring)
- `monitor`: [`Monitor`](#monitor)
- `call_watcher`: [`CallWatcher`](#callwatcher)

## Analysis

### `assess`

```python
assess(report: dict[str, Any], others: Iterable[dict[str, Any]] = ()) -> dict[str, Any]
```

Rate the evidence behind `report["initial_score"]`.

`others` are further runs of the function. Those with the same prompt and cases show, like repeated cases, how much the results vary.

`trust` is 0 to 1: the width of the 95% interval around the share of passed cases, lowered by cases that were not judged and by the spread. `level` is high, medium, low or none.

### `diagnose`

```python
diagnose(
    result: dict[str, Any],
    answers: Iterable[str] = (),
) -> Optional[dict[str, str]]
```

What is wrong with a result, or None if it passed.

`answers` are the expected outputs of the other cases. They tell a right answer with extra text from one that merely lists all possible answers.

### `diagnose_run`

```python
diagnose_run(report: dict[str, Any]) -> list[dict[str, Any]]
```

The diagnosis of every case that the unchanged function failed.

### `explain_failures`

```python
explain_failures(
    report: dict[str, Any],
    provider_type: Optional[str] = None,
) -> tuple[list[dict[str, Any]], Optional[str]]
```

Have the LLM explain the failed cases of a run, in one request.

Returns the diagnoses and a note if some or all of them still come from the rules.

### `find_suggestions`

```python
find_suggestions(prompt: str, func: Optional[Callable] = None) -> list[dict[str, Any]]
```

What could be tidied up. `prompt` holds the new version where a rule can write one.

### `FailureAnalysis`

```python
FailureAnalysis(storage: StorageManager)
```

Finds what failing cases have in common. Nothing here calls an LLM.

- `patterns(function_id: Optional[str] = None, runs: int = 10) -> dict[str, Any]`: Group the failures of the newest runs and say where they concentrate.
- `label(kind: str) -> str`: What people call a kind of failure.
- `cases(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]`: Every case of the `reports` (newest first) with the `kinds` of its failures.

    A case that ran several times counts once, as failed if it failed at least every second time. So ten runs of the same case do not look like ten pieces of evidence.


### `PromptComparison`

```python
PromptComparison(storage: StorageManager, runner: TestRunner)
```

Runs a function's cases with several prompts and models and compares per scenario.

- `compare(function_id: str, versions: Optional[list[int]] = None, models: Optional[list[str]] = None, group_by: str = 'tag', test_cases: Optional[list] = None, concurrency: Optional[int] = None, repeat: Optional[int] = None) -> dict[str, Any]`: Measure the prompt in the code and saved `versions`, with each of `models`.

    `models` are written as `openai` or `openai:gpt-4o`. Without them, the function's usual model answers. A scenario is a tag of the cases, or their type. The result is kept, but does not count as a test run of the function.


### `Refactoring`

```python
Refactoring(storage: StorageManager, runner: TestRunner)
```

Suggestions for the prompts of registered functions, and their test.

- `suggest(function_id: str, version: Optional[int] = None) -> dict[str, Any]`: Suggestions for the prompt in the code or a saved version. Nothing runs.
- `test(function_id: str, version: Optional[int] = None, use_llm: bool = True, concurrency: Optional[int] = None, repeat: Optional[int] = None, username: Optional[str] = None) -> dict[str, Any]`: Measure the suggestions one after the other and adopt those that do no harm.

    An adopted prompt is saved in the function's history. The code is never changed.


### `Monitor`

```python
Monitor(storage: StorageManager, send: Callable[[str, str, dict[str, Any]], None])
```

Judges the recorded calls and keeps the alerts.

- `calls(function_id: str) -> list[Call]`: The function's newest calls, as many as are needed to judge it.
- `check(function_id: str, calls: Optional[Sequence[Call]] = None)`: Open and close the function's alerts. `calls` come newest first.
- `accept(alert_id: int, username: Optional[str] = None) -> bool`: Take the present state as the new normal. False if there is no such open alert.
- `overview(minutes: int = 60, function_id: Optional[str] = None) -> dict[str, Any]`: The calls of the last `minutes`: per function, over time, and the newest ones.

### `CallWatcher`

```python
CallWatcher(storage: StorageManager, monitor: Monitor, budgets: Optional[Budgets] = None)
```

Looks for new calls in the background, reports them and has them judged.

- `add_listener(listener: Callable[[list[dict[str, Any]], bool], None])`: Call `listener(calls, missed)` for new calls, oldest first.

    `missed`: there were too many to report all of them.

- `remove_listener(listener: Callable[[list[dict[str, Any]], bool], None])`: Stop calling a listener that was added.
- `start()`: Start watching. Several servers in one process share one thread.
- `stop()`
- `poll() -> int`: Look once and return the number of new calls. The first time only marks the place.

- `usage`: [`Usage`](#usage)

## Classes

### `StorageManager`

```python
StorageManager(storage_dir: Optional[str] = None, backend: Optional[Backend] = None)
```

Stores and reads everything. Nothing is created until the first use.

- `storage_dir`: Folder of the SQLite file and the chat histories.
- `db_path`: The SQLite file, if no other database is configured.
- `backend`: The database that is configured now.
- `close()`: Close the connections to a database server. The next use opens them again.
- `log_execution(function_id: str, args: tuple, kwargs: dict, result: Any, execution_time: Optional[float] = None, success: bool = True, arguments: Optional[dict[str, str]] = None)`: Record one ordinary call of a decorated function.

    `arguments`: what `describe_arguments()` said before the call, in case the function changes them.

- `get_execution_history(function_id: str, limit: int = 100) -> list[dict[str, Any]]`: Recorded calls of a function, newest first.
- `get_calls(function_id: Optional[str] = None, limit: int = 100, columns: Optional[Iterable[str]] = None) -> list[dict[str, Any]]`: The newest calls first, of one function or of all.
- `open_alert(function_id: str, kind: str, message: str, data: dict[str, Any]) -> bool`: Record a problem. False if it is already open, also if another server was faster.
- `close_alert(alert: dict[str, Any], status: str, last_call: Optional[int] = None, username: Optional[str] = None) -> bool`: Set `resolved` or `accepted`. False if somebody else closed it first.
- `get_alerts(limit: Optional[int] = None, **where: Any) -> list[dict[str, Any]]`
- `save_comparison(comparison: dict[str, Any])`
- `get_comparisons(limit: int = 20, **where: Any) -> list[dict[str, Any]]`
- `save_run(report: dict[str, Any])`: Save a finished run and its individual results together.
- `get_runs(function_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]`: Newest runs first, without the full report.
- `get_run(run_id: str) -> Optional[dict[str, Any]]`: The full report of a run, or None if there is none with this id.
- `get_run_reports(function_id: Optional[str] = None, limit: int = 50, pool_name: Optional[str] = None) -> list[dict[str, Any]]`: Newest runs first, with their full reports.
- `get_latest_run(function_id: str) -> Optional[dict[str, Any]]`: The newest run with its full report.
- `get_test_results(function_id: Optional[str] = None, limit: int = 1000, offset: int = 0) -> list[dict[str, Any]]`: Single results of all versions, newest first.
- `count_test_results(function_id: Optional[str] = None) -> int`: How many results get_test_results() could return without a limit.
- `save_prompt_improvement(function_id: str, original_prompt: str, improved_prompt: str, improvement_reason: str, performance_score: float, baseline_score: Optional[float] = None)`: Save an improvement.

    With `baseline_score` both scores were measured by a test run. Without it `performance_score` is only the improver's confidence.

- `get_prompt_improvements(function_id: Optional[str] = None) -> list[dict[str, Any]]`: Better prompts that were found or proposed, newest first.
- `save_prompt_version(function_id: str, prompt: str, source: str, note: str = '', username: Optional[str] = None, run_id: Optional[str] = None, score: Optional[float] = None) -> dict[str, Any]`: Add a prompt to the function's history and return the entry.

    A prompt that is already there keeps its number and only gets the new score. `source` tells where it comes from: `code`, `run` or `user`.

- `get_prompt_versions(function_id: str) -> list[dict[str, Any]]`: The function's prompts, newest first.
- `get_prompt_version(function_id: str, version: int) -> Optional[dict[str, Any]]`: One entry of the function's prompt history, or None.
- `save_knowledge(function_id: str, knowledge_type: str, content: str, metadata: Optional[dict[str, Any]] = None)`: Remember something about a function, such as what a changed prompt gained.
- `get_knowledge(function_id: Optional[str] = None, knowledge_type: Optional[str] = None, limit: Optional[int] = None) -> list[dict[str, Any]]`: What save_knowledge() stored, newest first.
- `save_chat_history(session_id: str, messages: list[dict[str, Any]])`: Write a conversation to a file, replacing an earlier one of the session.
- `load_chat_history(session_id: str) -> Optional[list[dict[str, Any]]]`: The messages of a session, or None if there is none.
- `add_user(username: str, password_hash: str, role: str)`: Raises DuplicateError if the name is taken.
- `get_users() -> list[dict[str, Any]]`: All users with their password hashes. Accounts.list_users() leaves those out.
- `get_user(username: str) -> Optional[dict[str, Any]]`: One user, or None.
- `update_user(username: str, **values: Any) -> int`: Change columns of a user. Returns 0 if there is no such user.
- `delete_user(username: str) -> int`: Delete a user and their tokens. What they wrote stays.
- `add_token(token_hash: str, username: str, kind: str, name: str)`: Store the hash of a session (`kind` is `session`) or an API token (`api`).
- `get_tokens(**where: Any) -> list[dict[str, Any]]`: The tokens whose columns have the given values.
- `delete_tokens(**where: Any) -> int`: Delete the tokens whose columns have the given values and count them.
- `add_comment(run_id: str, username: Optional[str], text: str)`: Add a comment to a run. `username` is None without login.
- `get_comments(run_id: str) -> list[dict[str, Any]]`: Oldest first, as in a conversation.
- `log_activity(username: Optional[str], action: str, target: str, detail: str = '')`: Record who did what, for the team page of the dashboard.
- `get_activity(limit: int = 50) -> list[dict[str, Any]]`: The newest entries of log_activity().
- `add_webhook(url: str, events: list[str], secret: str) -> dict[str, Any]`: Save a receiver and return it with its id. Webhooks.add() checks the values first.
- `get_webhooks() -> list[dict[str, Any]]`: All receivers with their secrets, newest first.
- `set_webhook_status(webhook_id: int, status: str)`: Remember how the last delivery went.
- `delete_webhook(webhook_id: int) -> int`: Delete a receiver. Returns 0 if there is none with this id.
- `add_usage(row: dict[str, Any])`
- `get_usage(by: tuple[str, ...], since: str, function_id: Optional[str] = None) -> list[dict[str, Any]]`: The recorded usage since a time, added up by the columns in `by`.
- `get_requests(function_id: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]`: The newest LLM calls, of one function or of all, one by one.
- `get_call_tokens(function_id: str, limit: int = 100) -> list[dict[str, Any]]`: The tokens of the newest LLM calls inside ordinary calls. None: not reported.
- `set_price(model: str, price: dict[str, Optional[float]])`
- `get_prices() -> dict[str, dict[str, Any]]`: Model -> its prices, see tokens.PRICES.
- `delete_price(model: str) -> int`
- `add_budget(**values: Any) -> dict[str, Any]`
- `get_budgets() -> list[dict[str, Any]]`
- `update_budget(budget_id: int, where: dict[str, Any], values: dict[str, Any]) -> int`: Change a budget if it still has the values in `where`.
- `delete_budget(budget_id: int) -> int`
- `get_all_functions() -> list[str]`: Every function with recorded activity.
- `get_function_stats(function_id: str) -> dict[str, Any]`: Counts and averages of a function, and the scores of its latest run.
- `get_summary() -> dict[str, Any]`: Totals over all functions.
- `cleanup_old_data(days_old: int = 30)`: Delete calls, results, runs, comparisons and usage older than `days_old` days.

    Usage stays for at least 31 days, since budgets for the month need it.


### `Accounts`

```python
Accounts(storage: StorageManager)
```

Everything about who may use this installation.

- `login_required() -> bool`: Whether requests need a login: once there is a user, or if it is configured.
- `list_users() -> list[dict[str, Any]]`: All users by name, with their role and since when they exist.
- `add_user(username: Any, password: Any, role: Any = 'member') -> dict[str, Any]`: Add a user. The first one has to be an admin and turns the login on.
- `set_role(username: str, role: Any)`: Change what a user may do. The last admin has to stay one.
- `set_password(username: str, password: Any)`: Change the password and end the user's sessions. API tokens stay valid.
- `remove_user(username: str)`: Delete a user with all sessions and tokens. The last admin has to stay.
- `check_password(username: Any, password: Any) -> bool`: Whether the name and the password belong together.
- `create_session(username: str) -> str`: The secret of a new session, which ends after SESSION_LIFETIME.
- `create_api_token(username: str, name: Any) -> str`: The secret of a new token for scripts. It is not stored and cannot be shown again.
- `list_api_tokens(username: str) -> list[dict[str, Any]]`: The user's API tokens, without their secrets.
- `delete_api_token(username: str, token_id: int) -> bool`: Delete one of the user's API tokens. Returns False if there is none with this id.
- `end_session(token: str)`: Log out: the session's secret is worth nothing afterwards.
- `authenticate(token: Optional[str]) -> Optional[dict[str, Any]]`: The user that a session or an API token belongs to.

### `PromptImprover`

```python
PromptImprover(storage_manager: StorageManager)
```

Parses, analyses and improves prompts.

- `parse_system_prompt(prompt: str) -> dict[str, Any]`: Split a prompt into the elements the analysis looks for.
- `analyze_prompt(prompt: str) -> PromptAnalysis`: Score a prompt by the elements it contains. No LLM is involved.
- `learn(function_id: str, before: str, after: str, gain: float)`: Remember how much a change of the prompt gained in a test. It can be negative.
- `patterns() -> list[dict[str, Any]]`: Which kinds of changes helped in the last 500 attempts, the best first.
- `improve_prompt(function_id: str, original_prompt: str, test_results: Optional[list[dict[str, Any]]] = None, improvement_type: str = 'auto', *, provider_type: Optional[str] = None, tried: Optional[dict[str, float]] = None, save: bool = True) -> PromptImprovement`: Propose a better version of a prompt.

    - `test_results`: Results of the prompt (`input`, `expected_output`, `actual_output`, `score`, `error`), to learn from.
    - `improvement_type`: `auto`, `clarity`, `specificity`, `completeness` or `performance`.
    - `provider_type`: Provider that writes the prompt (default: the configured one).
    - `tried`: Prompts that were already measured, with their scores.
    - `save`: Whether to record the proposal in the storage.

    Raises BudgetExceeded if a budget does not allow to ask the LLM.

- `get_improvement_history(function_id: str) -> list[dict[str, Any]]`: Better prompts that were found or proposed for a function, newest first.

### `PromptImprovement`

A proposed prompt. `changed` is False when there was nothing to propose.

- `original_prompt: str`
- `improved_prompt: str`
- `improvement_reason: str`
- `confidence_score: float`
- `method: str`: "llm", "rules" or "none"

- `changed`: Whether there is a proposal at all.

### `PromptAnalysis`

Heuristic scores (0 to 1) and findings for a prompt.

- `clarity_score: float`
- `specificity_score: float`
- `completeness_score: float`
- `potential_issues: list[str]`
- `suggested_improvements: list[str]`

### `TestRunner`

```python
TestRunner(storage_manager: StorageManager, prompt_improver: PromptImprover, pool_manager: Optional[TestDataPoolManager] = None, usage: Optional[Usage] = None)
```

Runs tests and records what they show.

- `add_test_callback(callback: Callable[[TestResult], None])`: Call `callback` with every result as soon as it is known.
- `add_run_callback(callback: Callable[[TestRunReport], None])`: Call `callback` with the report of every run when it is finished.
- `run(function_id: str, max_iterations: Optional[int] = None, target_score: Optional[float] = None, auto_improve: Optional[bool] = None, test_cases: Optional[list] = None, concurrency: Optional[int] = None, prompts: Optional[list[str]] = None, repeat: Optional[int] = None, priority: Optional[str] = None, holdout: Optional[float] = None) -> TestRunReport`: Test a function and, unless told otherwise, look for a better prompt.

    The unchanged function is measured first (version `v0`). Every other version is compared with it on the same cases. Arguments left at None come from the decorator. `prompts` are measured in any case, also without `auto_improve`. A version that scores higher is measured again, together with the best one so far, and only adopted if it still leads. With `priority` only cases that are at least this important run. The most important ones always come first. With `repeat` every case runs several times: its score is the average, and the spread shows how stable the function is. `holdout` is the share of the cases that an LLM does not see when it writes a prompt. A prompt that is not clearly better on them too may only fit the others, so it is not adopted. When a budget is used up, the run ends before the next LLM call and the report has what was measured until then.

- `measurement(function_id: str, test_cases: Optional[list] = None, concurrency: Optional[int] = None, repeat: Optional[int] = None) -> 'Measurement'`: Compare prompts and models of your choice. Unlike `run()` it records nothing.
- `run_automated_tests(function_id: str, max_iterations: Optional[int] = None) -> list[TestResult]`: Like `run()`, returning only the individual results.
- `run_all(**options) -> list[TestRunReport]`: Run every registered function.
- `get_test_results(function_id: str) -> list[dict[str, Any]]`: Recorded results of a function from all runs, newest first.
- `get_function_performance(function_id: str) -> dict[str, Any]`: How the unchanged function scored over its recorded runs, newest first.
- `current_prompt(function_id: str) -> Optional[str]`: The function's prompt as far as it is known without calling it.

### `Insights`

```python
Insights(storage: StorageManager, improver: PromptImprover)
```

Reads the runs in the storage. Nothing here calls an LLM.

Runs with the mock provider say nothing about a prompt, so `find()` leaves them out.

- `timeline(function_id: Optional[str] = None, days: int = 30) -> list[dict[str, Any]]`: Runs and scores per day (UTC), oldest first. Days without runs are left out.
- `find(function_id: Optional[str] = None) -> list[dict[str, Any]]`: What deserves attention, warnings first.

### `Webhooks`

```python
Webhooks(storage: StorageManager)
```

Registers receivers and sends events to them in the background.

- `add_listener(listener: Callable[[str, str, dict[str, Any]], None])`: Call `listener(event, text, data)` in this process for every event.
- `remove_listener(listener: Callable[[str, str, dict[str, Any]], None])`: Stop calling a listener that was added.
- `add(url: Any, events: Any = None) -> dict[str, Any]`: Register a receiver, by default for all events. The result has the secret.
- `send(event: str, text: str, data: dict[str, Any])`: Queue an event for everybody who wants it. Never raises.
- `ping(hook: dict[str, Any]) -> str`: Send a test event now and return what happened.
- `run_finished(report: TestRunReport)`: Send the events of a test run.

### `TestRunReport`

Everything one test run found out.

- `run_id: str`
- `function_id: str`
- `target_score: float`
- `case_count: int`
- `results: list[TestResult]`
- `versions: list[dict[str, Any]]`
- `initial_prompt: Optional[str]`
- `best_prompt: Optional[str]`
- `initial_score: float`: the function as it is
- `best_score: float`: the best version tried
- `best_parameters: dict[str, Any]`
- `notes: list[str]`
- `repeat: int`: how often each case ran
- `is_mock: bool`: the mock provider answered, at least in part
- `test_pool: Optional[dict[str, Any]]`
- `held_out: Optional[dict[str, Any]]`
- `stopped: Optional[str]`
- `incomplete: bool`
- `usage: dict[str, Any]`

- `passed`: Whether the function reaches the target as it is, without changes.
- `improved`: Whether a version scored better than the unchanged function.
- `to_dict() -> dict[str, Any]`: The report as a dict, with `passed` and `improved`. Report files show it.

### `TestResult`

Outcome of one test case with one prompt version.

Input and outputs are kept in a form that JSON can store.

- `function_id: str`
- `test_name: str`
- `prompt_version: str`
- `input: Any`
- `expected_output: Any`
- `actual_output: Any`
- `score: float`
- `success: bool`: the function returned without an error
- `passed: bool`: and the score reached the target
- `error: Optional[str]`
- `duration: float`
- `weight: float`
- `metadata: dict[str, Any]`
- `input_tokens: Optional[int]`
- `output_tokens: Optional[int]`
- `cached: bool`: at least one reply came from the cache, so the duration says little

- `to_dict() -> dict[str, Any]`: The result as a dict that JSON can store.

### `TestDataPoolManager`

```python
TestDataPoolManager(pools_dir: Optional[str] = None)
```

Reads and writes pools, one JSON file per pool. Every change makes a new version.

- `pools_dir`: Folder of the pool files.
- `create_pool(pool: TestDataPool, *, replace: bool = True, author: Optional[str] = None, note: str = '') -> bool`: Write a pool, by default replacing one with the same name.

    To change a stored pool while others may do the same, use `edit()`.

- `edit(name: str, *, author: Optional[str] = None, note: str = '', base_version: Optional[int] = None) -> Iterator[TestDataPool]`: Change a stored pool: `with manager.edit("greet") as pool: ...`.

    Nobody else can change it inside the `with` block, and everything done there becomes one version, or nothing if there is an error. `base_version` is the version that the person making the change has seen. If somebody else changed the same case since then, the result is a PoolConflictError. Changes to other cases do not matter.

- `load_pool(name: str) -> Optional[TestDataPool]`: Read a pool, or return None when there is none with this name.
- `require_pool(name: str) -> TestDataPool`: Like `load_pool()`, but an error when there is none.
- `list_pools() -> list[str]`: The names of all pools, sorted.
- `delete_pool(name: str, purge: bool = False) -> bool`: Delete a pool. Its versions stay and can be restored, unless `purge` is set.
- `get_versions(name: str, limit: int = 50) -> list[dict[str, Any]]`: The newest versions first, without their cases. Also works for a deleted pool.
- `get_version(name: str, number: int) -> Optional[dict[str, Any]]`: `version`, `created`, `author`, `note` and the `pool` as it was then.
- `compare_versions(name: str, old: int, new: Optional[int] = None) -> dict[str, Any]`: What changed between two versions. Without `new`, up to the present state.
- `restore_version(name: str, number: int, *, author: Optional[str] = None, base_version: Optional[int] = None) -> TestDataPool`: Make an old version the present one, as a new version. Brings back deleted pools.
- `get_test_case(name: str, case_id: str) -> Optional[TestCase]`: One case of a stored pool, or None.
- `add_test_case(name: str, test_case: TestCase, case_type: str = 'test_cases') -> bool`: Add a case to a stored pool. Returns False when the pool does not exist.
- `get_statistics(name: str) -> dict[str, Any]`: Counts, average weight and tags of a stored pool. Empty when there is none.

### `TestDataPool`

A named set of test cases, by default for the function of the same name.

- `name: str`
- `description: str`
- `category: str`
- `test_cases: list[TestCase]`
- `edge_cases: list[TestCase]`
- `negative_cases: list[TestCase]`
- `metadata: dict[str, Any]`
- `version: int`
- `modified: bool`

- `all_cases`: The cases of all three types.
- `total_cases`: How many cases there are.
- `identity() -> dict[str, Any]`: Tells which content this is, for the report of a test run.
- `average_weight`: The mean weight of the cases. 0 for an empty pool.
- `add_test_case(input_data: Any, expected_output: Any = None, description: str = '', weight: float = 1.0, tags: Optional[list[str]] = None, case_id: Optional[str] = None, case_type: str = 'test_cases', priority: str = 'normal', category: str = '') -> TestCase`: Add a case and return it. An id is generated unless one is given.
- `free_id(taken: Collection[str]) -> str`: A new id in the style of the pool that is not in `taken`.
- `update_test_case(case_id: str, changes: dict[str, Any]) -> TestCase`: Change fields of a case (see CASE_FIELDS) and return the new one.
- `remove_test_case(case_id: str) -> TestCase`
- `cases_by_id() -> dict[str, dict[str, Any]]`: Every case as a dict that also has its `type`.
- `get_cases_by_tag(tag: str) -> list[TestCase]`: The cases that have this tag.
- `get_cases_by_weight_range(min_weight: float, max_weight: float) -> list[TestCase]`: The cases with a weight between the two, both included.
- `get_random_case(include_edge: bool = True, include_negative: bool = True) -> TestCase`: Pick a case at random, in proportion to the weights.

### `TestCase`

One input and the output expected for it.

- `id: str`
- `input: Any`
- `expected_output: Any`
- `weight: float`
- `tags: list[str]`
- `description: str`
- `priority: str`
- `category: str`

### `PoolAssistant`

```python
PoolAssistant(runner: TestRunner)
```

Reads functions through the test runner and asks the LLM.

- `generate(pool: TestDataPool, count: int = 10, function_id: Optional[str] = None, instructions: str = '') -> dict[str, Any]`: Let the LLM write `cases` that the pool does not have yet.

    They come from the description, the prompt and the arguments of a function (by default the loaded one that uses the pool) and from the cases that exist. `is_mock` means that there is no LLM and no case.

- `from_calls(pool: TestDataPool, count: int = 10, function_id: Optional[str] = None, only_failed: bool = False) -> dict[str, Any]`: Propose `cases` from what a function was really asked, without an LLM.

    They are taken from the newest recorded calls of the function (by default the one that uses the pool). Calls that raised an error come first, up to half of the cases, then different kinds of input in turn. The expected output is what the function answered, so it is only right if that answer was.

- `classify(pool: TestDataPool, method: str = 'auto', overwrite: bool = False) -> dict[str, Any]`: Propose a category and more tags for the cases of a pool.

    `auto` asks the LLM if there is one and follows fixed rules otherwise. Existing tags always stay. Cases that have a category are skipped unless `overwrite` is set.

- `prioritize(pool: TestDataPool, overwrite: bool = False) -> dict[str, Any]`: Propose which cases matter most, from the recorded test runs with this pool.

    No LLM is asked. Priorities other than `normal` stay unless `overwrite` is set.

- `check_outputs(pool: TestDataPool, function_id: Optional[str] = None) -> dict[str, Any]`: Let the LLM look for wrong expected outputs, and for cases that test the same.

    `issues` have the form of `check_pool()`. They are doubts, not facts.


### `PoolConflictError`

```python
PoolConflictError()
```

Somebody else changed the same thing in the meantime.

### `NotInPoolError`

```python
NotInPoolError()
```

The pool, the case or the version does not exist.

### `check_pool`

```python
check_pool(pool: TestDataPool, min_cases: int = MIN_CASES) -> list[dict[str, Any]]
```

What deserves attention: `kind`, `severity`, `message` and `case_ids`.

## Optimization

### `PromptOptimizer`

```python
PromptOptimizer(max_generations: int = 2, target_score: float = 0.85)
```

Generates prompt variations, scores their outputs and refines the best one.

- `async analyze_user_input(user_input: str) -> dict[str, str]`: Choose the direction in which to improve the prompt.
- `generate_mutations(request: Request, analysis: dict[str, str]) -> list[tuple[str, str]]`: Build the variations. The first, `base`, is the request as it came.
- `async evaluate_output(output: str, request: Request) -> dict[str, Any]`: Score an output on every criterion that applies to the request.

    Keywords are checked exactly. The expected output and the custom requirements are graded by the LLM, or by word overlap without one.

- `async refine(best: dict[str, Any], request: Request) -> Optional[str]`: Have the LLM rewrite the best prompt to fix what the judge criticised.
- `async stream(request: Request, stop_event: Optional[Event] = None) -> AsyncIterator[dict[str, Any]]`: Optimize and yield progress events.

    The last event is `final_results`, or `stopped` when `stop_event` was set. Raises RuntimeError when every variation failed. When a budget is used up, the results are those of the variations measured until then.

- `async optimize(request: Request, on_progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]`: Optimize and return the final results. `on_progress` gets a message per step.

### `optimize_many`

```python
async optimize_many(
    requests: list[dict[str, Any]],
    concurrency: int = 3,
) -> list[dict[str, Any]]
```

Optimize several prompts, a few at the same time.

Every request is a dict with the arguments of `build_request()`. The results are in the same order. A failed one is `{"error": message}`.

### `optimize_prompt_simple`

```python
async optimize_prompt_simple(
    user_input: str,
    expected_output: str = '',
    product_name: str = '',
    exclude_keywords: Optional[list[str]] = None,
    custom_mutators: Optional[list[str]] = None,
    evaluation_weights: Optional[dict[str, float]] = None,
) -> dict[str, Any]
```

Optimize a prompt and return the final results.

### `optimize_prompt_streaming`

```python
async optimize_prompt_streaming(
    user_input: str,
    expected_output: str = '',
    product_name: str = '',
    exclude_keywords: Optional[list[str]] = None,
    custom_mutators: Optional[list[str]] = None,
    evaluation_weights: Optional[dict[str, float]] = None,
    stop_event: Optional[Event] = None,
) -> AsyncIterator[dict[str, Any]]
```

Optimize a prompt and yield progress events, see PromptOptimizer.stream.

## Reports

### `render_reports`

```python
render_reports(reports: list[Report], format: str) -> str
```

The text of a report file.

- `reports`: Run reports as dicts, from `TestRunReport.to_dict()` or the storage.
- `format`: `html`, `md`, `csv`, `json`, `xml`, or the name of a plugin's format.

### `write_report`

```python
write_report(reports: list[Report], path: str)
```

Write a file in the format that its ending names.

## Scoring

All scores are between 0 and 1. [Scoring](SCORING.md) helps to choose.

### `similarity_score`

```python
similarity_score(output: Any, expected: Any) -> float
```

How close an output is to the expected one. Equal values score 1.

### `exact_score`

```python
exact_score(output: Any, expected: Any) -> float
```

1 if the output is the expected one apart from case and spaces, else 0.

### `contains_score`

```python
contains_score(output: Any, expected: Any) -> float
```

Whether the expected text occurs in the output, as whole words and in any case.

For a list of texts, the share of them that occur.

### `json_score`

```python
json_score(output: Any, expected: Any) -> float
```

Share of the expected fields that the JSON in the output has with the same value.

Other fields do not matter. An output that is not JSON gets 0, also if it is JSON with text around it, since a program could not read that either.

### `cosine_similarity`

```python
cosine_similarity(text1: str, text2: str) -> float
```

Cosine of the two texts' word counts.

### `rouge_l_score`

```python
rouge_l_score(text1: str, text2: str) -> float
```

ROUGE-L F-measure: the longest word sequence both texts share, in order.

### `keyword_coverage`

```python
keyword_coverage(text: str, keywords: Optional[list[str]]) -> float
```

Share of the keywords that occur in the text.

### `structure_score`

```python
structure_score(text: str) -> float
```

Rough measure of layout: headings, lists, paragraphs and length.

### `composite_score`

```python
composite_score(
    output: str,
    expected_output: str,
    keywords: Optional[list[str]] = None,
    weights: Optional[dict[str, float]] = None,
) -> float
```

Weighted mean of the cosine, rouge, keywords and structure scores.

### `final_score_with_forbidden_check`

```python
final_score_with_forbidden_check(
    base_score: float,
    output: str,
    forbidden_words: Optional[list[str]],
) -> float
```

Subtract 0.3 for one forbidden word, 0.6 for more.

### `evaluate_prompt_quality`

```python
evaluate_prompt_quality(
    output: str,
    expected_output: str,
    keywords: Optional[list[str]] = None,
    forbidden_words: Optional[list[str]] = None,
    custom_criteria: Optional[dict[str, Any]] = None,
) -> dict[str, Any]
```

Score an output on every text metric and return the breakdown.

`custom_criteria` may hold `min_length` and `max_length` (in words) and `contains_phrase`. Together they make up 20% of the final score.

## LLM providers

### `LLMProvider`

```python
LLMProvider()
```

Base class. Subclass it and pass an instance to set_provider() for others.

`ask()` should tell the tokens with report_usage(). Otherwise they are unknown.

- `async ask(system_prompt: str, user_input: str, **kwargs) -> str`: Send one request and return the text of the answer. Errors are raised.

    `kwargs` holds the extra arguments of ask_llm() that the provider accepts.

- `accepted(parameters: dict[str, Any]) -> dict[str, Any]`: `parameters` without the unsupported ones.

### `OpenAIProvider`

```python
OpenAIProvider(api_key: Optional[str] = None, model: Optional[str] = None)
```

OpenAI chat completions. Uses OPENAI_API_KEY and OPENAI_MODEL unless they are given.

Set OPENAI_BASE_URL for a compatible local server.

### `AnthropicProvider`

```python
AnthropicProvider(api_key: Optional[str] = None, model: Optional[str] = None)
```

Anthropic Claude. Uses ANTHROPIC_API_KEY and ANTHROPIC_MODEL unless they are given.

Temperature, top_p and top_k are left out, since the API rejects them.

### `GeminiProvider`

```python
GeminiProvider(api_key: Optional[str] = None, model: Optional[str] = None)
```

Google Gemini. Uses GEMINI_API_KEY and GEMINI_MODEL unless they are given.

### `LangChainProvider`

```python
LangChainProvider(chat_model: Any)
```

Any LangChain chat model: `set_provider(LangChainProvider(model))`.

### `MockProvider`

```python
MockProvider(reply: Optional[Callable[[str, str], str]] = None)
```

Offline provider.

Without `reply` it returns a fixed text that ignores the prompt, so every prompt scores the same: enough to try the workflow, not to compare prompts.

### `get_provider`

```python
get_provider(provider_type: Optional[str] = None) -> LLMProvider
```

Return the provider for `provider_type`, or the default one.

The default is the one given to set_provider(), then AUTOPROMPTIX_PROVIDER, then whichever API key is set, then the mock. `openai:gpt-4o` chooses a model.

### `set_provider`

```python
set_provider(provider: LLMProvider)
```

Use `provider` whenever no provider is named explicitly.

### `reset_provider`

```python
reset_provider()
```

Forget the custom provider and any created ones.

### `ask_llm`

```python
async ask_llm(
    prompt: str,
    user_input: str,
    provider_type: Optional[str] = None,
    **kwargs,
) -> str
```

Send `prompt` as the system prompt and `user_input` as the user message.

Extra arguments go to the provider's API call.

### `reset_cache`

```python
reset_cache()
```

Forget the caches of this process. Replies in Redis stay there.

## Usage and budgets

### `Usage`

```python
Usage(storage: StorageManager)
```

The recorded usage, the prices of the models and the budgets.

- `record(attempts: list[dict[str, Any]], status: str = 'ok', duration: Optional[float] = None)`: Record one call, of which each model that worked on it has an entry in `attempts`.

    A storage problem must not break the function that made the call.

- `check(model: Optional[str])`: Raise BudgetExceeded if a budget does not allow another call of `model` now.
- `limit(max_tokens: Optional[int] = None, max_cost: Optional[float] = None) -> Iterator[Ledger]`: A budget for everything that is tested inside the `with` block, together.

    `max_cost` is in US dollars. The result counts what is used.

- `prices() -> dict[str, dict[str, Any]]`
- `set_price(model: Any, input_price: Any, output_price: Any, cached_input_price: Any = None, cache_write_price: Any = None) -> dict[str, Any]`: Set what a model costs, in US dollars for a million tokens.

    It also applies to usage from before.

- `remove_price(model: str) -> bool`
- `statistics(days: int = 30, function_id: Optional[str] = None) -> dict[str, Any]`: Tokens and cost of the last `days` days, today included, in UTC.

    `by_day` leaves out days without calls.

- `calls(days: int = 30, function_id: Optional[str] = None, limit: int = 100) -> dict[str, Any]`: The newest `calls` of the last `days` days, each with its tokens and cost.

    All that a function asked in one call is one entry, also in a test run, where scoring its answer is another one. Other work, such as improving prompts, has an entry for each LLM call. `more`: there are others.


### `report_usage`

```python
report_usage(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    *,
    model: Optional[str] = None,
    provider: Optional[str] = None,
    cached_tokens: Optional[int] = None,
    cache_write_tokens: Optional[int] = None,
    duration: Optional[float] = None,
)
```

Tell how many tokens an LLM call used. None means unknown.

A provider calls it in `ask()`, more than once if several models worked on the request; the last one gave the answer. A function that uses an SDK without ask_llm() calls it after each request, with the `model`.

- `input_tokens`: All of the input, including the next two.
- `cached_tokens`: Input that the provider read from its prompt cache.
- `cache_write_tokens`: Input that the provider wrote to its prompt cache.
- `duration`: Seconds. ask_llm() measures it.

### `BudgetExceeded`

```python
BudgetExceeded()
```

A budget does not allow another LLM call.

## Plugins

[Writing a plugin](PLUGINS.md) has examples.

`plugins` offers:

- `add_scorer(name: str, scorer: Callable[[Any, Any], float])`: `scorer(output, expected) -> 0..1`, used with `scorer="name"`.
- `add_provider(name: str, factory: Callable[[], Any])`: `factory()` returns an LLMProvider, used with `client="name"`.
- `add_storage(scheme: str, factory: Callable[[str], Any])`: `factory(url)` returns a storage Backend for URLs like `scheme://...`.
- `add_report(name: str, render: Callable[[list[dict[str, Any]]], str])`: `render(reports) -> text`, used for files that end in `.name`.
- `get(kind: str, name: str) -> Any`: What a plugin added as `kind` under this name, or None.
- `names(kind: str) -> list[str]`: What there is of a kind: `scorer`, `provider`, `storage` or `report`.
- `load()`: Run every plugin once. A broken one is logged and skipped.
- `reset()`: Forget all plugins. The next lookup loads them again.
