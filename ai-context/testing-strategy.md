# Testing Strategy: AutoPromptix Quality Assurance

## Layers

| Layer | Location | What it covers |
|---|---|---|
| Unit | `tests/unit/` | Each module of the package. The LLM providers talk to a local HTTP stand-in |
| Integration | `tests/integration/` | The HTTP API, and Socket.IO over a real connection |
| Frontend | `dashboard/frontend/src/test/` | Every page with a mocked API (Vitest, Testing Library) |
| Package and Docker | `.github/workflows/ci.yml` | Installs the built wheel, starts the servers and the image |

## Rules
- No test needs an API key, the network or existing data. `tests/conftest.py` gives each test its
  own storage, pools, registry and provider.
- `fake_llm(reply)` decides what the LLM answers. Test the bad answers too: no JSON, a refusal, a
  repeated prompt.
- Test behaviour through the public functions, not private ones.
- Coverage of the Python package stays at 90% or more; CI fails below that.

## Commands

```bash
python -m pytest                    # everything
python -m pytest tests/unit         # without the servers
python -m pytest --cov              # with coverage
flake8 .

cd dashboard/frontend
npm run lint && npm test && npm run build
```

## Not covered
- The real OpenAI and Anthropic APIs
- Clicking through the dashboard in a real browser. CI only checks that the built page shows up
