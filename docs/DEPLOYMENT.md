# Deployment

## Read this first: turn the login on

Until you add a user there is no login. Everyone who can reach the server can then read all stored
inputs and outputs, run the loaded functions, change the test data pools, and spend your LLM budget.
By default it therefore listens only on `127.0.0.1`.

Before other computers can reach it:

1. Set `AUTOPROMPTIX_AUTH=required`. The server then refuses everybody until the first user exists.
2. Add yourself: `autopromptix user add NAME --role admin`, with the same settings as the server.
3. Put a reverse proxy with TLS in front. Without TLS, passwords and tokens travel readable.

Prefer a private address all the same. A member can run every loaded function with any input.

A session ends after 30 days, after logging out, or when the password changes. After ten failed logins, a
name is blocked for 15 minutes from that address. If you lose the password:
`autopromptix user password NAME`.

## Docker

```bash
cp .env.example .env    # add your API key
docker compose -f docker/docker-compose.yml up --build --detach
```

Dashboard: http://127.0.0.1:8001, API: http://127.0.0.1:8000. Both ports are published on this
computer only.

The database and the pools are in the volume `autopromptix_data`, mounted at `/data`.

For a team, a second file adds PostgreSQL, a Redis cache of LLM replies, and login from the start.
Set `POSTGRES_PASSWORD` in `.env` first, with letters and digits only:

```bash
docker compose -f docker/docker-compose.yml -f docker/docker-compose.team.yml up --build --detach
docker compose -f docker/docker-compose.yml -f docker/docker-compose.team.yml \
  exec autopromptix autopromptix user add NAME --role admin
```

To test your own functions, mount the file and load it:

```bash
docker build -f docker/Dockerfile -t autopromptix .
docker run --rm --env-file .env -p 127.0.0.1:8001:8001 \
  -v autopromptix_data:/data -v "$PWD/my_app.py:/data/my_app.py:ro" \
  autopromptix serve --load my_app.py
```

If your functions need other packages, build on the image:

```dockerfile
FROM autopromptix
USER root
RUN pip install --no-cache-dir pandas
USER autopromptix
```

The image's health check asks port 8001. Override it if you run `serve --mode api` or change the
port.

## Kubernetes

See [deploy/kubernetes](../deploy/kubernetes/README.md).

## Without Docker

```bash
npm --prefix dashboard/frontend ci
npm --prefix dashboard/frontend run build
pip install ".[ai]"          # plus postgres, mongodb, redis, graphql as needed
autopromptix serve --load my_app.py
```

Build the web page before `pip install`: it becomes part of the package. The server reads `.env`
and creates its data folders in the directory it is started from.

A systemd unit:

```ini
[Unit]
Description=AutoPromptix
After=network.target

[Service]
User=autopromptix
WorkingDirectory=/srv/autopromptix
ExecStart=/srv/autopromptix/venv/bin/autopromptix serve --load my_app.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

## Behind nginx

Only the dashboard port is needed; it includes the API. Socket.IO needs the upgrade headers, and
long test runs need a long timeout.

```nginx
server {
    listen 443 ssl;
    server_name autopromptix.example.com;
    # ssl_certificate ...

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        # Socket.IO compares this with the page's address.
        proxy_set_header Host $http_host;
        # Marks the session cookie as secure.
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 900s;
    }
}
```

Set `AUTOPROMPTIX_ALLOWED_HOSTS=autopromptix.example.com`, or the server refuses requests for that
name. The same goes for any other name under which it is reached, such as a Docker service name. This
keeps websites from posing as your server by pointing their own name at it (DNS rebinding).

If a website on another address calls the API, add it to `AUTOPROMPTIX_CORS_ORIGINS`.

Failed logins are counted per address, and behind a proxy all of them come from the proxy's. Ten
wrong passwords for a name therefore block that name for everybody for 15 minutes.

## Databases

| `AUTOPROMPTIX_DATABASE_URL` | Extra | Use it |
|---|---|---|
| not set: SQLite in `AUTOPROMPTIX_STORAGE_DIR` | none | For one computer |
| `postgresql://user:password@host/name` | `postgres` | When several computers, such as CI and a server, record into one database |
| `mongodb://host/name` | `mongodb` | The same, if you already run MongoDB |

Tables are created on first use. Test data pools stay files in `AUTOPROMPTIX_POOLS_DIR`. There is no
command that moves data from one database to another.

## Limits

- **One process.** The server is threaded, based on Werkzeug, and meant for a team's internal use.
  Running optimizations live in memory, so do not start several copies behind a load balancer.
- **SQLite.** With SQLite, keep the storage folder on a local disk, not on a network share.

## Backup and cleanup

Back up the storage folder and the pools folder, and PostgreSQL or MongoDB with their own tools. To
copy a SQLite database while the server runs:

```bash
sqlite3 autopromptix_data/autopromptix.db ".backup backup.db"
```

Every call of a decorated function is logged, so the database grows. Delete calls, results and runs
older than 90 days with:

```bash
python -c "from autopromptix.core import storage; storage.cleanup_old_data(90)"
```

## Monitoring

`GET /health` answers 200 while the server runs. Errors go to standard error.

To watch the quality of your functions, run `autopromptix test my_app.py` on a schedule with the
same storage folder. Each run appears in the dashboard's score chart, and the exit code tells your
scheduler when a function falls below its target. A webhook can tell a chat or an alarm system.

## Upgrading

Stop the server, back up the storage folder, install the new version, and start it again. Older
databases are extended automatically on first use.
