# Technology Context: AutoPromptix

## 🛠️ Core Technology Stack

- **Python 3.11+**, with the dependencies listed in `setup.py`
- **Flask** and **Flask-SocketIO** in threading mode, with `simple-websocket`
- **OpenAI** and **Anthropic** SDKs, both optional
- **RapidFuzz** for ROUGE-L
- **SQLite** for results, JSON files for test data pools
- **React 18**, TypeScript, Material UI and **Vite** for the dashboard
- **pytest**, **flake8**, **Vitest** and **ESLint**

## 📁 Project Structure

See [CONTRIBUTING.md](../CONTRIBUTING.md#project-structure).

## 🔧 Configuration Management

Environment variables or `.env`; the [README](../README.md#configuration) lists them. The code reads
them in `autopromptix/config.py`.

## 📊 Data Management

### Storage Locations
- **Database**: `autopromptix_data/autopromptix.db`, including improvements and the knowledge base
- **Chat History**: `autopromptix_data/chat_history/`, JSON
- **Test Data Pools**: `test_data_pools/`, JSON

## 🔒 Security Considerations

### API Security
- **No login**: the server listens on `127.0.0.1` by default
- **Host names**: `localhost`, IP addresses and `AUTOPROMPTIX_ALLOWED_HOSTS`
- **CORS**: only the dashboard's own address and `AUTOPROMPTIX_CORS_ORIGINS`
- **Error Handling**: no internal details in error responses
- **Rate Limiting**: none

### Data Privacy
- **Local Storage**: all data is stored locally. Prompts, test inputs and outputs go to the configured
  LLM when it improves prompts or grades outputs
- **API Keys**: environment variables only
- **Call Log**: the database holds the arguments and results of every decorated function's calls

## 🔄 Development Workflow

See [CONTRIBUTING.md](../CONTRIBUTING.md#development-setup) and [docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md).

## 🔮 Technology Roadmap

### Near-term (Next Release)
- **PostgreSQL Support**: Production database option
- **Redis Caching**: Performance optimization

### Medium-term
- **Kubernetes Deployment**: Container orchestration
- **Advanced Analytics**: Time-series data analysis

### Long-term
- **Microservices Architecture**: Component separation
- **GraphQL API**: Flexible data querying
- **Machine Learning**: Automated improvement patterns
