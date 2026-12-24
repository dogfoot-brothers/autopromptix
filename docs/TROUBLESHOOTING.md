# Troubleshooting

The headings are messages as AutoPromptix prints them; `...` stands for a part that differs.
If yours is not here, open an [issue](https://github.com/dogfoot-brothers/autopromptix/issues) with the
command, the message and your version (`autopromptix --version`).

## No message, but the result is odd

**Every score is 0, or every prompt scores the same.** Probably no real model answers. `autopromptix serve`
prints the provider when it starts, and the outputs in a [report](RUN_REPORTS.md#reports-as-files) begin
with `[Mock response`. Set an API key, see [Configuration](CONFIGURATION.md#model). `.env` has to be in the
folder where you start the command, or in one above it.

**Right answers score low.** The default compares words, not meaning. See
[Scoring](SCORING.md#the-default-compares-words).

**The score differs from run to run.** That is the model. See
[Do not trust small gains](IMPROVING_PROMPTS.md#why-a-winner-is-measured-twice).

**The function still fails although a better prompt was found.** The result is about your code, which still
has the old prompt. [Take the new one over](IMPROVING_PROMPTS.md#take-a-prompt-over).

**The history is empty.** The database is in the folder where you started the command. See
[Configuration](CONFIGURATION.md#data).

**The dashboard shows an old version of my function.** The server loads your file once. Restart it.

**`asyncio.run() cannot be called from a running event loop`.** A function that uses `asyncio.run()` is
called from asynchronous code, for example in a notebook. Make it an `async def` and write
`return await ask_llm(...)`.

**The command `autopromptix` is not found.** Activate the environment in which you installed it, or run
`python -m autopromptix`.

**`No module named '...'`.** Your file imports a package that is missing in the environment of
AutoPromptix. Install both in the same one.

## Loading and finding functions

### `File not found: ...`

The path counts from the folder you are in.

### `Cannot load ...: ...`

Your file raised an error while it was imported. The traceback above the message shows the line. Code at
the top level of the file runs on import; put what should not run then under
`if __name__ == "__main__":`.

### `Cannot load ...: a module named '...' is already loaded`

Your file has the name of a module that is already in use, for example `config.py` in two folders, or
`json.py`. Rename the file, or give it as a module: `autopromptix test my_package.config`.

### `No matching functions. Decorate them with @autopromptix.test(...)`

The file has no decorated functions, or `--function` names none of them. Give the name alone, such as
`classify_review`, or the full id.

### `... is not loaded in this server. Start it with: autopromptix serve --load your_module.py`

The dashboard knows this function from earlier runs, but cannot call it. Load its file with `--load`.
If you did, the function or its file may have another name now.

## Test cases

### `... needs arguments but has no test cases. Pass test_cases to the decorator or create a test data pool.`

Add `test_cases`, or a pool with the name of the function.

### `... is a list of ... values, but only (input, expected) pairs are understood. To pass a list to the function, write {"input": [...]}.`

A list or tuple is always read as an input and its expected output. For a list as input, use the form in
the message. This also happens with a missing comma between two cases.

### `The function has no argument for the input of the test case`

The only arguments are the prompt and parameters under test. Add one for the input, for example
`def classify(text, system_prompt="...")`.

### `Test data pool not found: ...`

The name in `test_data_pool` has no file `NAME_test_cases.json` in the pools folder. The folder is
`test_data_pools` where you start the command, unless `AUTOPROMPTIX_POOLS_DIR` says otherwise.

### `... needs a column named input`

The first line of a CSV file has to hold the column names. The file has to be separated by commas, not by
semicolons as some spreadsheets do.

### `Unknown settings in ...: ...`

A file given as `config_file` holds a name that is not a
[setting](WRITING_TESTS.md#all-settings-of-autopromptixtest). Look for a typing error.

## Prompts and parameters

### `The prompt cannot be replaced during a test, so no other prompt was tried. ...`

Wrap the prompt in `use_prompt()`, see
[how AutoPromptix finds the prompt](WRITING_TESTS.md#how-autopromptix-finds-the-prompt). If you did, the function
may not have reached that line, or it runs in a thread that the function starts itself. `use_prompt()`
has to be called in the thread of the function.

### `The prompt differs between test cases, so it cannot be improved as a whole. ...`

The text given to `use_prompt()` contains a part of the input. Mark only the fixed part and fill in the
rest [afterwards](WRITING_TESTS.md#how-autopromptix-finds-the-prompt).

### `The built-in rules have no further suggestion. ...`

Without an LLM there are only a few fixed additions, and all were tried. Set an API key.

### `No improved prompt could be written: ...`

The provider in `client` is unknown, or its package or key is missing. The rest of the message says which.

### `The LLM could not improve the prompt, using rules: ...`

The call failed, or the reply was not usable, for example because it changed a `{placeholder}`. A fixed addition
was tried in its place. If it happens often, use a stronger model.

### `The ... API does not accept ...; ignoring it`

Your function sets a parameter that this provider rejects, such as `temperature` for Claude. The call works
without it.

## Scoring

These appear in a case as `Scoring failed: ...`.

### `unknown scorer ...: use a function or one of: ...`

The name in `scorer` is neither `llm` nor from a loaded plugin. Look for `The plugin ... could not be loaded`
further up, and see [Writing a plugin](PLUGINS.md).

### `the scorer returned ..., expected 0 to 1`

Your scorer returned another number, for example a percentage. Divide it by 100.

### `The judge returned no score: ...`

With `scorer="llm"`, the reply had no usable grade. If it starts with `[Mock response`, there is no API key.
Otherwise use a stronger model as the judge.

## Models

### `OPENAI_API_KEY is not set`

The provider was chosen by `AUTOPROMPTIX_PROVIDER` or `client`, but it has no key. The same message exists for
`GEMINI_API_KEY`.

### `... support needs: pip install ...`

The package of the provider is missing. Install it, or the extra with the name of the provider:
`pip install "autopromptix[openai]"`, with the source you installed from.

### `... is not installed: no command `...` found`

The provider `claude-code` or `codex` needs the command of [Claude Code or Codex](CODING_AGENTS.md) on your `PATH`.

### `... failed: ...`

Claude Code or Codex could not answer, and the rest of the message is its own. If it names a login, sign in again with
`claude auth login` or `codex login`. A login in the desktop app does not count for the command.

### `Unknown provider '...'. Choose one of: ...`

A typing error in `AUTOPROMPTIX_PROVIDER` or `client`, or a plugin that was not loaded.

### `Claude declined the request`

The model refused to answer for safety reasons. Look at the input of the case. `Gemini declined the request` is
the same for Gemini.

### `AUTOPROMPTIX_CACHE must be 'memory' or a redis:// address`

Leave the variable empty to turn the cache off.

## Server and dashboard

### `The dashboard is not built`

The web page is not part of the repository. In a checkout, run `npm ci` and `npm run build` in
`dashboard/frontend`, and reload. If you installed with `pip install .`, install again afterwards. The API works
without it.

### `Port ... is already in use. Choose another one.`

Often another AutoPromptix still runs. Stop it, or use `--api-port` and `--dashboard-port`.

### `This host name is not allowed. If it is yours, add it to AUTOPROMPTIX_ALLOWED_HOSTS.`

You reach the server under a name that it does not know. See [Behind nginx](DEPLOYMENT.md#behind-nginx).

### `Log in, or send an API token as 'Authorization: Bearer <token>'`

The server has users, or `AUTOPROMPTIX_AUTH=required` is set. See the [API](API.md#login).

### `This needs the role ... You are a ...`

An admin can change your role, see [Login and roles](TEAMS.md#login-and-roles).

### `The first user must be an admin`

Otherwise nobody could manage the others: `autopromptix user add NAME --role admin`.

### `The last admin must stay an admin`

Make somebody else an admin first.

### `Too many attempts. Try again in 15 minutes.`

Ten wrong passwords for one name. If you forgot yours, set a new one on the server with
`autopromptix user password NAME`.

### `Send the request with Content-Type: application/json`

With `curl`, add `-H "Content-Type: application/json"`.

### `Internal server error. See the server log.`

The details are in the terminal where the server runs.

## Data

### `Could not record the call to ...: ...`

The function worked, but the call could not be saved. Often the folder is read-only or the database cannot be
reached.

### `Unknown database '...'. Choose one of: ...`

`AUTOPROMPTIX_DATABASE_URL` has to start with `postgresql://` or `mongodb://`, or with the name from a plugin.

### `Pool names may only contain letters, digits, spaces, '-' and '_' (at most 100 characters)`

The name becomes a file name. Choose another one.
