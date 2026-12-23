"""Read the test cases from a file that people can edit without knowing Python.

    autopromptix test examples/cases_from_file.py
    autopromptix test examples/cases_from_file.py --improve
"""

import asyncio
from pathlib import Path

from autopromptix import MockProvider, ask_llm, autopromptix, get_provider, set_provider, use_prompt


def simulated_model(system_prompt: str, ticket: str) -> str:
    """Chatty, unless the prompt asks for a format."""
    answer = "yes" if any(word in ticket for word in ("charged", "crashes")) else "no"
    return answer if "format" in system_prompt.lower() else f"I would say {answer}."


if get_provider().is_mock:
    set_provider(MockProvider(simulated_model))


@autopromptix.test(
    # Next to this file, wherever the command is started.
    test_cases=str(Path(__file__).with_name("support_tickets.csv")),
    target_score=0.9,
)
def is_urgent(ticket: str) -> str:
    """Decide whether somebody has to look at a ticket today."""
    prompt = use_prompt("Is this ticket urgent? Answer yes or no.")
    return asyncio.run(ask_llm(prompt, ticket))
