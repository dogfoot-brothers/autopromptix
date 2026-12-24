# AutoPromptix

Test AI functions like ordinary code, and let AutoPromptix look for better prompts.

You decorate a function and give it a few inputs with the output you expect. AutoPromptix runs
the function, scores what comes back, tries other prompts, and keeps one only if it measured
better. Every run is stored, so you can see how a function's quality changes over time.

```text
$ autopromptix test my_app.py --improve
FAIL  my_app.route_ticket  score 0.27 (target 0.90, 3 cases)
      ...
      Best version found: 1.00
      Prompt:
        Decide which team gets the ticket: billing, technical or other.

        Use a short, clearly structured format for the answer.
```

**It helps you if** your program asks an LLM to classify, extract, summarize or answer, and you want to know

- whether a prompt works, with a number instead of a feeling,
- whether a change of the prompt, the model or the code made it worse, before your users notice,
- which of several prompts is best, and what a better one could look like.

**What you get**

- A decorator for functions you already have, sync or async, with any model or framework
- A test and improve loop that measures every prompt on the same cases. It never edits your code
- Scoring by text similarity, by your own function, or by an LLM as the judge
- Prompt history, reports, and insights into regressions and unstable cases
- A command line for CI, a web dashboard, and a REST, GraphQL and Socket.IO API
- Local storage in SQLite without an account or a server. For teams: login, roles, PostgreSQL, webhooks
- OpenAI, Anthropic, Gemini, LangChain chat models, and plugins for everything else
- [Claude Code and Codex](docs/CODING_AGENTS.md): use their login instead of an API key, improve `CLAUDE.md`,
  `AGENTS.md` and skills without Python, or let them use AutoPromptix over MCP

## Installation

Python 3.11 or newer:

```bash
pip install "autopromptix[ai] @ git+https://github.com/dogfoot-brothers/autopromptix"
```

or, from a checkout, `pip install -e ".[ai]"`. The extras in brackets add optional packages. Combine
them with commas.

| Extra | Adds |
|---|---|
| `openai`, `anthropic`, `gemini` | The SDK of that provider |
| `langchain` | Use of LangChain chat models |
| `postgres`, `mongodb`, `redis`, `graphql` | That database, the shared cache, the GraphQL endpoint |
| `mcp` | The MCP server for Claude Code, Codex and others |
| `ai`, `server`, `all` | The three providers, the databases, cache and GraphQL, everything |

The dashboard's web page has to be built once in a checkout, with Node.js 22.12 or newer:

```bash
cd dashboard/frontend
npm ci
npm run build
```

## Quick start

Save this as `my_app.py`:

```python
import asyncio

from autopromptix import ask_llm, autopromptix, use_prompt


@autopromptix.test(
    test_cases=[
        ("I love this phone", "positive"),
        ("It broke after two days", "negative"),
    ],
    target_score=0.9,
)
def classify_review(review: str) -> str:
    prompt = use_prompt("Classify the review as positive or negative.")
    return asyncio.run(ask_llm(prompt, review))
```

`use_prompt()` returns your text in normal use. During a test run it returns the prompt being
tried, which is how AutoPromptix can test prompts without editing your code.

Put `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` into a file named `.env`. Without a key a
mock model answers: fine for trying things out, but its answers ignore the prompt, so the scores
mean nothing. Then:

```bash
autopromptix test my_app.py             # test; exit code 1 when a function misses its target
autopromptix test my_app.py --improve   # also look for a better prompt
autopromptix serve --load my_app.py     # dashboard on http://127.0.0.1:8001, API on port 8000
```

[Getting started](docs/GETTING_STARTED.md) goes through this step by step and works without a key.

## Documentation

### Guides

- [Getting started](docs/GETTING_STARTED.md)
- [Writing tests](docs/WRITING_TESTS.md)
- [Test data pools](docs/TEST_DATA.md)
- [Scoring](docs/SCORING.md)
- [Reading a run report](docs/RUN_REPORTS.md)
- [Analysis and monitoring](docs/MONITORING.md)
- [Improving prompts](docs/IMPROVING_PROMPTS.md)
- [Claude Code and Codex](docs/CODING_AGENTS.md)
- [Token usage, cost and budgets](docs/USAGE_AND_BUDGETS.md)
- [Tests in CI](docs/CI.md), [Jenkins](integrations/jenkins/README.md)
- [Working as a team](docs/TEAMS.md)
- [Writing a plugin](docs/PLUGINS.md)
- [Deployment and Docker](docs/DEPLOYMENT.md), [Kubernetes](deploy/kubernetes/README.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)

### Reference

- [Command line](docs/CLI.md)
- [Configuration](docs/CONFIGURATION.md)
- [Python](docs/PYTHON.md)
- [HTTP API](docs/API.md)
- [Examples](examples/README.md)

### Project

- [Changelog](CHANGELOG.md)
- [Upgrading from 1.0](MIGRATION_GUIDE.md)
- [Contributing](CONTRIBUTING.md)
- [Dashboard development](dashboard/README.md)

## Configuration

Everything is set with environment variables or in `.env`, and everything is optional. See
[Configuration](docs/CONFIGURATION.md). Two things to know from the start:

- **Without users there is no login**, and by default only your own computer can connect. Read
  [Deployment](docs/DEPLOYMENT.md) before other computers can reach the server.
- Calls to decorated functions are logged with their arguments and results in the database. Do
  not decorate functions that handle secrets.

## Plugins

Scorers, LLM providers, databases and report formats can be added by name, see
[Writing a plugin](docs/PLUGINS.md).

## License

Apache License 2.0, see [LICENSE](LICENSE).
