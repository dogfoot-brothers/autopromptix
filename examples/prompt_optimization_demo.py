"""Use the prompt optimization API over REST and over Socket.IO.

    pip install -r examples/requirements.txt
    autopromptix serve                              # in another terminal
    python examples/prompt_optimization_demo.py
"""

import sys

import requests
import socketio

API = "http://127.0.0.1:8000"


def optimize_with_rest():
    """Wait for the final result."""
    response = requests.post(
        f"{API}/api/prompt-optimization/optimize",
        json={
            "user_input": "Write an apology email to customer",
            "expected_output": "Professional apology with reason, solution and prevention",
            "product_name": "CustomerService",
            "exclude_keywords": ["never", "impossible", "cannot"],
            "custom_mutators": ["Use an empathetic tone", "Include a specific timeline"],
            "evaluation_weights": {
                "exclude_keywords": 30,
                "product_name": 20,
                "expected_output": 30,
                "custom_requirements": 20,
            },
        },
        timeout=600,
    )
    result = response.json()
    if not response.ok:
        sys.exit(f"Error: {result['error']}")
    if result["is_mock"]:
        print("No API key is set: a mock model answered, so the scores mean nothing.\n")
    for trial in result["all_trials"]:
        print(f"  {trial['name']}: {trial['score']:.3f}")
    print(f"\nBest prompt ({result['best_variant']}):\n{result['best_prompt']}\n")


def optimize_with_streaming():
    """Follow the progress."""
    client = socketio.Client()

    @client.event
    def optimization_update(update):
        print(f"  [{update['type']}] {update['data']['message']}")

    @client.event
    def optimization_complete(data):
        client.disconnect()

    @client.event
    def optimization_error(data):
        print(f"Error: {data['error']}")
        client.disconnect()

    client.connect(API)
    client.emit(
        "start_optimization",
        {
            "user_input": "Create a marketing strategy",
            "expected_output": "Plan with target audience, channels, budget and KPIs",
        },
    )
    client.wait()


if __name__ == "__main__":
    try:
        requests.get(f"{API}/health", timeout=5).raise_for_status()
    except requests.RequestException:
        sys.exit("The API is not running. Start it with: autopromptix serve")
    print("=== REST ===")
    optimize_with_rest()
    print("=== Streaming ===")
    optimize_with_streaming()
