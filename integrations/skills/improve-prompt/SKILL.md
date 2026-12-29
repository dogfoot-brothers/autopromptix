---
name: improve-prompt
description: Measure and improve a prompt on test cases with AutoPromptix. Use it when somebody wants a better system prompt, CLAUDE.md, AGENTS.md or skill, asks whether a prompt works, or wants to compare versions of a prompt.
---

# Improve a prompt with measurements

Do not rewrite a prompt on a feeling. Measure it, change it, and measure again.

1. **Find the prompt.** It is either a text file, or a Python function with `@autopromptix.test(...)`.
2. **Collect cases.** Ask the user for real inputs and what a good answer contains, or propose some and let
   the user check them. Twenty or more different ones, also those that go wrong now. Save them as YAML:

   ```yaml
   - input: Which command runs the tests?
     expected_output: make check
   ```

3. **Say what it costs.** Every version runs on all cases, and a version that wins runs again. Ten cases and
   five versions are about 50 to 150 requests to a model.
4. **Measure the prompt as it is.** With the MCP tools, call `measure_prompt`. Otherwise:

   ```bash
   autopromptix improve PROMPT_FILE --cases CASES_FILE --provider claude-code --check
   ```

   Use `codex` as the provider to measure with Codex. Free text is graded by an LLM. For short answers in
   longer sentences, add `--scorer contains`.
5. **Improve it.** Call `improve_prompt`, or run the command without `--check`. For functions in Python it is
   `test_function` with `improve`, or `autopromptix test FILE --improve`.
6. **Report.** Show the difference, the score before and after, and the scores on the cases that the LLM did
   not see. Repeat the notes of the run. If nothing was better, say so and keep the prompt.
7. **Change the file only when the user agrees.** Check first that no rule was lost that the cases do not cover.

Never copy inputs or expected answers of the cases into the prompt: the score rises and the prompt is no better.
