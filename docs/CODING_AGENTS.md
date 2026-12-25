# Claude Code and Codex

AutoPromptix works with the two coding agents in three ways:

- [**They answer.**](#use-your-login-instead-of-an-api-key) AutoPromptix asks Claude Code or Codex with the
  login that you already have, so you need no API key.
- [**Their instructions get better.**](#improve-claudemd-agentsmd-and-skills) `CLAUDE.md`, `AGENTS.md`, skills
  and other prompt files are measured and improved without any Python code.
- [**They use AutoPromptix.**](#let-the-agent-do-it) As an MCP server or a skill, so that you can write
  "improve the prompt in triage.md" in the agent.

## Use your login instead of an API key

Install [Claude Code](https://code.claude.com/docs) or Codex and sign in once, with `claude auth login` or
`codex login`. Then choose it as the provider:

```bash
AUTOPROMPTIX_PROVIDER=claude-code autopromptix test my_app.py --improve
AUTOPROMPTIX_PROVIDER=codex autopromptix test my_app.py --improve
```

`ask_llm()` in your functions then asks the agent as well. A model is written after a colon, as in
`claude-code:haiku` or `codex:MODEL`. That works everywhere a provider is named, also for `openai`,
`anthropic` and `gemini`.

Each request starts the command `claude` or `codex` in a new, empty folder. Your prompt replaces the one of the
agent. Tools, your settings, hooks, skills and MCP servers are off, and no session is saved. This means:

- **It counts against your plan**, or your API account if the command uses one. AutoPromptix records the
  tokens, but knows a price only [if you set one](USAGE_AND_BUDGETS.md).
- **It is slower than an API**, by about a second or more for each request. `--concurrency 4` helps.
- `temperature`, `top_p`, `top_k` and `max_tokens` cannot be set.
- Codex adds some instructions of its own, and those in your personal `~/.codex/AGENTS.md`.

For an application with users, or many requests, use an API key.

## Improve CLAUDE.md, AGENTS.md and skills

Write down what the agent should answer, for example in `claude_cases.yaml`:

```yaml
- input: Which command runs the tests?
  expected_output: make check
- input: May I push to main?
  expected_output: No. Open a pull request into dev.
```

Measure the file, then look for a better version:

```bash
autopromptix improve CLAUDE.md --cases claude_cases.yaml --provider claude-code --check
autopromptix improve CLAUDE.md --cases claude_cases.yaml --provider claude-code
```

The second command prints the difference and leaves the file alone. With `--write` it changes the file, unless
you edited it in the meantime. [All options](CLI.md#autopromptix-improve).

- `CLAUDE.md`, `CLAUDE.local.md` and `AGENTS.md` are given to the agent as its real instruction file, next to
  its own prompt. Any other file, and any other provider, gets the text as the system prompt.
- The front matter of skills, commands and agents stays as it is. Only the text below it is improved.
- If at least half of the expected answers are free text, an LLM grades the meaning. Short ones are compared
  [by their words](SCORING.md). Agents like to explain, so `--scorer contains` often fits short answers better.
- `--provider claude-code:haiku --writer claude-code:opus` tests with one model and writes with another.

**Read the difference before you keep it.** The score only knows your cases. The LLM is told to keep all other
rules, but if it drops one that no case covers, no score shows that.

**What it does not measure.** The agent answers questions without tools. So this shows whether it knows and
follows your rules in an answer, not whether it edits a project well. Lines such as `@docs/rules.md` that
include other files are not followed.

## Let the agent do it

### MCP server

Install the extra `mcp`, then add the server in the folder of your project:

```bash
claude mcp add autopromptix -- autopromptix mcp
codex mcp add autopromptix -- autopromptix mcp
```

The server needs a few seconds to start. Codex gives a tool 60 seconds, which is too short for a run. Add this to `~/.codex/config.toml`:

```toml
[mcp_servers.autopromptix]
command = "autopromptix"
args = ["mcp"]
tool_timeout_sec = 1800
```

| Tool | What it does |
|---|---|
| `measure_prompt` | Measures a prompt file, and other versions that the agent wrote |
| `improve_prompt` | Lets an LLM write better versions and measures them |
| `list_functions`, `test_function` | The same for functions with `@autopromptix.test`. Name their files: `autopromptix mcp my_app.py` |

The tools never change a file, and read only those in the folder where the server was started. The agent proposes
the change, and you see it like any other edit. The agent does not learn which cases were
[held out](IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see). The server uses the
[configured provider](CONFIGURATION.md), or the one that the agent names. Other MCP clients can use it as well.

### Skill

The skill [improve-prompt](../integrations/skills/improve-prompt/SKILL.md) tells the agent how to go about it, with
the MCP server or the command. Copy its folder into your project:

| Agent | Folder |
|---|---|
| Claude Code | `.claude/skills/improve-prompt/` |
| Codex | `.agents/skills/improve-prompt/` |
