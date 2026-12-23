# Working as a team

Alone, you need no server: everything is in a folder on your computer. As a team, share three things:
the test cases, the results, and the decision which prompt is used.

## Who keeps what where

| What | Where | Why |
|---|---|---|
| Functions and their prompts | Git | The prompt in the code is the one that counts. AutoPromptix never changes it |
| Test cases, `test_data_pools/` | Git | Everybody and CI test with the same cases, and changes are reviewed |
| Runs, scores, prompt history, comments | One database for all | To compare and discuss |
| API keys | `.env` or the secrets of your CI | Never in Git |

Pools that people edit in the dashboard of a server change in that server's folder, not in Git. Decide on
one of the two places for each pool.

## One server for everybody

[Deployment](DEPLOYMENT.md) describes how to set it up, with Docker or without. **Read its first section
before other computers can reach the server.**

One server is one workspace: everybody sees all of its functions. Teams that must not see each
other's data need servers with separate databases.

### Login and roles

Login is off until you add the first user, on the computer where the server runs:

```bash
autopromptix user add ann --role admin        # asks for a password
autopromptix user add ben --role member
autopromptix user token ann --name ci         # prints a token for scripts
```

| Role | May |
|---|---|
| `viewer` | See everything, download reports |
| `member` | Also run tests, optimize, save prompts, edit pools, comment |
| `admin` | Also manage users and webhooks |

A script sends its token with each request, see the [API](API.md#login).

### Webhooks and notifications

**Webhooks** tell other systems when a function passes or misses its target, a better prompt is
found, or somebody comments. Add them under Settings in the dashboard. The [API](API.md#webhooks) describes
what they send.

**Notifications** of the same events appear on your device while the dashboard is open, also in the
background. Use the bell in the top bar.

## From an idea to a new prompt

One way to work:

1. Somebody notices a bad answer in real use and adds it as a test case with the answer that would
   have been right. The function now fails its test, or at least scores lower.
2. Somebody looks for a better prompt, with `--improve` or by hand. A prompt of your own can be saved on
   the function's page and tested there against the one in the code.
3. The others look at the run and comment on it. Do the outputs really read better?
4. The prompt goes into the code with a pull request, and [CI](CI.md) tests it. The reviewer sees the new
   prompt, the new test cases and the report.

## When several computers write into one database

Set the same `AUTOPROMPTIX_DATABASE_URL` for the server, for CI and for everybody who should record
results. Function names have to be the same everywhere: `my_app.classify_review` comes from the file name
and the function name, so do not rename the file for CI.

If you only try something out, leave the variable unset. Your runs then stay in your own folder and do
not disturb the shared history.
