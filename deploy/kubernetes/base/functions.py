"""The functions that the server can test. Replace this file with your own."""

import asyncio

import autopromptix
from autopromptix import ask_llm, use_prompt


@autopromptix.test(test_cases=[("I love it", "positive"), ("Never again", "negative")])
def classify_review(text: str) -> str:
    """Finds out whether a review is positive or negative."""
    prompt = use_prompt("Classify the review. Reply with only one word: positive or negative.")
    return asyncio.run(ask_llm(prompt, text))
