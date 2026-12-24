"""The providers, talking over real HTTP to a local stand-in for the vendors' APIs."""

import asyncio
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from autopromptix.core import (
    AnthropicProvider,
    GeminiProvider,
    LLMProvider,
    MockProvider,
    OpenAIProvider,
    ask_llm,
    get_provider,
    reset_provider,
    set_provider,
)
from autopromptix.core.llm_integration import parse_json_object


@pytest.fixture
def vendor(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        requests = []
        stop_reason = "end_turn"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.requests.append((self.path, self.headers, body))
            if "chat/completions" in self.path:
                answer = {
                    "id": "1", "object": "chat.completion", "created": 1, "model": "m",
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": "from openai"}}],
                }  # fmt: skip
            elif "generateContent" in self.path:
                parts = [{"text": "from gemini"}]
                answer = {"candidates": [{"content": {"role": "model", "parts": parts}}]}
                if self.stop_reason == "refusal":
                    answer = {"promptFeedback": {"blockReason": "SAFETY"}}
            else:
                answer = {
                    "id": "1", "type": "message", "role": "assistant", "model": "m",
                    "content": [{"type": "thinking", "thinking": "", "signature": "s"},
                                {"type": "text", "text": "from claude"}],
                    "stop_reason": self.stop_reason, "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                }  # fmt: skip
            data = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("OPENAI_BASE_URL", f"{url}/v1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", url)
    yield Handler
    server.shutdown()
    server.server_close()


def test_openai(vendor, monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    assert get_provider().name == "openai"
    # Twice, because every call runs in an event loop of its own.
    for _ in range(2):
        assert asyncio.run(ask_llm("system", "user", temperature=0.2)) == "from openai"
    path, _, body = vendor.requests[0]
    assert path == "/v1/chat/completions"
    assert body["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "user"},
    ]
    assert (body["model"], body["temperature"]) == ("gpt-4o-mini", 0.2)


def test_anthropic(vendor, monkeypatch, caplog):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    assert get_provider().name == "anthropic"
    for _ in range(2):
        assert asyncio.run(ask_llm("system", "user", temperature=0.2)) == "from claude"
    path, headers, body = vendor.requests[0]
    assert path.startswith("/v1/messages")
    assert headers["anthropic-beta"] == "server-side-fallback-2026-07-01"
    assert (body["model"], body["fallbacks"]) == ("claude-opus-5-5", "default")
    assert body["system"] == "system"
    assert "temperature" not in body
    assert "does not accept temperature" in caplog.text


def test_anthropic_models_without_fallbacks(vendor):
    pytest.importorskip("anthropic")
    provider = AnthropicProvider("test", "claude-haiku-5-5")
    assert asyncio.run(provider.ask("s", "u")) == "from claude"
    assert "fallbacks" not in vendor.requests[0][2]


def test_anthropic_refusal(vendor):
    pytest.importorskip("anthropic")
    vendor.stop_reason = "refusal"
    with pytest.raises(RuntimeError, match="declined"):
        asyncio.run(AnthropicProvider("test").ask("s", "u"))


def test_gemini(vendor, monkeypatch):
    pytest.importorskip("google.genai")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        get_provider("gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    assert get_provider().name == "gemini"
    for _ in range(2):
        assert asyncio.run(ask_llm("system", "user", top_k=5, max_tokens=9)) == "from gemini"
    path, _, body = vendor.requests[0]
    assert "gemini-3.8-flash" in path
    assert body["systemInstruction"]["parts"] == [{"text": "system"}]
    assert body["contents"][0]["parts"] == [{"text": "user"}]
    assert body["generationConfig"] == {"topK": 5, "maxOutputTokens": 9}

    vendor.stop_reason = "refusal"
    with pytest.raises(RuntimeError, match="declined"):
        asyncio.run(ask_llm("system", "user"))


def test_provider_choice(monkeypatch):
    assert get_provider().is_mock
    monkeypatch.setenv("AUTOPROMPTIX_PROVIDER", "Mock")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert get_provider().name == "mock"
    with pytest.raises(ValueError, match="Unknown provider 'other'"):
        get_provider("other")

    custom = MockProvider(lambda system, user: f"{system}+{user}")
    set_provider(custom)
    assert get_provider() is custom
    assert asyncio.run(ask_llm("a", "b")) == "a+b"
    assert asyncio.run(ask_llm("a", "b", "mock")).startswith("[Mock response")
    reset_provider()
    assert get_provider() is not custom


def test_openai_needs_a_key():
    pytest.importorskip("openai")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        OpenAIProvider()


@pytest.mark.parametrize(
    "provider, module, package",
    [
        (OpenAIProvider, "openai", "openai"),
        (AnthropicProvider, "anthropic", "anthropic"),
        (GeminiProvider, "google.genai", "google-genai"),
    ],
)
def test_a_missing_sdk_is_explained(monkeypatch, provider, module, package):
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(ImportError, match=f"pip install {package}"):
        provider("key")


def test_base_provider_is_abstract():
    with pytest.raises(NotImplementedError):
        asyncio.run(LLMProvider().ask("a", "b"))


def test_parse_json_object():
    assert parse_json_object('```json\n{"a": {"b": 1}}\n```') == {"a": {"b": 1}}
    assert parse_json_object('Use {braces}: {"a": 1}') == {"a": 1}
    assert parse_json_object("none") == {}


def test_openai_has_no_top_k(vendor, monkeypatch, caplog):
    pytest.importorskip("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    assert asyncio.run(ask_llm("system", "user", top_k=5)) == "from openai"
    assert "top_k" not in vendor.requests[0][2]
    assert "does not accept top_k" in caplog.text
