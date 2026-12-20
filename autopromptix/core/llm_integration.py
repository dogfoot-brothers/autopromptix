"""LLM providers: OpenAI (and compatible servers), Anthropic, and an offline mock."""

import json
import logging
import os
from typing import Any, Callable, Optional

from .. import config  # noqa: F401  (loads .env)

logger = logging.getLogger(__name__)

# Claude models that accept server-side fallbacks, see AnthropicProvider.ask.
_FALLBACK_MODELS = {
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
    "claude-fable-5-2",
    "claude-fable-5-1",
}


class LLMProvider:
    """Base class. Subclass it and pass an instance to set_provider() for others."""

    name = "custom"
    # True when replies are canned, so nothing in them can be judged.
    is_mock = False

    async def ask(self, system_prompt: str, user_input: str, **kwargs) -> str:
        raise NotImplementedError


class OpenAIProvider(LLMProvider):
    """OpenAI chat completions. Set OPENAI_BASE_URL for a compatible local server."""

    name = "openai"

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        try:
            import openai
        except ImportError as error:
            raise ImportError("OpenAI support needs: pip install openai") from error

        self._sdk = openai
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not set")
        self.model = model or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"

    async def ask(self, system_prompt: str, user_input: str, **kwargs) -> str:
        # One client per call: an async client is tied to the event loop it was
        # first used in, and every request here may run in a new one.
        async with self._sdk.AsyncOpenAI(api_key=self.api_key) as client:
            response = await client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_input},
                ],
                **kwargs,
            )
        return response.choices[0].message.content or ""


class AnthropicProvider(LLMProvider):
    """Anthropic Claude."""

    name = "anthropic"

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        try:
            import anthropic
        except ImportError as error:
            raise ImportError("Anthropic support needs: pip install anthropic") from error

        self._sdk = anthropic
        # None lets the SDK find other credentials, such as `ant auth login`.
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model = model or os.getenv("ANTHROPIC_MODEL") or "claude-opus-5-5"

    async def ask(self, system_prompt: str, user_input: str, **kwargs) -> str:
        # The current API rejects sampling parameters.
        for name in ("temperature", "top_p", "top_k"):
            if kwargs.pop(name, None) is not None:
                logger.warning("Claude no longer accepts %s; ignoring it", name)
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 16000,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_input}],
            **kwargs,
        }
        async with self._sdk.AsyncAnthropic(api_key=self.api_key) as client:
            if self.model in _FALLBACK_MODELS:
                # If a safety classifier declines, retry on another model in the same call.
                message = await client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **request
                )
            else:
                message = await client.messages.create(**request)
        if message.stop_reason == "refusal":
            raise RuntimeError("Claude declined the request")
        return "".join(block.text for block in message.content if block.type == "text")


class MockProvider(LLMProvider):
    """Offline provider.

    Without ``reply`` it returns a fixed text that ignores the prompt, so every
    prompt scores the same: enough to try the workflow, not to compare prompts.
    """

    name = "mock"
    is_mock = True

    def __init__(self, reply: Optional[Callable[[str, str], str]] = None):
        self._reply = reply

    async def ask(self, system_prompt: str, user_input: str, **kwargs) -> str:
        if self._reply:
            return self._reply(system_prompt, user_input)
        return (
            f"[Mock response - no LLM was called]\n\nRequest: {user_input}\n\n"
            "## Summary\n\nSet OPENAI_API_KEY or ANTHROPIC_API_KEY to get real output.\n\n"
            "## Next steps\n\n1. Add an API key to .env\n2. Restart AutoPromptix\n"
        )


_PROVIDERS = {"openai": OpenAIProvider, "anthropic": AnthropicProvider, "mock": MockProvider}

_custom: Optional[LLMProvider] = None
_instances: dict[str, LLMProvider] = {}


def _detect_provider() -> str:
    chosen = os.getenv("AUTOPROMPTIX_PROVIDER")
    if chosen:
        return chosen.lower()
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "mock"


def get_provider(provider_type: Optional[str] = None) -> LLMProvider:
    """Return the provider for ``provider_type``, or the default one.

    The default is the one given to set_provider(), then AUTOPROMPTIX_PROVIDER,
    then whichever API key is set, then the mock.
    """
    if provider_type is None:
        if _custom is not None:
            return _custom
        provider_type = _detect_provider()
    if provider_type not in _PROVIDERS:
        raise ValueError(
            f"Unknown provider '{provider_type}'. Choose one of: {', '.join(_PROVIDERS)}"
        )
    if provider_type not in _instances:
        _instances[provider_type] = _PROVIDERS[provider_type]()
    return _instances[provider_type]


def set_provider(provider: LLMProvider):
    """Use ``provider`` whenever no provider is named explicitly."""
    global _custom
    _custom = provider


def reset_provider():
    """Forget the custom provider and any created ones."""
    global _custom
    _custom = None
    _instances.clear()


async def ask_llm(
    prompt: str, user_input: str, provider_type: Optional[str] = None, **kwargs
) -> str:
    """Send ``prompt`` as the system prompt and ``user_input`` as the user message.

    Extra arguments go to the provider's API call.
    """
    return await get_provider(provider_type).ask(prompt, user_input, **kwargs)


def parse_json_object(text: str) -> dict[str, Any]:
    """Return the first JSON object in a model's reply, or {} when there is none."""
    decoder = json.JSONDecoder()
    position = text.find("{")
    while position != -1:
        try:
            value, _ = decoder.raw_decode(text, position)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
        position = text.find("{", position + 1)
    return {}
