# Improving prompts

How the search for a better prompt works, and how to avoid prompts that only fit your test cases.

## What happens during a search

`autopromptix test my_app.py --improve`, the dashboard and `test_runner.run()` all do the same:

1. The unchanged function runs on all cases. This is version `v0`.
2. **With an LLM**, AutoPromptix sends it the current prompt and the five weakest results, and asks for
   a rewrite. **Without one**, it tries a few fixed additions: a role, an output format, a rule against
   guessing. Additions that helped in earlier runs come first.
3. The new prompt runs on the same cases. If its score is higher, it and the best one so far are
   [measured a second time](#why-a-winner-is-measured-twice), and it takes the place of the best one
   only if it still leads clearly.
4. This repeats until the target is reached, after `max_iterations` prompts, or after two rewrites in
   a row that did not score better.

Nothing changes in your code. You get a proposal with a measured score.

To compare prompts that you wrote yourself, without any search:

```python
from autopromptix import test_runner

report = test_runner.run(
    "my_app.classify_review",
    prompts=["Positive or negative? One word.", "Name the mood of the review: positive or negative."],
    auto_improve=False,
)
for version in report.versions:
    print(version["version"], f"{version['score']:.2f}", version["prompt"] or "(as in the code)")
```

## Prompts that only fit the test cases

The search keeps what scores best on your cases. With few cases, that can be a prompt that got lucky, or
one that solves exactly these cases and no others. The score then promises more than you get. The
improver is told not to copy inputs or expected answers into the prompt, but nothing guarantees it.

### Use enough different cases

Twenty to thirty cases are a reasonable start; three only show that the setup works. At least four of them
have to fail now, better ten: only on those can a new prompt show that it is better. Different matters
more than many: each kind of input, each possible answer, short and long, unclear, empty, in another
language, and those that went wrong in real use. If one answer is much more frequent than the
others, a prompt that always gives this answer scores well.

### Cases that the LLM does not see

From 8 cases on, half of them are held out: they are measured like all others, but the LLM that writes
the prompts never sees them. This costs no extra calls. The run chooses them evenly from the bad to the
good ones, and always shows the LLM the worst case.

- A new prompt has to be clearly better on the held-out cases as well. Otherwise it may fit only the others,
  so it is not adopted, and the report calls it *no clear gain on unseen cases*.
- Clearly means that luck is an unlikely reason for the gain. If ten or more of the held-out cases can still get
  better, the chance has to be 5% or less: five better and none worse is enough. With fewer, 25% is the limit: two
  better and none worse, or four better and one worse.
- With a chance above 5%, a note says that the gain could be luck. Add cases before you trust it.
- If fewer than two of the held-out cases can get better, no prompt could pass. So the search ends before an
  LLM writes one, and a note says so. Add cases that fail now.
- With `--improve`, the output has a line such as `6 cases that the LLM did not see: 0.33 before, 1.00
  now`. A gain there means more than the gain of the total score.
- If only held-out cases still fail, the search ends, because the LLM has nothing left to learn from.

This is strict on purpose: with few cases, a prompt that really is better is often refused. `--holdout 0.3` or
`holdout=0.3` in the decorator shows the LLM more cases, and leaves fewer to prove a gain. `0` shows it
everything and leaves this check out, for example if every case is a rule of its own. Prompts that you give
yourself and the built-in rules do not depend on the cases, so nothing is held out for them.

[A simulation](../benchmarks/README.md#good-decisions) shows what this and the second measurement prevent, and
what they cost.

### Check with cases of your own

The held-out cases still take part in choosing between versions. For a check that is independent of the
search, put cases aside in a second function:

```python
from autopromptix import autopromptix, use_prompt


@autopromptix.test(test_cases=[("I love it", "positive"), ("It broke", "negative")])
def classify(review):
    return my_model(use_prompt("Positive or negative?"), review)


@autopromptix.test(test_cases=[("Not bad at all", "positive"), ("Never again", "negative")])
def classify_check(review):
    return classify(review)
```

`classify_check` contains no prompt itself, so there is nothing that `--improve` could fit to its cases.
Its score shows how the prompt **in the code** does on unknown cases:

1. Search: `autopromptix test my_app.py --function classify --improve`
2. Copy the better prompt into `classify`.
3. Check: `autopromptix test my_app.py`

If `classify` went up and `classify_check` did not, the new prompt only fits the cases of the search.
Keep the old one, add cases of the kind that fails, and search again. If you have looked at the check
cases many times to choose between prompts, they are used up too. Replace them.

### Read the prompt

```bash
autopromptix prompts my_app.classify_review --diff 1 2
```

Be suspicious if the new prompt

- names things from your test cases,
- lists special rules that each fit one case,
- became much longer for a small gain. Every call pays for its length.

### Why a winner is measured twice

A model answers differently each time, and the highest of several scores is often luck. So a version
that scores higher is measured again, together with the one it has to beat, and without the cache. It is
adopted only if the second lead is larger than what two measurements of the same version differ by.
The report shows the second score and calls a version without a lasting lead *no clear lead*. This takes
two more rounds of calls for each version that scores higher at first.

Luck still wins now and then. In a simulation with 12 cases and equally good prompts, about 1 run in 10
reported an improvement; without the second measurement it was 5 in 10. So do not trust small gains. A
temperature of 0 makes many models steadier, if they accept one. More cases or `--repeat 3` find
smaller real improvements.

To see for which kind of case a prompt or a model is better, use
[`autopromptix compare`](MONITORING.md#comparing-prompts-and-models).

## Take a prompt over

1. Copy it into your code. `autopromptix prompts my_app.classify_review --show 2` prints it alone.
2. Run the test again. The function should now reach the score that was promised.
3. Commit the prompt like any other change of the code. [In CI](CI.md) a later change that makes it
   worse is noticed.

If several people decide about prompts, the prompt history in the dashboard shows all versions with
scores, and people can comment on each run. There you can also save a prompt of your own and test it
against the one in the code.

## Tidy a prompt up

After some rounds a prompt can repeat or contradict itself.
[`autopromptix refactor`](MONITORING.md#tidying-up-a-prompt) finds that, and measures whether a shorter
version is as good.

## Optimizing a single prompt

When you have a request rather than a function with test cases, use the Optimize page of the dashboard,
the [API](API.md#prompt-optimization), or:

```bash
autopromptix optimize "Write an apology email" --product Acme --exclude impossible --require "Offer a refund"
```

It generates variations of the request, scores the answer to each one, and has the LLM refine the best
one. There are no test cases, so the score only says how well one answer met the request.

For several requests, write a list, for example `requests.yaml`:

```yaml
- user_input: Write an apology email
  product_name: Acme
  exclude_keywords: [impossible]
- user_input: Write a project plan
  expected_output: Plan with timeline and budget
```

```bash
autopromptix optimize --file requests.yaml
```

The [API reference](API.md#prompt-optimization) explains the fields. This needs a real model: the mock
gives every variation the same kind of answer, so its scores mean nothing.
