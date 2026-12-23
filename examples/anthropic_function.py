"""Test a function that calls the Anthropic package itself.

Only two things were added to it: the decorator and use_prompt().

    autopromptix test examples/anthropic_function.py
    autopromptix test examples/anthropic_function.py --improve

With ANTHROPIC_API_KEY set, this needs the extra "anthropic".
"""

import os
from types import SimpleNamespace

from autopromptix import autopromptix, use_prompt


class SimulatedClient:
    """Has the one method of anthropic.Anthropic that is used below, and answers offline."""

    def __init__(self):
        self.messages = SimpleNamespace(create=self._create)

    @staticmethod
    def _create(model, max_tokens, system, messages):
        question = messages[0]["content"].lower()
        answer = "Paris" if "france" in question else "Tokyo"
        if "format" not in system.lower():
            answer = f"What a good question! As far as I know, the answer is {answer}."
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=answer)])


if os.getenv("ANTHROPIC_API_KEY"):
    from anthropic import Anthropic

    client = Anthropic()
else:
    client = SimulatedClient()


@autopromptix.test(
    test_cases=[
        ("What is the capital of France?", "Paris"),
        ("What is the capital of Japan?", "Tokyo"),
    ],
    target_score=0.9,
)
def answer_question(question: str) -> str:
    """Answer a question about geography."""
    message = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL") or "claude-opus-5-5",
        max_tokens=1000,
        system=use_prompt("Answer the question."),
        messages=[{"role": "user", "content": question}],
    )
    return "".join(block.text for block in message.content if block.type == "text")
