"""An MCP server, so that Claude Code, Codex and others can measure and improve prompts.

It speaks over standard input and output and never changes a file: the coding agent that asked
edits the prompt itself, where the person sees it.
"""

import threading
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Optional, Union

from .core import get_provider, get_test_registry, test_runner
from .core.prompt_files import PromptFile
from .core.reports import describe_held_out, describe_usage, prompt_diff
from .core.test_data_pool import load_cases
from .core.test_runner import BASELINE, TestRunReport, better_prompt
from .core.values import to_text
from .version import __version__

INSTRUCTIONS = """\
AutoPromptix measures prompts on test cases, so that a change of a prompt is not a guess.

To improve a prompt file (CLAUDE.md, AGENTS.md, a skill, any text file with a system prompt):
1. Collect 20 or more different cases with the user, also ones that go wrong now: real inputs, and
   what a good answer contains.
2. measure_prompt shows the score now and which cases fail.
3. Either improve_prompt lets an LLM write and measure better versions, or you write some and
   give them to measure_prompt in `prompts`.
4. Show the user the difference and the scores, also those on the held-out cases, before you edit
   the file. Do not copy test cases into the prompt.

Each case calls an LLM, for every version. Say so before you start a large run.
For functions with the @autopromptix.test decorator use list_functions and test_function."""

MAX_FAILURES = 10


def _shorten(value: Any, limit: int = 600) -> Optional[str]:
    text = to_text(value)
    return text if text is None or len(text) <= limit else text[:limit] + " [shortened]"


def summary(report: TestRunReport) -> dict[str, Any]:
    """What an agent needs from a run report, without the results of every version."""
    stored, better = report.to_dict(), better_prompt(report.to_dict())
    hidden = set(report.held_out["cases"]) if report.held_out else set()
    failed = [r for r in report.results if r.prompt_version == BASELINE and not r.passed]
    return {
        "run_id": report.run_id,
        "function_id": report.function_id,
        "passed": report.passed,
        "score": report.initial_score,
        "target_score": report.target_score,
        "case_count": report.case_count,
        "scored_by": sorted({r.metadata.get("scoring") for r in report.results} - {None}),
        "best_score": report.best_score,
        "better_prompt": better,
        "difference": prompt_diff(report.initial_prompt or "", better) if better else None,
        "held_out": describe_held_out(stored) or None,
        "versions": [
            {key: v[key] for key in ("version", "score", "passed_cases", "confirmed", "overfitted")}
            for v in report.versions
        ],
        # Whoever reads this may write the next prompt, so it must not learn the held-out cases.
        "failed_cases": [
            {
                "case": r.test_name,
                "input": _shorten(r.input),
                "expected": _shorten(r.expected_output),
                "actual": _shorten(r.actual_output),
                "error": r.error,
                "score": r.score,
            }
            for r in failed
            if r.test_name not in hidden
        ][:MAX_FAILURES],
        "failed_count": len(failed),
        "usage": describe_usage(stored) or None,
        "is_mock": report.is_mock,
        "notes": report.notes,
    }


def _inside(path: str) -> Path:
    """A path in the folder of the server. An agent has no business in others."""
    root = Path.cwd().resolve()
    full = (root / path).resolve()
    if not full.is_relative_to(root):
        raise ValueError(f"{path} is not in {root}")
    return full


def _run_file(
    file: str, cases: Union[str, list[Any]], provider: Optional[str], writer: Optional[str],
    scorer: Optional[str], **options,
) -> dict[str, Any]:  # fmt: skip
    if get_provider(provider).is_mock:
        raise ValueError(NO_LLM)
    given = load_cases(str(_inside(cases)) if isinstance(cases, str) else cases)
    function_id = PromptFile.read(_inside(file)).register(given, provider, writer, scorer)
    return summary(test_runner.run(function_id, **options))


NO_LLM = (
    "No LLM is configured. Choose one as provider: claude-code or codex use the login of the "
    "installed command, and openai, anthropic and gemini need an API key in the environment."
)


# The tools. Their docstrings are what the agent reads.


