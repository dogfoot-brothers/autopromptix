"""Use a LangChain chat model for everything that AutoPromptix asks a model.

    pip install -e ".[langchain]"
    autopromptix test examples/langchain_model.py
    autopromptix test examples/langchain_model.py --improve
"""

import asyncio

from langchain_core.language_models import SimpleChatModel

from autopromptix import LangChainProvider, ask_llm, autopromptix, set_provider, use_prompt


class SimulatedChatModel(SimpleChatModel):
    """Works offline. Replace it with a real one, such as ChatOpenAI(model="gpt-4o-mini")."""

    @property
    def _llm_type(self) -> str:
        return "simulated"

    def _call(self, messages, stop=None, run_manager=None, **kwargs) -> str:
        system, user = (message.content for message in messages)
        language = "French" if "bonjour" in user.lower() else "Spanish"
        return language if "format" in system.lower() else f"I believe this is {language}."


provider = LangChainProvider(SimulatedChatModel())
# Tells AutoPromptix that this model cannot write better prompts. Remove it with a real model.
provider.is_mock = True
set_provider(provider)


@autopromptix.test(
    test_cases=[
        ("Bonjour, comment allez-vous ?", "French"),
        ("Buenos días, ¿cómo está?", "Spanish"),
    ],
    target_score=0.9,
)
def detect_language(text: str) -> str:
    """Name the language of a text."""
    prompt = use_prompt("Name the language of the text.")
    return asyncio.run(ask_llm(prompt, text))
