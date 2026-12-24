"""Test a function that calls the OpenAI package itself.

Only two things were added to it: the decorator and use_prompt().

    autopromptix test examples/openai_function.py
    autopromptix test examples/openai_function.py --improve

With OPENAI_API_KEY set, this needs the extra "openai".
"""

import os
from types import SimpleNamespace

from autopromptix import autopromptix, use_prompt


class SimulatedClient:
    """Has the one method of openai.OpenAI that is used below, and answers offline."""

    def __init__(self):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    @staticmethod
    def _create(model, messages):
        system, user = (message["content"] for message in messages)
        mood = "positive" if "love" in user.lower() else "negative"
        answer = mood if "format" in system.lower() else f"This review sounds {mood} to me."
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))])


if os.getenv("OPENAI_API_KEY"):
    from openai import OpenAI

    client = OpenAI()
else:
    client = SimulatedClient()


@autopromptix.test(
    test_cases=[
        ("I love this phone", "positive"),
        ("It broke after two days", "negative"),
    ],
    target_score=0.9,
)
def classify_review(review: str) -> str:
    """Tell whether a product review is positive or negative."""
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL") or "gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": use_prompt("Classify the review as positive or negative."),
            },
            {"role": "user", "content": review},
        ],
    )
    return response.choices[0].message.content
