# Examples

Every example works without an API key: a few lines of code then play the model. With
`OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` in the environment or in `.env`, a real model
answers, and the scores and prompts will differ.

Run one from the top folder of the repository:

```bash
autopromptix test examples/classifier.py --improve
```

| Example | Shows |
|---|---|
| [unified_example.py](unified_example.py) | The whole loop in one file, also as a script: `python examples/unified_example.py` |
| [classifier.py](classifier.py) | Labels, a scorer that demands equality, and cases that the search never sees |
| [structured_output.py](structured_output.py) | JSON as output, scored field by field |
| [openai_function.py](openai_function.py) | A function that calls the OpenAI package itself |
| [anthropic_function.py](anthropic_function.py) | A function that calls the Anthropic package itself |
| [langchain_model.py](langchain_model.py) | A LangChain chat model. Needs the extra `langchain` |
| [cases_from_file.py](cases_from_file.py) | Test cases from [a CSV file](support_tickets.csv) |
| [prompt_optimization_demo.py](prompt_optimization_demo.py) | The prompt optimizer over REST and Socket.IO. Needs a running server, see the top of the file |

The functions fail their test on purpose: they start with a weak prompt, so that `--improve` has
something to find.
