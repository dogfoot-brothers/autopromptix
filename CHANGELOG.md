# Changelog

All notable changes to AutoPromptix are documented in this file.

## [1.1.0] - Unreleased

Makes the features announced for 1.0 work. See the [upgrade guide](MIGRATION_GUIDE.md) for the
incompatible changes.

### Added
- Test and improve loop that measures every new prompt against the unchanged function and keeps
  only those that score better
- `use_prompt()` and `use_param()`, so that a test run can replace prompts and parameters
- `test_cases`, `scorer` (a function or an LLM judge) and the documented `@autopromptix.test`
- `autopromptix` command: `serve`, `test` (with exit codes for CI) and `optimize`
- Endpoints to run tests and improvements, for results, runs and analytics, and for adding cases
- Dashboard: run tests, score history, past runs, live prompt optimization, readable errors
- Refinement of the best prompt by the LLM in the prompt optimizer
- Prompt history for every function: compare versions, save your own and test them
- Reports as HTML, Markdown, CSV, JSON and JUnit; score timeline and insights into regressions,
  unstable cases and what tends to help
- Login with roles, API tokens, comments on runs and an activity log. Off until the first user exists
- PostgreSQL and MongoDB as databases, an optional cache of LLM replies in memory or Redis
- Gemini and LangChain chat models as providers
- Plugins for scorers, providers, databases and report formats
- Test cases from files and functions, `concurrency`, optimization of several prompts at once
- Test data pools: edit cases, versions, import and export, templates, quality check for CI, and
  priorities. Cases proposed by an LLM enter a pool only when somebody accepts them
- Priorities proposed from recorded runs (`autopromptix pool prioritize`), and an LLM that looks for wrong
  expected outputs (`autopromptix pool check --ask-llm`)
- Test cases from recorded calls, with errors and unusual inputs first: `autopromptix pool from-calls`
- One report for a period, without inputs, outputs or prompts: scores, changed prompts, failures, calls and cost
  (`autopromptix report --days 30`)
- Webhooks, batch requests, a read-only GraphQL endpoint, an OpenAPI description, API versions
- GitHub Action, Jenkins step, Kubernetes manifests, Compose file for teams
- The dashboard can be installed as an app, works on phones and shows notifications
- Dashboard design: what needs attention first, light and dark mode, search, filters and sorting, a
  comparison of the better prompt with the one in the code, a menu bar for phones, faster start
- Token usage and cost by day, call, model, function and purpose, budgets with alerts, and suggestions for
  cheaper and faster versions
- Suggestions from ordinary calls and comparisons: repeated inputs, long prompts without prompt cache, time lost
  outside the LLM, requests one after the other, and models that do as well for less
- Scorers by name: `exact`, `contains` and `json`. `autopromptix improve` chooses one that fits the expected
  outputs
- [Benchmarks](benchmarks/README.md): how often the search adopts a prompt that is no better, what a better
  prompt gains on new cases, and whether a coding agent follows better rules
