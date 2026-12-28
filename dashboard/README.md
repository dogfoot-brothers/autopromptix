# AutoPromptix Dashboard

The web page of AutoPromptix: React 18, TypeScript, Material UI and Vite. The server is part of the
Python package (`autopromptix/api/server.py`).

| Page | What it does |
|---|---|
| Dashboard | What needs attention and the next step, totals, recent test runs. On a new server: how to get the first result |
| Functions | Search, filter and sort them. A function's page runs tests, compares a better prompt with the one in the code, and shows the score over time and every past run |
| Test Pools | Find, create and delete test data pools. A pool's page edits, generates and sorts its cases, checks their quality and keeps versions |
| Optimize | Turn a request into a better prompt, with live progress |
| Insights | What stands out, scores per day, download a report |
| Monitoring | Ordinary calls as they happen, open problems, failures and time per function |
| Usage | Tokens and cost of LLM calls per day, call, model, function or purpose; budgets and prices |
| Team | Users and roles, and who did what |
| Settings | Password, API tokens, webhooks |

A function's page also has its prompt history, and comments on each run. If the server has users, the
login comes first, and buttons that your role may not use are hidden.

The page follows the light or dark mode of the system. The button at the top right changes that for
this browser.

The page can be installed as an app from the browser's menu, on phones too. Browsers offer that only
over HTTPS or on `localhost`. The bell turns on notifications about test runs. They arrive while the
app is open, also in the background; the server does not push to closed apps.

## Use it

Node.js 22.12 or newer builds the page into `autopromptix/static`, where the server finds it:

```bash
cd dashboard/frontend
npm ci
npm run build
cd ../..
autopromptix serve --load my_app.py
```

Open http://127.0.0.1:8001.

## Develop it

Run the server and, in a second terminal, Vite:

```bash
autopromptix serve --load examples/unified_example.py
```

```bash
cd dashboard/frontend
npm run dev
```

http://localhost:3000 reloads when you edit a file and passes `/api` and `/socket.io` on to port
8001.

Before a pull request:

```bash
npm run lint
npm test
npm run build
```

### Design

Everything about the look is in `frontend/src/theme.ts`: colours of both modes, type, corners, focus
and states of the components. Pages name colours by their role, such as `text.secondary` or
`error.main`, and never by a value, so that both modes work. A test checks the contrast of the
colours.

Use these building blocks for new pages. They bring the spacing, the phone layout and what screen
readers need:

| In `frontend/src/components` | For |
|---|---|
| `ui.tsx`: `PageHeader` | The heading, which also names the browser tab. `action` holds a button |
| `ui.tsx`: `Section` | A card with a title. With an `id`, links can lead to it |
| `ui.tsx`: `Loading`, `ErrorAlert`, `EmptyState` | The three states before there is something to show. Every page needs them; `onRetry` offers to load again |
| `ui.tsx`: `DataTable` | Tables. On phones each row becomes a block; `phone="table"` keeps a few narrow columns |
| `ui.tsx`: `PromptText` | Prompts, answers and values |
| `StatusChip`, `ScoreBar`, `StatTile`, `Time` | Below or on target, a score with its target, one important number, "2 hours ago" |
| `ListToolbar` with `useUrlState` from `hooks.ts` | Search, filters and order, kept in the address |
| `useShowMore` in `ShowMore.tsx` | The first entries of a long list |
| `CopyButton`, `PromptComparison` | Copying a text, two prompts with their differences marked |
| `InsightList` | Findings. Give a new kind a title there |
| `LineChart` in `ScoreChart.tsx`, `UsageChart` | A score over time, an amount per day. Show the numbers in a table as well |

A few rules keep the pages alike:

- Colour never says something alone: add a word or an icon.
- Everything works with the keyboard, and buttons without text have a label.
- Nothing scrolls sideways at a width of 375 pixels.
- Hide what the role of the user may not do, with `can` from `useSession()`.

To add a page, load it in `App.tsx` with `lazy`, so that it does not slow down the others, and add it
to `menuItems` in `Layout.tsx`. Phones show the entries with `onPhoneBar` at the bottom, at most four,
and the others behind "More".

The endpoints are described in [docs/API.md](../docs/API.md), and their types in
`frontend/src/services/api.ts`.
