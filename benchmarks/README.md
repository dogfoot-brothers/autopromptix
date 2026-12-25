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

This needs a real LLM. Tickets took about 160 to 200 requests and reviews about 30, more if the search tries more
prompts. The prompt is improved on the cases in `search.csv`.
Then the old and the new one answer those in `check.csv`, which neither the search nor the LLM that writes prompts
ever sees. Only that counts.

| Task | Search | Check | What it shows |
|---|---|---|---|
| [tickets](tickets/prompt.md) | 20 | 40 | Five teams, with rules that only the examples tell, such as that a threat is an escalation |
| [reviews](reviews/prompt.md) | 12 | 20 | A control: the prompt is already good, so there should be nothing to gain |

The output has the right answers before and after with the range in which the true share lies (95%), and the
chance to see such a lead if both prompts were equally good. Below 0.05 it is hardly luck.

### Results

Claude Haiku 4.5 (`claude-haiku-4-5-20251001`) through Claude Code answered and wrote the prompts, on 2026-12-24. These
are all complete runs that were made:

| Task | Score in the search | Old prompt, new cases | New prompt, new cases | Chance |
|---|---|---|---|---|
| tickets | 0.70 → 1.00 | 31/40 (62% to 88%) | 39/40 (87% to 100%) | 0.004 |
| tickets | 0.70 → 0.95 | 32/40 (65% to 90%) | 38/40 (83% to 99%) | 0.016 |
| tickets | 0.70 → 0.95 | 34/40 (71% to 93%) | 35/40 (74% to 95%) | 0.500 |
| reviews | 1.00 → 1.00 | 19/20 (76% to 99%) | no better prompt found | |

[results/claude-haiku-4-5.json](results/claude-haiku-4-5.json) has every prompt. What to make of it:

- The score in the search promises more than new cases keep: 0.95 there was 35 of 40 in the third run.
- The gain differs from run to run, because the LLM writes another prompt each time. All runs use the same 40 cases,
  so three runs are not three times the evidence.
- The new prompts are much longer than the old one, and every request pays for that.
- The cases were written for this benchmark, and the old prompt leaves out the rules on purpose. A prompt that
  already explains its rules has less to gain.

If you add results, name the model and the date, and include the runs without a gain.
