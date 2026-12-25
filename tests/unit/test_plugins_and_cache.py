import asyncio
import sys
import threading
import time

import fakeredis
import pytest
import redis

from autopromptix.core import (
    LangChainProvider,
    MockProvider,
    ask_llm,
    get_provider,
    plugins,
    test as register,
    test_runner,
    use_prompt,
)
from autopromptix.core import cache as cache_module
from autopromptix.core.cache import MemoryCache

PLUGIN = """
from autopromptix.core import MockProvider

def setup(plugins):
    plugins.add_scorer("length", lambda output, expected: float(len(output) == expected))
    plugins.add_provider("parrot", lambda: MockProvider(lambda system, user: user))

def broken(plugins):
    raise RuntimeError("plugin problem")
"""


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    (tmp_path / "sample_plugin.py").write_text(PLUGIN)
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setenv(
        "AUTOPROMPTIX_PLUGINS", "sample_plugin:broken, sample_plugin, no_such_plugin"
    )


def test_plugins_add_scorers_and_providers(plugin, caplog):
    @register(test_cases=[("abc", 3)], scorer="length")
    def echo(text):
        return text

    assert test_runner.run(echo._autopromptix_id).passed
    assert asyncio.run(ask_llm("system", "hello", "parrot")) == "hello"
    # The broken ones do not get in the way of the others.
    assert "sample_plugin:broken could not be loaded" in caplog.text
    assert "no_such_plugin could not be loaded" in caplog.text
    with pytest.raises(ValueError, match="mock, parrot"):
        get_provider("other")


def test_unknown_scorers_name_the_known_ones(plugin):
    @register(test_cases=["a"], scorer="lenght", auto_improve=False)
    def echo(text):
        return text

    error = test_runner.run(echo._autopromptix_id).results[0].error
    assert "unknown scorer 'lenght'" in error
    assert "llm, similarity, exact, contains, json, length" in error


def test_installed_plugins_are_found(monkeypatch):
    class EntryPoint:
        value = "package:setup"

        @staticmethod
        def load():
            return lambda registry: registry.add_scorer("installed", lambda *_: 1.0)

    module = sys.modules["autopromptix.core.plugins"]
    monkeypatch.setattr(module, "entry_points", lambda group: [EntryPoint()])
    assert plugins.names("scorer") == ["installed"]


# Concurrency ------------------------------------------------------------------


def test_cases_run_at_the_same_time_and_keep_their_order():
    together = threading.Barrier(4, timeout=10)

    @register(test_cases=[(str(n), str(n)) for n in range(4)], concurrency=4)
    def wait_for_the_others(text):
        use_prompt("Answer.")
        together.wait()  # Passes only if all four are here at once.
        return text

    report = test_runner.run(wait_for_the_others._autopromptix_id)
    assert report.passed and report.initial_prompt == "Answer."
    assert [result.input for result in report.results] == ["0", "1", "2", "3"]


@pytest.mark.parametrize("concurrency", [0, 65, 1.5])
def test_unusable_concurrency(concurrency):
    @register(test_cases=["a"])
    def echo(text):
        return text

    with pytest.raises(ValueError, match="concurrency"):
        test_runner.run(echo._autopromptix_id, concurrency=concurrency)


# Cache ------------------------------------------------------------------------


@pytest.fixture
def counted(fake_llm):
    calls = []

    def reply(system, user):
        calls.append(user)
        return f"answer {len(calls)}"

    fake_llm(reply)
    return calls


def ask(*args, **kwargs):
    return asyncio.run(ask_llm(*args, **kwargs))


def test_replies_are_not_cached_by_default(counted):
    assert (ask("s", "u"), ask("s", "u")) == ("answer 1", "answer 2")


@pytest.mark.parametrize("url", ["memory", "redis://cache.example/0"])
def test_cached_replies(counted, monkeypatch, url):
    server = fakeredis.FakeServer()
    monkeypatch.setattr(
        redis.Redis,
        "from_url",
        lambda url, **options: fakeredis.FakeRedis(server=server, decode_responses=True),
    )
    monkeypatch.setenv("AUTOPROMPTIX_CACHE", url)
    assert ask("s", "u") == ask("s", "u") == "answer 1"
    # Anything that changes the request asks again.
    assert ask("other", "u") == "answer 2"
    assert ask("s", "u", temperature=0.5) == "answer 3"


def test_a_broken_redis_only_costs_the_saving(counted, monkeypatch, caplog):
    monkeypatch.setenv("AUTOPROMPTIX_CACHE", "redis://127.0.0.1:1/0")
    assert (ask("s", "u"), ask("s", "u")) == ("answer 1", "answer 2")
    assert "cannot be read" in caplog.text and "cannot be written" in caplog.text


def test_unknown_cache(counted, monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_CACHE", "disk")
    with pytest.raises(ValueError, match="AUTOPROMPTIX_CACHE"):
        ask("s", "u")


def test_memory_cache_forgets(monkeypatch):
    cache = MemoryCache(max_entries=2)
    for key in "abc":
        cache.set(key, key, 10)
    assert [cache.get(key) for key in "abc"] == [None, "b", "c"]
    now = time.monotonic()
    monkeypatch.setattr(cache_module.time, "monotonic", lambda: now + 11)
    assert cache.get("b") is None


# LangChain ----------------------------------------------------------------------


def test_langchain_models():
    models = pytest.importorskip("langchain_core.language_models.fake_chat_models")
    messages = pytest.importorskip("langchain_core.messages")
    blocks = [{"type": "reasoning", "reasoning": "..."}, {"type": "text", "text": "b"}, "c"]
    replies = iter([messages.AIMessage("a"), messages.AIMessage(blocks)])
    provider = LangChainProvider(models.GenericFakeChatModel(messages=replies))
    assert asyncio.run(provider.ask("system", "user")) == "a"
    assert asyncio.run(provider.ask("system", "user")) == "bc"
    assert provider.model == "GenericFakeChatModel"
    assert not isinstance(provider, MockProvider)
