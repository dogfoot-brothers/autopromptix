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
    role: str = 'assistant',
    temperature: float = 0.7,
    max_tokens: int = 100,
    test_data_pool: Optional[str] = None,
    **options,
) -> Callable
```

Register a function with its model settings.

The function reads them with `use_param("temperature")` and so on, which also lets a test run vary them. Any option of `test()` is accepted too.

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
) -> Callable
```

Register a function for automated testing.

- `expected_output`: Expected text, a path to a file holding it, or one line of a file (`./output.txt/@L31`). Used for cases without their own.
- `test_types`: Extra sweeps: `system_prompt`, `temperature`, `top_k`.
- `client`: Provider that writes improved prompts (`openai`, `anthropic`, `gemini`, `mock` or a plugin's). Default: chosen from the available API keys.
- `max_iterations`: Most prompt versions to try (default 10).
- `target_score`: Stop improving at this average score (default 0.85).
- `auto_improve`: Whether a run may try improved prompts (default True).
- `prompt_variations`: Complete alternative prompts to try.
- `config_file`: JSON or YAML file with any of these settings. Its values win.
- `test_cases`: A list, a function that returns one, or a CSV, JSON, JSON Lines or YAML file. It holds inputs, `(input, expected)` pairs, or dicts with `input` and `expected_output`. A dict input is passed as keyword arguments. Any list counts as a pair, so write a list input as `{"input": [...]}`.
- `test_data_pool`: Pool to take cases from (default: one named like the function, if it exists).
- `scorer`: `scorer(output, expected) -> 0..1`, `"llm"` to have the provider grade each output, or the name of a plugin's scorer.
- `concurrency`: Cases to run at the same time (default 1). The function must then be safe to call from several threads.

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

### `self_test_system_prompt`

```python
self_test_system_prompt(func: Callable) -> Callable
```

### `self_test_temperature`

```python
self_test_temperature(func: Callable) -> Callable
```

### `self_test_k`

```python
self_test_k(func: Callable) -> Callable
```

### `client`

```python
client(client_type: str) -> Callable
```

## Registry

### `get_test_registry`

```python
get_test_registry() -> dict[str, Any]
```

### `get_function_metadata`

```python
get_function_metadata(func_id: str) -> dict[str, Any]
```

### `clear_test_registry`

```python
clear_test_registry()
```

## Shared instances

Ready to use, with the settings in the [configuration](CONFIGURATION.md). They touch the disk on first use, not on import.

- `storage`: [`StorageManager`](#storagemanager)
- `accounts`: [`Accounts`](#accounts)
- `prompt_improver`: [`PromptImprover`](#promptimprover)
- `test_runner`: [`TestRunner`](#testrunner)
- `test_data_manager`: [`TestDataPoolManager`](#testdatapoolmanager)
- `insights`: [`Insights`](#insights)
- `webhooks`: [`Webhooks`](#webhooks)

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
- `log_execution(function_id: str, args: tuple, kwargs: dict, result: Any, execution_time: Optional[float] = None, success: bool = True)`: Record one ordinary call of a decorated function.
- `get_execution_history(function_id: str, limit: int = 100) -> list[dict[str, Any]]`: Recorded calls of a function, newest first.
- `save_run(report: dict[str, Any])`: Save a finished run and its individual results together.
- `get_runs(function_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]`: Newest runs first, without the full report.
- `get_run(run_id: str) -> Optional[dict[str, Any]]`: The full report of a run, or None if there is none with this id.
- `get_run_reports(function_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]`: Newest runs first, with their full reports.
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
- `get_all_functions() -> list[str]`: Every function with recorded activity.
- `get_function_stats(function_id: str) -> dict[str, Any]`: Counts and averages of a function, and the scores of its latest run.
- `get_summary() -> dict[str, Any]`: Totals over all functions.
- `cleanup_old_data(days_old: int = 30)`: Delete calls, results and runs older than `days_old` days.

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
TestRunner(storage_manager: StorageManager, prompt_improver: PromptImprover, pool_manager: Optional[TestDataPoolManager] = None)
```

Runs tests and records what they show.

- `add_test_callback(callback: Callable[[TestResult], None])`: Call `callback` with every result as soon as it is known.
- `add_run_callback(callback: Callable[[TestRunReport], None])`: Call `callback` with the report of every run when it is finished.
- `run(function_id: str, max_iterations: Optional[int] = None, target_score: Optional[float] = None, auto_improve: Optional[bool] = None, test_cases: Optional[list] = None, concurrency: Optional[int] = None, prompts: Optional[list[str]] = None) -> TestRunReport`: Test a function and, unless told otherwise, look for a better prompt.

    The unchanged function is measured first (version `v0`). Every other version is compared with it on the same cases. Arguments left at None come from the decorator. `prompts` are measured in any case, also without `auto_improve`.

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

- `timeline(function_id: Optional[str] = None, days: int = 30) -> list[dict[str, Any]]`: Runs and scores per day (UTC), oldest first. Days without runs are left out.
- `find(function_id: Optional[str] = None) -> list[dict[str, Any]]`: What deserves attention, warnings first.

### `Webhooks`

```python
Webhooks(storage: StorageManager)
```

Registers receivers and sends events to them in the background.

- `add_listener(listener: Callable[[str, str, dict[str, Any]], None])`: Call `listener(event, text, data)` in this process for every event.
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

- `to_dict() -> dict[str, Any]`: The result as a dict that JSON can store.

### `TestDataPoolManager`

```python
TestDataPoolManager(pools_dir: Optional[str] = None)
```

Reads and writes pools, one JSON file per pool.

- `pools_dir`: Folder of the pool files.
- `create_pool(pool: TestDataPool) -> bool`: Write a pool, replacing one with the same name.
- `load_pool(name: str) -> Optional[TestDataPool]`: Read a pool, or return None when there is none with this name.
- `list_pools() -> list[str]`: The names of all pools, sorted.
- `delete_pool(name: str) -> bool`: Delete a pool. Returns False when there is none with this name.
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

- `all_cases`: The cases of all three types.
- `total_cases`: How many cases there are.
- `average_weight`: The mean weight of the cases. 0 for an empty pool.
- `add_test_case(input_data: Any, expected_output: Any = None, description: str = '', weight: float = 1.0, tags: Optional[list[str]] = None, case_id: Optional[str] = None, case_type: str = 'test_cases') -> TestCase`: Add a case and return it. An id is generated unless one is given.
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

    The last event is `final_results`, or `stopped` when `stop_event` was set. Raises RuntimeError when every variation failed.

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

The default is the one given to set_provider(), then AUTOPROMPTIX_PROVIDER, then whichever API key is set, then the mock.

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
