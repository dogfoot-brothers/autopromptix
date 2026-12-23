# Technology Context: AutoPromptix

## 🛠️ Core Technology Stack

- **Python 3.11+**, with the dependencies listed in `setup.py`
- **Flask** and **Flask-SocketIO** in threading mode, with `simple-websocket`
- **OpenAI**, **Anthropic** and **Gemini** SDKs and **LangChain**, all optional
- **RapidFuzz** for ROUGE-L
- **SQLite** for results, or **PostgreSQL** or **MongoDB**; JSON files for test data pools
- **Redis** as an optional cache of LLM replies, **graphql-core** for the GraphQL endpoint
- **React 18**, TypeScript, Material UI and **Vite** for the dashboard
- **pytest**, **flake8**, **Vitest** and **ESLint**

## 📁 Project Structure

See [CONTRIBUTING.md](../CONTRIBUTING.md#project-structure).

## 🔧 Configuration Management

Environment variables or `.env`; [docs/CONFIGURATION.md](../docs/CONFIGURATION.md) lists them. The code reads
them in `autopromptix/config.py`.

## 📊 Data Management

### Storage Locations
- **Database**: `autopromptix_data/autopromptix.db`, including improvements and the knowledge base
- **Chat History**: `autopromptix_data/chat_history/`, JSON
- **Test Data Pools**: `test_data_pools/`, JSON

## 🔒 Security Considerations

### API Security
- **Login**: off until the first user exists, so the server listens on `127.0.0.1` by default.
  `AUTOPROMPTIX_AUTH=required` refuses everybody until then
- **Roles**: every endpoint needs `viewer` to read and `member` to change, unless `@needs` says otherwise
- **Secrets**: passwords are stored as salted hashes, sessions and API tokens as SHA-256. Webhook
  secrets are stored readable, since they sign requests
- **Host names**: `localhost`, IP addresses and `AUTOPROMPTIX_ALLOWED_HOSTS`
- **CORS**: only the dashboard's own address and `AUTOPROMPTIX_CORS_ORIGINS`
- **Error Handling**: no internal details in error responses
- **Rate Limiting**: only for logins

### Data Privacy
- **Storage**: all data stays in your own database. Prompts, test inputs and outputs go to the configured
  LLM when it improves prompts or grades outputs
- **API Keys**: environment variables only
- **Call Log**: the database holds the arguments and results of every decorated function's calls

## 🔄 Development Workflow

See [CONTRIBUTING.md](../CONTRIBUTING.md#development-setup) and [docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md).

## 🔮 Technology Roadmap

PostgreSQL, Redis, Kubernetes, time-series analytics, GraphQL and automated improvement patterns
exist; [progress.md](progress.md) says where, and what is still open.

**Microservices** were planned and are deliberately not built. The parts are separate modules with
one direction of dependencies (`api` uses `core`), and the API and the dashboard can run as separate
processes (`serve --mode api`, `--mode dashboard`). More services would add operation work without
solving a problem this tool has.
