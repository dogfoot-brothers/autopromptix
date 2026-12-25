# Configuration

Set these variables in the environment, or in a file named `.env` in the folder where you start the command or
in one above it. The environment wins over the file. [.env.example](../.env.example) is a template.

## Model

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | none | Enables the provider. If several are set, the first in this order wins |
| `AUTOPROMPTIX_PROVIDER` | by key | Force `openai`, `anthropic`, `gemini`, [`claude-code`, `codex`](CODING_AGENTS.md), `mock` or one from a [plugin](PLUGINS.md). With a model: `openai:gpt-4o` |
| `OPENAI_MODEL` | `gpt-4o-mini` | |
| `OPENAI_BASE_URL` | OpenAI | A compatible server such as Ollama. Set any `OPENAI_API_KEY` with it |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | |
| `GEMINI_MODEL` | `gemini-3.8-flash` | |
| `AUTOPROMPTIX_CACHE` | off | Reuse replies to equal requests: `memory`, or `redis://host:6379/0` to share them. Hides that a model answers differently each time |
| `AUTOPROMPTIX_CACHE_SECONDS` | one day | How long replies are kept |

These apply to `ask_llm()`, to `scorer="llm"`, and to writing better prompts. A function that calls a
model in its own way keeps its own settings.

Without any key, a mock model answers. Its answers ignore the prompt, so scores and improvements mean
nothing then.

For any other model, pass an `LLMProvider` of your own to `set_provider()`, or write a
[plugin](PLUGINS.md#providers).

## Data

| Variable | Default | Meaning |
|---|---|---|
| `AUTOPROMPTIX_STORAGE_DIR` | `autopromptix_data` | Folder of the SQLite database |
| `AUTOPROMPTIX_DATABASE_URL` | SQLite | `postgresql://user:password@host/name` or `mongodb://host/name`, see [Databases](DEPLOYMENT.md#databases) |
| `AUTOPROMPTIX_POOLS_DIR` | `test_data_pools` | Folder of the [test data pools](TEST_DATA.md) |

Relative folders count from where you start the command. If a function's history seems to be gone, you
probably started in another folder.

## Server

| Variable | Default | Meaning |
|---|---|---|
| `AUTOPROMPTIX_HOST` | `127.0.0.1` | Address to listen on |
| `AUTOPROMPTIX_API_PORT`, `AUTOPROMPTIX_DASHBOARD_PORT` | `8000`, `8001` | |
| `AUTOPROMPTIX_AUTH` | off | `required`: refuse everybody until the first user exists |
| `AUTOPROMPTIX_ALLOWED_HOSTS` | none | Names under which the server may be reached, besides `localhost`, IP addresses and `AUTOPROMPTIX_HOST`, comma-separated |
| `AUTOPROMPTIX_CORS_ORIGINS` | port 3000 on this computer | Other websites that may call the API, comma-separated |
| `AUTOPROMPTIX_MONITOR_SECONDS` | `2` | How often the server looks for new calls of your functions, see [Monitoring](MONITORING.md#monitoring). `0` turns it off |

**Without users there is no login**, and by default only your own computer can connect. Read
[Deployment](DEPLOYMENT.md) before you change `AUTOPROMPTIX_HOST`.

## Plugins

| Variable | Default | Meaning |
|---|---|---|
| `AUTOPROMPTIX_PLUGINS` | none | [Plugins](PLUGINS.md) as `module:function`, comma-separated |

## Per function

Target score, scorer and everything else that belongs to a test are
[settings of the decorator](WRITING_TESTS.md#all-settings-of-autopromptixtest).
