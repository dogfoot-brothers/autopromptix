import asyncio

import pytest

from autopromptix.core import (
    LLMProvider,
    MockProvider,
    plugins,
    report_usage,
    reset_cache,
    reset_provider,
    set_provider,
    test_context,
)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Give every test its own storage, pools, registry and provider, and no API keys."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AUTOPROMPTIX_STORAGE_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUTOPROMPTIX_POOLS_DIR", str(tmp_path / "pools"))
    for name in (
        "AUTOPROMPTIX_PROVIDER", "AUTOPROMPTIX_HOST", "AUTOPROMPTIX_API_PORT",
        "AUTOPROMPTIX_DASHBOARD_PORT", "AUTOPROMPTIX_CORS_ORIGINS", "AUTOPROMPTIX_ALLOWED_HOSTS",
        "AUTOPROMPTIX_DATABASE_URL", "AUTOPROMPTIX_AUTH",
        "AUTOPROMPTIX_PLUGINS", "AUTOPROMPTIX_CACHE", "AUTOPROMPTIX_CACHE_SECONDS",
        "AUTOPROMPTIX_MONITOR_SECONDS",
        "GEMINI_API_KEY", "GEMINI_MODEL", "OPENAI_API_KEY",
        "OPENAI_MODEL", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL",
    ):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    for reset in (reset_provider, reset_cache, plugins.reset):
        reset()
    with test_context():
        yield
    for reset in (reset_provider, reset_cache, plugins.reset):
        reset()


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


@pytest.fixture
def metered():
    """Install an LLM that tells its tokens: 10 for the input and 5 for the output.

    ``tokens`` is None for a provider that does not tell, or computes them from the user input.
    """

    class Metered(LLMProvider):
        name, model = "metered", "small"
        asked = 0

        def __init__(self, reply="yes", tokens=lambda user_input: (10, 5)):
            self.reply, self.tokens = reply, tokens

        async def ask(self, system_prompt, user_input, **kwargs):
            self.asked += 1
            await asyncio.sleep(0.01)
            if self.tokens:
                report_usage(*self.tokens(user_input))
            return self.reply(system_prompt, user_input) if callable(self.reply) else self.reply

    def install(**settings):
        provider = Metered(**settings)
        set_provider(provider)
        return provider

    return install
