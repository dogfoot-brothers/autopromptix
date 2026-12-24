"""Test an AI function and let AutoPromptix look for a better prompt.

Run it directly, or with the command line tools:

    python examples/unified_example.py
    autopromptix test examples/unified_example.py --improve
    autopromptix serve --load examples/unified_example.py

With OPENAI_API_KEY or ANTHROPIC_API_KEY set, a real model answers. Without a key
a few lines of code below play the model, so that the example works offline.
"""

import asyncio

from autopromptix.core import (
    MockProvider,
    ask_llm,
    autopromptix,
    get_provider,
    set_provider,
    test_runner,
    use_prompt,
)


def simulated_model(system_prompt: str, review: str) -> str:
    """Chatty, unless the prompt asks for a certain format."""
    positive = any(word in review.lower() for word in ("love", "great", "좋아"))
    label = "positive" if positive else "negative"
    if "format" in system_prompt.lower():
        return label
    return f"Thank you for sharing this review! I would say that it sounds {label} to me."


if get_provider().is_mock:
    set_provider(MockProvider(simulated_model))


@autopromptix.test(
    test_cases=[
        ("I love this phone", "positive"),
        ("It broke after two days", "negative"),
        ("정말 좋아요", "positive"),
    ],
    target_score=0.9,
)
def classify_review(review: str) -> str:
    """Tell whether a product review is positive or negative."""
    # use_prompt() returns this text, except in a test run that tries another one.
    prompt = use_prompt("Classify the review as positive or negative.")
    return asyncio.run(ask_llm(prompt, review))


def main():
    # The decorated function still works as before.
    print("A normal call:", classify_review("I love this phone"))

    report = test_runner.run("__main__.classify_review")
    print(f"\nScore now:  {report.initial_score:.2f} (target {report.target_score:.2f})")
    for version in report.versions:
        print(f"  {version['version']}: {version['score']:.2f}")
    if report.improved:
        print(f"\nBetter prompt ({report.best_score:.2f}):\n{report.best_prompt}")
        print("\nCopy it into classify_review() to use it.")


if __name__ == "__main__":
    main()
