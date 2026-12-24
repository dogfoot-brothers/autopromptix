# Scoring

Every output gets a score from 0 to 1. Which scorer is right depends on what your function returns.

| Your function returns | Use |
|---|---|
| A label, a number, a fixed text | [`scorer="exact"`](#scorers-by-name), or the default |
| JSON | [`scorer="json"`](#scorers-by-name) |
| Text that must contain something | [`scorer="contains"`](#scorers-by-name) |
| Free text: a summary, an answer, a mail | [`scorer="llm"`](#an-llm-as-the-judge) |
| Something with rules of its own | [A scorer of your own](#a-scorer-of-your-own) |
| Anything, and you only care that it does not crash | No expected output |

## The default compares words

Without a `scorer`, the output is compared with the expected output: 1 if they are equal apart from
case and spaces, otherwise the mean of two measures.

- **Cosine**: do the same words occur equally often?
- **ROUGE-L**: how long is the longest sequence of words that both share, in this order?

Neither knows what the words mean. That is why **a right answer can score low, and a wrong one high**:

```python
from autopromptix import similarity_score

similarity_score("Positive", "positive")                              # 1.00
similarity_score("The review is positive.", "positive")               # 0.45, right but with extra words
similarity_score("She arrives tomorrow.", "Her flight lands on Friday.")  # 0.00, maybe the same thing
similarity_score("The bill is paid.", "The bill is not paid.")        # 0.89, the opposite
```

So the default fits short, fixed answers. A low score there often means that the answer is right but
wrapped in extra words, and a prompt that asks for the bare answer solves that.

Chinese, Japanese and Korean texts are compared by pairs of characters, since their words are not
reliably separated by spaces.

## Scorers by name

```python
from autopromptix import autopromptix, use_prompt


@autopromptix.test(test_cases=[("I love it", "positive")], scorer="exact")
def classify(review):
    return my_model(use_prompt("Positive or negative?"), review)
```

| Name | Score |
|---|---|
| `similarity` | The default, by words |
| `exact` | 1 if both are equal apart from case and spaces, else 0 |
| `contains` | 1 if the expected text occurs in the output. For a list of texts, the share that occurs |
| `json` | Share of the expected fields that have the same value. Other fields do not matter |
| `llm` | [The grade of an LLM](#an-llm-as-the-judge) |

```python
from autopromptix import contains_score, exact_score, json_score

exact_score("Positive.", "positive")                                  # 0.00, a full stop too many
contains_score("We refund you within 5 days.", ["refund", "sorry"])   # 0.50
contains_score("Not positive at all.", "positive")                    # 1.00, it does not understand "not"
json_score('{"name": "Ann", "age": 31}', {"name": "Ann", "age": 30})  # 0.50
json_score('Here it is: {"name": "Ann"}', {"name": "Ann"})            # 0.00, a program cannot read that
```

They all need an expected output. A scorer that knows only 0 and 1, such as `exact`, gives the search for
better prompts less to go by: "almost right" looks the same as "completely wrong".

[`autopromptix improve`](CLI.md#autopromptix-improve) chooses by itself if you name none: `json` if you expect
fields, `llm` if at least half of the expected outputs are free text, otherwise `similarity`. Decorated functions
do not, because a grade by an LLM costs a request that you did not ask for. The report tells you when free text
was compared by its words.

## A scorer of your own

A scorer is a function that gets the output and the expected output and returns a number from 0 to 1.
It gets the real object that your function returned, not its text.

This one compares JSON field by field, so that one wrong field does not cost everything:

```python
import json


def fields(output, expected):
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return 0.0
    if not isinstance(data, dict):
        return 0.0
    return sum(data.get(name) == value for name, value in expected.items()) / len(expected)


fields('{"name": "Ann", "age": 31}', {"name": "Ann", "age": 30})  # 0.50
fields("Ann is 30 years old", {"name": "Ann", "age": 30})         # 0.00
```

[examples/structured_output.py](../examples/structured_output.py) uses it. The building blocks of the
default are available too, for example to check for words:

```python
from autopromptix import final_score_with_forbidden_check, keyword_coverage

keyword_coverage("We refund you within 5 days.", ["refund", "sorry"])      # 0.50
final_score_with_forbidden_check(1.0, "That is impossible.", ["impossible"])  # 0.70
```

To use a scorer by name in several projects, put it into a [plugin](PLUGINS.md).

## An LLM as the judge

`scorer="llm"` sends the input, the expected output and the actual output to the configured model and
asks for a grade. It judges meaning, so a good paraphrase scores high. Without an expected output it
judges how well the output answers the input.

Know its limits:

- It costs one more call per case and version.
- The same output can get another grade next time. Do not read much into small differences.
- It needs a real model. The mock answers without a grade, so every case ends in a scoring error.
- A model tends to be kind to its own answers. `client="anthropic"` in the decorator lets another
  provider grade, for example when your function uses OpenAI.

If you can check something with code, do that. It is free and gives the same result each time.

## When scoring fails

A scorer that raises an error, for example because of a rate limit, says nothing about the output. The
case shows `Scoring failed: ...`, and that version is left out of the comparison. If it happens to the
unchanged function, the case counts as 0 and nothing else is tried.
[Troubleshooting](TROUBLESHOOTING.md#scoring) lists the causes.

## Which target?

`target_score` is the average that the function has to reach, 0.85 if you set nothing. Run the test a
few times first. With labels and equality, 0.9 means that one case in ten may be wrong. With free text,
set the target a little below what the function usually reaches, so that only a real change for the
worse fails.
