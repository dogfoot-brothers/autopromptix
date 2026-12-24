"""Classify support tickets, with some cases kept aside to check the result.

    autopromptix test examples/classifier.py
    autopromptix test examples/classifier.py --improve
"""

import asyncio

from autopromptix import MockProvider, ask_llm, autopromptix, get_provider, set_provider, use_prompt

LABELS = {"charged": "billing", "invoice": "billing", "crash": "technical", "error": "technical"}


def simulated_model(system_prompt: str, ticket: str) -> str:
    """Knows the answer, but adds a full stop unless it is told to answer exactly."""
    label = next((label for word, label in LABELS.items() if word in ticket.lower()), "other")
    return label if "format" in system_prompt.lower() else f"{label.capitalize()}."


if get_provider().is_mock:
    set_provider(MockProvider(simulated_model))


def exact(output: str, expected: str) -> float:
    """A label is right or wrong. The program that reads it does not forgive a full stop."""
    return float(output.strip() == expected)


@autopromptix.test(
    test_cases=[
        ("I was charged twice this month", "billing"),
        ("Please send me the invoice for May", "billing"),
        ("The app crashes when I log in", "technical"),
        ("Do you have an office in Berlin?", "other"),
    ],
    scorer=exact,
    target_score=0.9,
)
def classify_ticket(ticket: str) -> str:
    """Decide which team gets a ticket."""
    prompt = use_prompt("Classify the ticket as billing, technical or other.")
    return asyncio.run(ask_llm(prompt, ticket))


# The search for a better prompt never sees these cases, since this function has no prompt itself.
# Its score shows how the prompt in classify_ticket() does on tickets that it was not chosen for.
@autopromptix.test(
    test_cases=[
        ("Why is there an error 500 when I save?", "technical"),
        ("My invoice has the wrong address", "billing"),
        ("Who founded your company?", "other"),
    ],
    scorer=exact,
    target_score=0.9,
)
def classify_ticket_check(ticket: str) -> str:
    return classify_ticket(ticket)
