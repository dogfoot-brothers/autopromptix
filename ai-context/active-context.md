# Active Context: Current Work Focus

Last updated: December 2026

## Current state
Version 1.1.0 is complete and not released yet. It makes the features announced for 1.0 work and
adds those of the roadmap; [CHANGELOG.md](../CHANGELOG.md) lists what changed.

## Decisions to keep
- `v0` in a test run is always the unchanged function. Every other version is compared with it on
  the same cases, and only a better score is adopted.
- AutoPromptix never edits user code. It can try other prompts only through `use_prompt()`,
  `use_param()` or function arguments.
- A result from the mock provider is always labelled as such, because it ignores the prompt.
- Login is off until the first user exists, so that a single user needs no account. The server
  therefore listens on `127.0.0.1` and refuses foreign origins by default.
- One server is one workspace. Separate teams use separate databases.
- Everything beyond the core (databases, cache, GraphQL, providers) is an optional extra. Its import
  happens on first use and names the missing package.
- All Python code is in the `autopromptix` package. The built dashboard goes into
  `autopromptix/static` and is not in Git.

## Not verified yet
- Runs against the real OpenAI, Anthropic and Gemini APIs. The tests use a local HTTP stand-in.
- The CI jobs `databases` (MongoDB), `action`, `docker` (team file) and `kubernetes` have not run yet.
- The Jenkins step. No test runs it in a real Jenkins.

## Next
See what is still open in [progress.md](progress.md).
