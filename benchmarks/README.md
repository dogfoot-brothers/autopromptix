# Benchmarks

Two questions, measured apart from each other. Run both from the top folder of the repository.

## Good decisions

*Does the search recognize a prompt that is not better?*

```bash
python benchmarks/adoption.py
```

A made-up function answers right with a known probability, so it is known what each new prompt is worth. The real
search runs on it 400 times for each number, with 12 cases and two new prompts in each run. It needs no LLM and
takes a few minutes. How often a new prompt was adopted:

| The new prompt | Highest score wins | Measured twice | With held-out cases |
|---|---|---|---|
| only fits the cases it was written from | 97% | 77% | 14% |
| exactly as good as the old one | 40% | 7% | 6% |
| really better | 98% | 84% | 81% |

- *Highest score wins*: one measurement, and the best score is taken.
- *Measured twice*: a winner and the prompt it has to beat are measured again, `--holdout 0`.
- *With held-out cases*: in addition, a quarter of the cases is hidden from the LLM. This is the default.

The chances of a right answer are assumptions, see `SCENARIOS` in [adoption.py](adoption.py): 40% before, then 95%
on the kinds of cases that the prompt was written from and 10% on others, or 80% on all. With a smaller
difference or other cases the numbers change. With 400 runs, each number can be off by up to 5 points.

## Better answers

*Does the new prompt answer new questions better?*

```bash
python benchmarks/improvement.py --provider claude-code:haiku --output result.json
```

This needs a real LLM and about 300 requests for each task. The prompt is improved on the cases in `search.csv`.
Then the old and the new one answer those in `check.csv`, which neither the search nor the LLM that writes prompts
ever sees. Only that counts.

| Task | Search | Check | What it shows |
|---|---|---|---|
| [tickets](tickets/prompt.md) | 20 | 40 | Five teams, with rules that only the examples tell, such as that a threat is an escalation |
| [reviews](reviews/prompt.md) | 12 | 20 | A control: the prompt is already good, so there should be nothing to gain |

The output has the right answers before and after with the range in which the true share lies (95%), and the
chance to see such a lead if both prompts were equally good. Below 0.05 it is hardly luck.

**There are no published results yet.** If you publish some, name the model and the date, include the tasks without a
gain, and keep in mind that the cases were written for this benchmark.