def measure_prompt(
    file: str,
    cases: Union[str, list[Any]],
    prompts: Optional[list[str]] = None,
    provider: Optional[str] = None,
    scorer: Optional[str] = None,
    target_score: Optional[float] = None,
    concurrency: Optional[int] = None,
    repeat: Optional[int] = None,
) -> dict[str, Any]:
    """Measure the prompt in a file on test cases, and optionally other versions of it.

    Nothing is written. A version of `prompts` only wins if it leads again in a second measurement.

    Args:
        file: The prompt, as a path in this project. Front matter is left out.
        cases: Path of a .csv, .json, .jsonl or .yaml file, or a list of objects with "input" and
            "expected_output".
        prompts: Complete other versions of the prompt to compare with the file.
        provider: Who answers: claude-code, codex, openai, anthropic or gemini, also with a model
            like claude-code:haiku. Default: the configured one.
        scorer: similarity (of the words), exact, contains, json (its fields) or llm (grades the
            meaning, one more request for each answer). Default: what fits the expected outputs.
        target_score: Average score to reach, 0 to 1. Default 0.85.
        concurrency: Cases at the same time. Default 1.
        repeat: How often to run each case. Default 1.
    """
    return _run_file(
        file, cases, provider, None, scorer, prompts=prompts, auto_improve=False,
        target_score=target_score, concurrency=concurrency, repeat=repeat,
    )  # fmt: skip


def improve_prompt(
    file: str,
    cases: Union[str, list[Any]],
    provider: Optional[str] = None,
    writer: Optional[str] = None,
    scorer: Optional[str] = None,
    target_score: Optional[float] = None,
    max_iterations: int = 5,
    concurrency: Optional[int] = None,
) -> dict[str, Any]:
    """Let an LLM write better versions of the prompt in a file, and measure each of them.

    Nothing is written: `better_prompt` in the result is a proposal, and null if none was better.
    From 8 cases on, half of them are hidden from the LLM. A version is only better if it clearly
    gains on those too, so there have to be several cases that fail now, better ten than four.

    Args:
        file: The prompt, as a path in this project. Front matter is left out.
        cases: Path of a .csv, .json, .jsonl or .yaml file, or a list of objects with "input" and
            "expected_output".
        provider: Who answers the cases: claude-code, codex, openai, anthropic or gemini, also with
            a model like claude-code:haiku. Default: the configured one.
        writer: Who writes the prompts and grades. Default: the provider.
        scorer: similarity (of the words), exact, contains, json (its fields) or llm (grades the
            meaning, one more request for each answer). Default: what fits the expected outputs.
        target_score: Average score to reach, 0 to 1. Default 0.85.
        max_iterations: Most versions, including the one in the file.
        concurrency: Cases at the same time. Default 1.
    """
    return _run_file(
        file, cases, provider, writer, scorer, auto_improve=True, target_score=target_score,
        max_iterations=max_iterations, concurrency=concurrency,
    )  # fmt: skip


def list_functions() -> list[dict[str, Any]]:
    """The functions with a test decorator that this server has loaded, with their prompts."""
    return [
        {
            "function_id": function_id,
            "description": entry["metadata"].get("description", ""),
            "prompt": test_runner.current_prompt(function_id),
        }
        for function_id, entry in list(get_test_registry().items())
    ]


def test_function(
    function_id: str,
    improve: bool = False,
    prompts: Optional[list[str]] = None,
    max_iterations: Optional[int] = None,
) -> dict[str, Any]:
    """Test a function of list_functions on its own cases.

    Args:
        function_id: Its full id.
        improve: Also let an LLM write better prompts and measure them.
        prompts: Complete other prompts to compare with the one in the code.
        max_iterations: Most versions with `improve`.
    """
    if function_id not in get_test_registry():
        raise ValueError(f"No such function: {function_id}. list_functions shows them.")
    return summary(
        test_runner.run(
            function_id, auto_improve=improve, prompts=prompts, max_iterations=max_iterations
        )
    )


test_function.__test__ = False  # Not a test of pytest.

TOOLS = (measure_prompt, improve_prompt, list_functions, test_function)


def create_server():
    """The server with all tools. Needs the extra ``mcp``."""
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError as error:
        raise ImportError('The MCP server needs: pip install "autopromptix[mcp]"') from error

    server = MCPServer(
        "autopromptix", instructions=INSTRUCTIONS, version=__version__, log_level="WARNING"
    )
    one_at_a_time = threading.Lock()

    def tool(function: Callable) -> Callable:
        @wraps(function)
        def call(*args, **kwargs):
            try:
                with one_at_a_time:
                    return function(*args, **kwargs)
            except (ImportError, OSError, RuntimeError, TypeError, ValueError) as error:
                # Only the text of this kind of error reaches the agent.
                raise ToolError(str(error)) from error

        return call

    for function in TOOLS:
        server.tool()(tool(function))
    return server
