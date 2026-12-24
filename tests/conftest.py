import pytest

from autopromptix.core import MockProvider, reset_provider, set_provider, test_context


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Give every test its own storage, pools, registry and provider, and no API keys."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AUTOPROMPTIX_STORAGE_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUTOPROMPTIX_POOLS_DIR", str(tmp_path / "pools"))
    for name in (
        "AUTOPROMPTIX_PROVIDER", "AUTOPROMPTIX_HOST", "AUTOPROMPTIX_API_PORT",
        "AUTOPROMPTIX_DASHBOARD_PORT", "AUTOPROMPTIX_CORS_ORIGINS", "AUTOPROMPTIX_ALLOWED_HOSTS",
        "OPENAI_API_KEY",
        "OPENAI_MODEL", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL",
    ):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    reset_provider()
    with test_context():
        yield
    reset_provider()


@pytest.fixture
def fake_llm():
    """Install an LLM whose reply is computed by ``reply(system_prompt, user_input)``."""

    def install(reply):
        provider = MockProvider(reply)
        provider.name = "fake"
        provider.is_mock = False  # Its replies count as real ones.
        set_provider(provider)
        return provider

    return install
