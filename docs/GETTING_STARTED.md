# Getting started

This page takes you from an empty folder to a prompt that measurably works better. It takes about
ten minutes and needs Python 3.11 or newer, but no API key: a few lines of code play the model.
[The last step](#8-use-a-real-model) replaces them with a real one.

## 1. Install

In an empty folder:

```bash
python -m venv venv
source venv/bin/activate        # on Windows: venv\Scripts\activate
pip install "autopromptix[ai] @ git+https://github.com/dogfoot-brothers/autopromptix"
```

`[ai]` adds the packages of OpenAI, Anthropic and Gemini. The [README](../README.md#installation)
lists the other extras.

## 2. Write a function and its test cases

The example decides which team gets a support ticket. Save this as `my_app.py`:

```python
import asyncio

from autopromptix import MockProvider, ask_llm, autopromptix, get_provider, set_provider, use_prompt


def pretend_model(prompt, ticket):
    """Plays the model as long as there is no API key."""
    words = {"charged": "billing", "invoice": "billing", "crashes": "technical", "error": "technical"}
    team = next((team for word, team in words.items() if word in ticket.lower()), "other")
    return team if "format" in prompt.lower() else f"I would send this ticket to the {team} team."


if get_provider().is_mock:
    set_provider(MockProvider(pretend_model))


@autopromptix.test(
    test_cases=[
        ("I was charged twice this month", "billing"),
        ("The app crashes when I log in", "technical"),
        ("Do you have an office in Berlin?", "other"),
    ],
    target_score=0.9,
)
def route_ticket(ticket):
    prompt = use_prompt("Decide which team gets the ticket: billing, technical or other.")
    return asyncio.run(ask_llm(prompt, ticket))
```

Three things matter here:

- `@autopromptix.test` holds the **test cases**, each an input and the output you expect, and the
  average score the function has to reach.
- `use_prompt()` marks the **prompt**. In normal use it returns your text. During a test run it can
  return another prompt that is being tried.
- `ask_llm()` calls the **model**. You can also keep the code you have, for example a call to the
  OpenAI package. [Making a function testable](WRITING_TESTS.md#make-your-function-testable) shows how.

The function still works like any other. Decorating it does not run any test.

## 3. Measure it

```bash
autopromptix test my_app.py
```

```text
FAIL  my_app.route_ticket  score 0.27 (target 0.90, 3 cases)
      case_1: score 0.27
        Extra text around the right answer. Say: reply with only "billing" or the like, no explanation.
      case_2: score 0.27
        Extra text around the right answer. Say: reply with only "technical" or the like, no explanation.
      case_3: score 0.27
        Extra text around the right answer. Say: reply with only "other" or the like, no explanation.
      How far to trust the score: not at all (0.00)
        The mock provider answered, not a real LLM. The score means nothing.
        3 cases: with so few, the share of passed cases in real use can be anywhere from 0% to 56%.

0 passed, 1 failed
```

Below each failed case stands what is probably wrong with it. The last lines say how much the score
proves: here nothing, since the model is a pretended one, and three cases are few in any case. With
a real model and more cases that number rises. [Analysis](MONITORING.md#can-i-trust-this-score)
explains it.

Why is the score so low? A report shows what came back:

```bash
autopromptix report --output report.html
```

Open `report.html` in a browser. The model found the right team each time, but wrapped it in a
sentence: `I would send this ticket to the billing team.` A program cannot work with that. The score
compares the words of the output with those of `billing`, so it is low, but not 0.

## 4. Look for a better prompt

```bash
autopromptix test my_app.py --improve
```

```text
FAIL  my_app.route_ticket  score 0.27 (target 0.90, 3 cases)
      case_1: score 0.27
        Extra text around the right answer. Say: reply with only "billing" or the like, no explanation.
      case_2: score 0.27
        Extra text around the right answer. Say: reply with only "technical" or the like, no explanation.
      case_3: score 0.27
        Extra text around the right answer. Say: reply with only "other" or the like, no explanation.
      How far to trust the score: not at all (0.00)
        The mock provider answered, not a real LLM. The score means nothing.
        3 cases: with so few, the share of passed cases in real use can be anywhere from 0% to 56%.
      Best version found: 1.00
      Prompt:
        Decide which team gets the ticket: billing, technical or other.

        Use a short, clearly structured format for the answer.

0 passed, 1 failed
```

AutoPromptix ran the same three cases with other prompts and found one that scores 1.00. The function
still counts as failed, because your code still has the old prompt.

## 5. Take the prompt over

AutoPromptix never edits your code. So replace the line with the prompt yourself, in `my_app.py`:

```python
    prompt = use_prompt(
        "Decide which team gets the ticket: billing, technical or other.\n\n"
        "Use a short, clearly structured format for the answer."
    )
```

Test again:

```bash
autopromptix test my_app.py
```

```text
PASS  my_app.route_ticket  score 1.00 (target 0.90, 3 cases)
      How far to trust the score: not at all (0.00)
        The mock provider answered, not a real LLM. The score means nothing.
        3 cases: with so few, the share of passed cases in real use can be anywhere from 44% to 100%.

1 passed, 0 failed
```

That is your first measured improvement: from 0.27 to 1.00 on the same cases.

## 6. Check it on new cases

The prompt was chosen because it did well on these three cases. Whether it does well in general, only
other cases can tell. Add this to the end of `my_app.py`:

```python
@autopromptix.test(
    test_cases=[
        ("Please send me the invoice for May", "billing"),
        ("Error 500 when I save", "technical"),
        ("Who founded your company?", "other"),
    ],
    target_score=0.9,
)
def route_ticket_check(ticket):
    return route_ticket(ticket)
```

```bash
autopromptix test my_app.py
```

```text
PASS  my_app.route_ticket  score 1.00 (target 0.90, 3 cases)
      How far to trust the score: not at all (0.00)
        The mock provider answered, not a real LLM. The score means nothing.
        3 cases: with so few, the share of passed cases in real use can be anywhere from 44% to 100%.
PASS  my_app.route_ticket_check  score 1.00 (target 0.90, 3 cases)
      How far to trust the score: not at all (0.00)
        The mock provider answered, not a real LLM. The score means nothing.
        3 cases: with so few, the share of passed cases in real use can be anywhere from 44% to 100%.

2 passed, 0 failed
```

`route_ticket_check` has no prompt of its own, so `--improve` can never fit a prompt to its cases.
[Improving prompts](IMPROVING_PROMPTS.md#keep-cases-that-the-search-never-sees) says more about this.

## 7. Look back

Every run was recorded in the folder `autopromptix_data`:

```bash
autopromptix prompts my_app.route_ticket              # all prompts so far, with their scores
autopromptix prompts my_app.route_ticket --diff 1 2   # what changed
autopromptix insights                                 # what stands out
```

`insights` compares runs with each other, so after these few it has nothing to say yet.

The dashboard shows the same in the browser. Its web page is built from a checkout of the repository,
see the [README](../README.md#installation). Then start it with:

```bash
autopromptix serve --load my_app.py
```

## 8. Use a real model

Create a file named `.env` next to `my_app.py` with one of these lines:

```ini
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
GEMINI_API_KEY=...
```

`pretend_model` is then no longer used, and you can delete it together with the `if` below it. Do not
put `.env` into Git.

Put the first prompt back and run steps 3 and 4 again. Expect other results than on this page:

- A good model may answer correctly from the start. Then add harder cases: unclear tickets, other
  languages, two topics in one ticket.
- The new prompt is written by the model from the weakest cases, in place of a fixed sentence.
- The same prompt can score differently from run to run.
- Every case and every attempt is a paid call. `--improve` with 3 cases can take up to 39 calls: 3 for
  each of 10 prompts, and 9 to write them. It usually stops earlier.

**Without a key and without `pretend_model`**, the built-in mock model answers every ticket with the
same kind of text, whatever the prompt says. You would see a score of 0.00 for every prompt and this
note:

```text
Note: The built-in rules have no further suggestion. With an LLM API key, improvements are written from the failing cases.
```

That is enough to see that your tests run, but the scores mean nothing.

## Next

- [Making a function testable](WRITING_TESTS.md): your own functions, test cases from files
- [Scoring](SCORING.md): what to use when the output is more than a word
- [Test data pools](TEST_DATA.md): edit test cases together, have some generated
- [Tests in CI](CI.md): notice when a change makes a prompt worse
- [Troubleshooting](TROUBLESHOOTING.md): when something does not work
