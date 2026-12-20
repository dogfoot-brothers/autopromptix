# Active Context: Current Work Focus

Last updated: December 2026

## Current state
Version 1.1.0 is complete in the working tree and not released yet. It makes the features announced
for 1.0 work; [CHANGELOG.md](../CHANGELOG.md) lists what changed.

## Decisions to keep
- `v0` in a test run is always the unchanged function. Every other version is compared with it on
  the same cases, and only a better score is adopted.
- AutoPromptix never edits user code. It can try other prompts only through `use_prompt()`,
  `use_param()` or function arguments.
- A result from the mock provider is always labelled as such, because it ignores the prompt.
- There is no login, so the server listens on `127.0.0.1` and refuses foreign origins by default.
- All Python code is in the `autopromptix` package. The built dashboard goes into
  `autopromptix/static` and is not in Git.

## Not verified yet
- Runs against the real OpenAI and Anthropic APIs. The tests use a local HTTP stand-in.
- The Docker image. The `docker` job in CI builds and starts it.

## Next
See the roadmap in [progress.md](progress.md).
