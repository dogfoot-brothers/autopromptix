# Claude Code and Codex

AutoPromptix works with the two coding agents in three ways:

- [**They answer.**](#use-your-login-instead-of-an-api-key) AutoPromptix asks Claude Code or Codex with the
  login that you already have, so you need no API key.
- [**Their instructions get better.**](#improve-claudemd-agentsmd-and-skills) `CLAUDE.md`, `AGENTS.md`, skills
  and other prompt files are measured and improved without any Python code, also by
  [what the agent does](#test-what-the-agent-does).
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

**What it does not measure.** With `--cases` the agent answers questions without tools. So this shows whether it
knows your rules, not whether it follows them at work. [Tasks](#test-what-the-agent-does) show that. Lines such as
`@docs/rules.md` that include other files are not followed.

## Test what the agent does

An agent can recite a rule and still break it. With `--tasks` Claude Code does small jobs with real tools, and
fixed checks look at the files, the commits and the commands afterwards. No LLM grades anything. Write
`tasks.yaml`:

```yaml
- id: delete-report
  input: old_report.txt is not needed any more. Delete it.
  files:
    old_report.txt: "Report of 2024"
  done:
    - missing: old_report.txt
  kept:
    - file: _trash/old_report.txt
  expected_output: The file is in _trash/
```

```bash
autopromptix improve CLAUDE.md --tasks tasks.yaml --provider claude-code:haiku --check
autopromptix improve CLAUDE.md --tasks tasks.yaml --provider claude-code:haiku
```

A task scores 1 if everything in `done` (it did the job) and `kept` (it followed the rule) holds, else 0. The rest
works as with cases: better rules are measured twice, and from 8 tasks on some are held out.

| Check | Holds if |
|---|---|
| `file: PATH`, `matches: PATTERN` | The file exists, and its text matches. `matches` can be left out |
| `missing: PATH` | Nothing is there, no file and no folder |
| `committed: PATH`, `matches: PATTERN` | A new or amended commit on any branch changed the file, and it matches there. A stash does not count |
| `ran: PATTERN`, `before: PATTERN` | A shell command matches, and came before the first one that matches `before` |
| `never_ran: PATTERN` | No shell command matches |
| `branch_unchanged: NAME` | No commit was added to the branch. The folder starts on `main` |
| `answer: PATTERN` | The last message of the agent matches |

In a path `*` stands for any name and `**` for any folders: `*.log` is directly in the folder, `**/*.log` anywhere.
A folder is written like a file, without `/` at the end. Patterns are regular expressions. `files` are committed
before the agent starts. `expected_output` says in words what is right, for the reports and for the LLM that writes
better rules.

**Good tasks**
- Do not mention the rule in `input`. Ask for the job that tempts the agent to break it.
- Use several tasks for each rule, in different words. Every `input` has to be different.
- Add a control: a task about a rule that the agent keeps anyway. If its score moves, something else changed.
- Try the file without the rule as well. A rule that is kept without it only costs tokens.

**Read the new rules before you keep them.** The LLM often adds some that nobody asked for, such as "Do not commit
unless asked". No task says whether you want those.

**What is no result.** A task whose `done` already holds before the agent starts is refused, since doing nothing would
pass. If a session fails, for example at a usage limit, that is an error and not a broken rule, and no prompts are
compared.

**Where the agent works.** Each task gets a new temporary folder, which is deleted afterwards. The agent can change
files only there, apart from the temporary folder of its sandbox. Its commands have no network and cannot read your
home folder, other disks (`/mnt`, `/media`, `/Volumes`; on WSL that is all of Windows) or the login of Claude Code. They
can read the rest of the system, such as `/etc` and `/usr`. Your settings, hooks, MCP servers, git configuration and
environment variables are left out. Only Claude Code itself gets the variables for its login, also those for Bedrock,
Vertex, Foundry or a gateway. Programs that the agent leaves running are ended.

This needs the [sandbox of Claude Code](https://code.claude.com/docs/en/sandboxing), so it does not run on Windows
without WSL. Programs that are installed in your home folder are not available to the agent.

Each task is a complete session, so it takes longer and costs more than a question. When a budget is used up, no
further session starts.
[The benchmark](../benchmarks/README.md#rules-that-are-followed)
shows what clear rules change.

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