- Claude Code and Codex as providers, with their login instead of an API key
- `autopromptix improve`: measure and improve prompts in text files, such as `CLAUDE.md`, `AGENTS.md` and skills
- `autopromptix improve --tasks`: Claude Code does jobs in practice folders, and fixed checks show whether it
  followed `CLAUDE.md` ([docs/CODING_AGENTS.md](docs/CODING_AGENTS.md#test-what-the-agent-does))
- An MCP server and a skill, so that coding agents can use AutoPromptix ([docs/CODING_AGENTS.md](docs/CODING_AGENTS.md))
- A model can be chosen wherever a provider is named: `openai:gpt-4o`
- Held-out cases: the LLM that writes prompts does not see half of the cases, and a prompt that is not clearly
  better on them too is not adopted. `holdout` and `--holdout` change the share
- Rating of how far a score can be trusted, `repeat` for test cases, a diagnosis for each failed case,
  failure patterns, comparison of prompts and models per scenario, suggestions to tidy up a prompt,
  and monitoring of ordinary calls with alerts, also for a jump in their tokens and for budgets of
  their own that only warn ([docs/MONITORING.md](docs/MONITORING.md))
- Configuration through environment variables, `.env.example`
- Releases on PyPI, with the built dashboard in the package
- Python and frontend tests, API reference, deployment guide
- A guided start, guides for the usual tasks, a Python reference made from the docstrings, more
  examples and a troubleshooting page. Tests keep them in line with the code

### Fixed
- The package could not be imported after installation; `run.py` and the dashboard server did not start
- Functions that raised an error were scored as successful
- Equal outputs scored only 0.8, and ROUGE was always 0 for Korean text
- The improver replaced prompts with unrelated ones
- Creating test pools over the API, and the Anthropic provider, always failed
- The server did not run on Python 3.12
- Creating the SQLite database took so long on a slow disk that the first live connection failed
- The Docker image lacked the package and the dashboard, and the API port was not published
- CI referred to missing tests, scripts and files
- Methods of the same name in two classes were mixed up
- The command line stopped with an error when a run improved only a parameter
- Decorators: `@autopromptix.test` without parentheses, methods, class and static methods,
  `functools.partial` and callable objects failed; streaming functions ignored the decorator's
  settings and were logged before they had run; `@autopromptix` ignored misspelled settings and
  `config_file`, and its defaults replaced values of another decorator; a decorator between two of
  ours was left out of tests

### Security
- The server listens on `127.0.0.1` by default, and foreign websites can no longer call it, not even
  through DNS rebinding (`AUTOPROMPTIX_ALLOWED_HOSTS`)
- Pool and chat session names can no longer point outside their folder
- Dependencies with known vulnerabilities were updated

### Removed
- `dashboard/backend`, replaced by `autopromptix.api`
- `eventlet` and `rouge-score`

## [1.0.0] - 2024

### 🎉 Major Release - AI-Powered Prompt Optimization

This release transforms AutoPromptix into a comprehensive AI-powered prompt optimization platform, combining the original decorator-based testing framework with advanced optimization capabilities.

### ✨ New Features

#### AI-Powered Optimization
- **Smart Mutation Generation**: AI analyzes user input and generates targeted prompt variations
- **Multi-Metric Evaluation**: Comprehensive scoring using:
  - Cosine similarity for semantic matching
  - ROUGE-L for sequence alignment
  - Keyword coverage analysis
  - Structure quality assessment
  - Custom criteria evaluation
- **Customizable Evaluation Weights**: Fine-tune how prompts are scored
- **Exclude Keywords**: Prevent specific words from appearing in outputs
- **Custom Requirements**: Add specific instructions for optimization

#### Real-time Streaming
- **WebSocket Support**: Live optimization progress via SocketIO
- **Streaming Updates**: Real-time feedback on:
  - Analysis progress
  - Mutation generation
  - Evaluation scores
  - Final results
- **Session Management**: Handle multiple concurrent optimizations

#### LLM Integration
- **Multi-Provider Support**:
  - OpenAI (GPT models)
  - Anthropic (Claude models)
  - Mock provider for testing
- **Async Operations**: Efficient handling of LLM calls
- **Environment Configuration**: Simple `.env` setup

#### Enhanced API
- **Unified Design**: Single API combining all features
- **REST Endpoints**: Full REST API for all operations
- **WebSocket Events**: Real-time bidirectional communication
- **Better Error Handling**: Detailed error messages and validation

### 📊 API Endpoints

#### New Optimization Endpoints
- `POST /api/prompt-optimization/optimize` - AI-powered prompt optimization
- `GET /api/prompt-optimization/examples` - Example optimization scenarios
- `GET /api/prompt-optimization/status` - System status check

#### WebSocket Events
- `start_optimization` - Begin streaming optimization
- `stop_optimization` - Cancel current optimization
- `optimization_update` - Receive progress updates
- `optimization_complete` - Optimization finished

### 🔧 Technical Improvements

- **Async Architecture**: Better performance with async/await
- **Modular Design**: Clean separation of concerns
- **Extensible Scoring**: Easy to add new evaluation metrics
- **Flexible Configuration**: Customizable weights and parameters
- **Type Hints**: Improved code clarity and IDE support

### 📦 Dependencies

#### New Dependencies
- `flask-socketio` - WebSocket support for Flask
- `python-socketio` - SocketIO client/server
- `rapidfuzz` - Fast string matching
- `rouge-score` - ROUGE metric calculation

### 🐛 Bug Fixes
- Improved error handling in decorator system
- Better Unicode support for international text
- Fixed memory leaks in long-running sessions
- Enhanced stability for concurrent requests

### 📚 Documentation
- Comprehensive README with examples
- Feature guide for new capabilities
- API documentation for all endpoints
- Example code demonstrating usage

### 🔄 Migration
- No breaking changes to existing decorator API
- Original functionality fully preserved
- New features are opt-in
- Smooth upgrade path

## [0.1.0] - Previous Version

### Initial Features
- Decorator-based prompt testing
- Test data pool management
- Basic prompt improvement
- Flask REST API
- Web dashboard

---

For more details, see the [README](README.md) and [upgrade guide](MIGRATION_GUIDE.md).
