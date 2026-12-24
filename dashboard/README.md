# AutoPromptix Dashboard

The web page of AutoPromptix: React 18, TypeScript, Material UI and Vite. The server is part of the
Python package (`autopromptix/api/server.py`).

| Page | What it does |
|---|---|
| Dashboard | Totals and recent test runs |
| Functions | Run a test, look for a better prompt, see the score over time and every past run |
| Test Pools | Create, extend and delete test data pools |
| Optimize | Turn a request into a better prompt, with live progress |
| Insights | What stands out, scores per day, download a report |
| Team | Users and roles, and who did what |
| Settings | Password, API tokens, webhooks |

A function's page also has its prompt history, and comments on each run. If the server has users, the
login comes first, and buttons that your role may not use are hidden.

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

The endpoints are described in [docs/API.md](../docs/API.md), and their types in
`frontend/src/services/api.ts`.
