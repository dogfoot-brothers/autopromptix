---
name: Bug Report
about: Create a report to help us improve AutoPromptix
title: '[BUG] '
labels: bug
assignees: ''
---

<!-- Many messages are explained in https://github.com/dogfoot-brothers/autopromptix/blob/dev/docs/TROUBLESHOOTING.md -->

## Bug Description

<!-- A clear and concise description of what the bug is -->

## Environment

**System Information:**
- OS: [e.g., Windows 10, macOS 12, Ubuntu 20.04]
- Python version: [e.g., 3.13.1]
- AutoPromptix version: [output of `autopromptix --version`]
- LLM provider and model: [e.g., OpenAI gpt-4o-mini, or none]
- Browser (for dashboard issues): [e.g., Chrome 96, Firefox 95]

**Dependencies:**
- Flask version (if dashboard related): 
- Node.js version (if frontend related):
- Other relevant packages:

## Steps to Reproduce

1. 
2. 
3. 
4. 

## Expected Behavior

<!-- A clear description of what you expected to happen -->

## Actual Behavior

<!-- A clear description of what actually happened -->

## Code Sample

<!-- Provide a minimal reproducible example -->

```python
# Your code here
from autopromptix import autopromptix

@autopromptix.test(test_cases=[("input", "expected output")])
def my_function(input_text: str) -> str:
    return f"Processed: {input_text}"

# Steps that cause the bug
```

## Error Output

<!-- If applicable, add the full error traceback -->

```
Paste the complete error message here
```

## Screenshots

<!-- If applicable, add screenshots to help explain your problem -->

## Additional Context

<!-- Add any other context about the problem here -->

## Possible Solution

<!-- If you have an idea of how to fix this, please describe it -->

## Workaround

<!-- If you found a temporary workaround, please describe it -->