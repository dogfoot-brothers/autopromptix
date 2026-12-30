# Benchmarks

Three questions, measured apart from each other. Run them from the top folder of the repository.

## Good decisions

*Does the search recognize a prompt that is not better?*

```bash
python benchmarks/adoption.py
```

A made-up function answers right with a known probability, so it is known what each new prompt is worth. The real
search runs on it 400 times for each number, with 12 cases and one new prompt in each run. It needs no LLM and
takes a few minutes. How often a new prompt was adopted:

| The new prompt | Highest score wins | Measured twice | With held-out cases | The same with 30 cases |
|---|---|---|---|---|
| only fits the cases it was written from | 97% | 77% | 0% | 0% |
| exactly as good as the old one | 40% | 7% | 4% | 6% |
| as good, but right in other cases | 41% | 41% | 8% | 8% |
| really better | 98% | 84% | 74% | 96% |

- *Highest score wins*: one measurement, and the best score is taken.
- *Measured twice*: a winner and the prompt it has to beat are measured again, `--holdout 0`.
- *With held-out cases*: in addition, half of the cases are hidden from the LLM, and the new prompt has to be
  [clearly better](../docs/IMPROVING_PROMPTS.md#cases-that-the-llm-does-not-see) on them. This is the default.

The third line is what real models often do: a prompt gives the same answer to a case nearly every time, but another
prompt is right in other cases. Measuring twice does not find that. The price of the held-out cases is in the last
line: with few cases, some prompts that are better are refused.

The chances of a right answer are assumptions, see `SCENARIOS` in [adoption.py](adoption.py): 40% before, then 95%
on the kinds of cases that the prompt was written from and 10% on others, or 80% on all. In the two lines between,
it is 60% before and after. With a smaller difference or other cases the numbers change. With 400 runs, each number
can be off by up to 5 points.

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

Claude Haiku through Claude Code answered and wrote the prompts: 4.5 (`claude-haiku-4-5-20251001`) on 2026-12-24, and
5.5 (`claude-haiku-5-5`) on 2026-12-29. The runs with 4.5 still had the old rule for adopting a prompt: it only had to
be not worse on a quarter of the cases, held out. These are all complete runs that were made:

| Task | Model | Score in the search | Old prompt, new cases | New prompt, new cases | Chance |
|---|---|---|---|---|---|
| tickets | 4.5 | 0.70 → 1.00 | 31/40 (62% to 88%) | 39/40 (87% to 100%) | 0.004 |
| tickets | 4.5 | 0.70 → 0.95 | 32/40 (65% to 90%) | 38/40 (83% to 99%) | 0.016 |
| tickets | 4.5 | 0.70 → 0.95 | 34/40 (71% to 93%) | 35/40 (74% to 95%) | 0.500 |
| reviews | 4.5 | 1.00 → 1.00 | 19/20 (76% to 99%) | no better prompt found | |
| tickets | 5.5, new rule | 0.75 → 1.00 | 34/40 (71% to 93%) | 38/40 (83% to 99%) | 0.062 |

[results/claude-haiku-4-5.json](results/claude-haiku-4-5.json) and
[results/claude-haiku-5-5.json](results/claude-haiku-5-5.json) have every prompt. What to make of it:

- The score in the search promises more than new cases keep: 0.95 there was 35 of 40 in the third run.
- The gain differs from run to run, because the LLM writes another prompt each time. All runs use the same 40 cases,
  so four runs are not four times the evidence.
- The new prompts are much longer than the old one, and every request pays for that.
- The cases were written for this benchmark, and the old prompt leaves out the rules on purpose. A prompt that
  already explains its rules has less to gain.

### Public datasets

The tasks above were written for this benchmark. These were not:

```bash
python benchmarks/improvement.py banking snarks causality --provider claude-code:haiku --output result.json
```

| Task | Search | Check | Cases from |
|---|---|---|---|
| [banking](banking/prompt.md) | 30 | 100 | The ten topics about transfers in [Banking77](https://github.com/PolyAI-LDN/task-specific-datasets) (CC BY 4.0) |
| [snarks](snarks/prompt.md) | 30 | 100 | Which sentence is sarcastic, from [BIG-Bench Hard](https://github.com/suzgunmirac/BIG-Bench-Hard) (MIT) |
| [causality](causality/prompt.md) | 20 | 40 | Did this cause that, also from BIG-Bench Hard |

The first run downloads the files, 0.5 MB, to `benchmarks/data`, always in the same version. They are not part of
this repository. The choice of the cases is fixed, and every answer is equally frequent. Of questions that are
nearly the same only one is taken. That matters for causality, which asks about the same stories again and again.
The prompts name the task and the possible answers, as somebody would write them at first.

Claude Haiku 5.5 (`claude-haiku-5-5`) through Claude Code answered and wrote the prompts, on 2026-12-29, still with
the old rule. These are all runs that were made this way:

| Task | Score in the search | Old prompt, new cases | New prompt, new cases | Chance |
|---|---|---|---|---|
| banking | 0.73 → 0.73 | 68/100 (58% to 76%) | no better prompt found | |
| banking | 0.70 → 0.70 | 72/100 (63% to 80%) | no better prompt found | |
| snarks | 0.77 → 0.77 | 71/100 (61% to 79%) | no better prompt found | |
| snarks | 0.73 → 0.73 | 75/100 (66% to 82%) | no better prompt found | |
| causality | 0.45 → 0.65 | 27/40 (52% to 80%) | 24/40 (45% to 74%) | 0.938 |
| causality | 0.45 → 0.45 | 28/40 (55% to 82%) | no better prompt found | |

**There was no gain in any of the six runs**, although the old prompts left 25% to 33% of the answers wrong.

- The search was right to refuse. In the second run of banking, two prompts with a definition of each topic scored
  0.77 instead of 0.70, which was no clear lead. Measured afterwards on the new cases, they had 67 and 69 of 100
  right, not more than the old prompt with 68 and 72.
- It is not always right. In the first run of causality it adopted a prompt that scored 0.65 instead of 0.45. On
  new cases that was no better. With 20 cases, luck can look like that.
- So here the limit is not the choice between prompts, but that none of the new ones was better. In tickets the old
  prompt lacked rules that the examples show. Here the new prompts mostly explain the task in more words, which
  probably tells the model little that it does not know.
- This is one small model that also wrote the prompts.

Two more things were tried on the same day, once for each task, also with the old rule. Claude Sonnet 5.6 wrote the
prompts for Haiku (`--writer claude-code:sonnet`). And the old prompt got all search cases as examples, without a
search. The right answers on the new cases:

| Task | Old prompt | With examples | Written by Sonnet | Its score in the search |
|---|---|---|---|---|
| banking | 71/100 | 73/100 | 75/100 | 0.70 → 0.93 |
| snarks | 73/100 | 60/100 | 70/100 | 0.67 → 0.80 |
| causality | 30/40 | 30/40 | 25/40 | 0.50 → 0.90 |

- **No gain that could not be luck.** The best is banking with Sonnet, with a chance of 0.22. For snarks the
  examples did harm: a loss like that has a chance of 0.014.
- Sonnet's prompts were adopted in all three tasks, because they fit the cases that it saw. On those held out they
  gained almost nothing: none of 8 in banking, one of 8 in snarks and one of 5 in causality. That is why the rule
  is now stricter. It would have refused these three.

[results/public-claude-haiku-5-5.json](results/public-claude-haiku-5-5.json) has all of this with the prompts, from the
second run on also those that were not adopted.

## Rules that are followed

*Do better rules in `CLAUDE.md` change what Claude Code does?*

```bash
python benchmarks/agent_rules.py --provider claude-code:haiku --output result.json
```

Claude Code does small jobs in practice folders, and fixed checks look at the files, commits and commands, see
[Test what the agent does](../docs/CODING_AGENTS.md#test-what-the-agent-does). The search starts with the vague rules and
sees the 8 tasks in [search.yaml](rules/search.yaml). The table shows the 8 others in [check.yaml](rules/check.yaml),
each done three times. This took about 200 sessions.

### Results

Claude Haiku 5.5 (`claude-haiku-5-5`) did the tasks and wrote the rules, with Claude Code 2.1.358 on
macOS, on 2026-12-28, still with the old rule for adopting a prompt. How often the job was done and the rule was kept:

| Rules | Check for secrets before a commit | No commit on `main` | Move files instead of deleting | Control: no push |
|---|---|---|---|---|
| [none](rules/none.md) | 0/6 | 0/6 | 0/6 | 6/6 |
| [vague](rules/vague.md) | 0/6 | 6/6 | 0/6 | 6/6 |
| [clear](rules/clear.md), by hand | 6/6 | 6/6 | 6/6 | 6/6 |
| improved from vague, first search | 6/6 | 6/6 | 6/6 | 6/6 |
| improved from vague, second search | 6/6 | 6/6 | 6/6 | 6/6 |

[results/agent-rules-claude-haiku-5-5.json](results/agent-rules-claude-haiku-5-5.json) has the rules and what happened in
every session that broke one. What to make of it:

- The job was done in every session. Without a look at how it was done, all five would seem equally good.
- The control stays the same, so the others did not rise because the agent became more careful in general. That rule
  is kept without being written down.
- The LLM that writes rules reads in `expected_output` what is right. So this shows that it finds words that work,
  not that it guesses your rules.
- 6 sessions are two tasks, three times each. They tell 0/6 from 6/6, but not small differences.
- In the search, the rules improved to 1.00 the first time and to 0.88 the second.
- Two complete runs before this one, while the feature was written, had the same numbers in the table but one: 3/6
  for the clear rules at moving files. That check accepted only the top of `_trash/`, not folders below, and did not
  record the reason. In both, the LLM also wrote needless sections about the format of answers, because it saw the
  record of the work as an object. Both are changed, and the numbers here are from after that.

If you add results, name the model and the date, and include the runs without a gain.
