"""Extract data as JSON and score every field.

    autopromptix test examples/structured_output.py
    autopromptix test examples/structured_output.py --improve
"""

import asyncio
import json
import re

from autopromptix import MockProvider, ask_llm, autopromptix, get_provider, set_provider, use_prompt


def simulated_model(system_prompt: str, message: str) -> str:
    """Finds the right fields, but talks around the JSON unless it is told to be careful."""
    amount = re.search(r"\d+", message)
    data = {
        "product": "chair" if "chair" in message else "table",
        "quantity": int(amount.group()) if amount else 1,
    }
    answer = json.dumps(data)
    return answer if "careful" in system_prompt.lower() else f"Here is the order: {answer}"


if get_provider().is_mock:
    set_provider(MockProvider(simulated_model))


def fields(output: str, expected: dict) -> float:
    """The share of the expected fields that are right. 0 if the output is not a JSON object."""
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return 0.0
    if not isinstance(data, dict):
        return 0.0
    return sum(data.get(name) == value for name, value in expected.items()) / len(expected)


@autopromptix.test(
    test_cases=[
        ("I would like to order 4 chairs", {"product": "chair", "quantity": 4}),
        ("Can I get a table?", {"product": "table", "quantity": 1}),
        ("We need 12 chairs by Friday", {"product": "chair", "quantity": 12}),
    ],
    scorer=fields,
    target_score=0.9,
)
def read_order(message: str) -> str:
    """Read product and quantity from an order."""
    prompt = use_prompt("Return the product and the quantity of the order as a JSON object.")
    return asyncio.run(ask_llm(prompt, message))
