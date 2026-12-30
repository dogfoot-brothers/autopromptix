"""Prompts that are files, such as CLAUDE.md, AGENTS.md or a skill: test and improve them.

No Python code is needed for that. The file becomes a registered function, so everything that
works for decorated functions works for it as well.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from .coding_agents import CodingAgentProvider
from .decorators import test
from .diagnosis import FREE_TEXT_WORDS
from .llm_integration import ask_llm, get_provider
from .runtime import run_sync, use_prompt
from .scorer import tokenize
from .test_runner import TestRunner
from .values import to_text

# Files that coding agents read by themselves, in addition to their own prompt.
INSTRUCTION_FILES = ("agents.md", "claude.local.md", "claude.md")
# Settings at the start of skills, commands and agents. They are not part of the prompt.
_FRONT_MATTER = re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*\n\s*", re.DOTALL)


def fitting_scorer(cases: list[Any]) -> str:
    """The scorer for these expected outputs, if nobody chose one.

    Fields are compared one by one. Free text is graded by the LLM, since comparing its words says
    little. Everything else is short, and there the words do.
    """
    expected = [TestRunner._to_case(case, "").expected_output for case in cases]
    if expected and all(isinstance(value, dict) for value in expected):
        return "json"
    texts = [value for value in expected if isinstance(value, str)]
    free = sum(len(tokenize(text)) >= FREE_TEXT_WORDS for text in texts)
    return "llm" if free * 2 >= max(len(expected), 1) else "similarity"


@dataclass
class PromptFile:
    """The prompt in a text file, and what surrounds it."""

    path: Path
    content: bytes
    before: str  # Front matter. It stays as it is.
    prompt: str

    @classmethod
    def read(cls, path: Any) -> "PromptFile":
        """Read a file. Raises ValueError if it has no prompt."""
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        content = path.read_bytes()
        try:
            text = content.decode("utf-8-sig").replace("\r\n", "\n")
        except UnicodeDecodeError:
            raise ValueError(f"{path} is not a text file in UTF-8") from None
        settings = _FRONT_MATTER.match(text)
        before = settings.group() if settings else ""
        prompt = text[len(before):].strip()  # fmt: skip
        if not prompt:
            raise ValueError(f"{path} contains no prompt")
        return cls(path, content, before, prompt)

    def write(self, prompt: str):
        """Replace the prompt in the file, unless somebody changed the file in the meantime."""
        if self.path.read_bytes() != self.content:
            raise ValueError(f"{self.path} was changed during the test, so it was not overwritten")
        text = f"{self.before}{prompt.strip()}\n"
        if b"\r\n" in self.content:
            text = text.replace("\n", "\r\n")
        mark = b"\xef\xbb\xbf" if self.content.startswith(b"\xef\xbb\xbf") else b""
        self.content = mark + text.encode()
        self.path.write_bytes(self.content)
        self.prompt = prompt.strip()

    @property
    def is_instructions(self) -> bool:
        """Whether coding agents read the file by themselves."""
        return self.path.name.lower() in INSTRUCTION_FILES

    def name_function(self, function: Callable, ending: str = ""):
        """Name the function that stands for the file after its place."""
        try:
            place = self.path.resolve().relative_to(Path.cwd().resolve())
        except ValueError:
            place = Path(self.path.name)
        function.__module__ = "prompt_files"
        function.__qualname__ = re.sub(r"\W+", "_", place.as_posix()).strip("_") + ending
        function.__doc__ = f"The prompt in {place.as_posix()}"

    def register(
        self,
        cases: list[Any],
        provider: Optional[str] = None,
        writer: Optional[str] = None,
        scorer: Optional[str] = None,
    ) -> str:
        """Make the file a testable function and return its id.

        Without a ``scorer``, the expected outputs decide, see :func:`fitting_scorer`.

        ``provider`` answers the cases, and ``writer`` writes better prompts and grades: both as
        ``provider`` or ``provider:model``. Claude Code and Codex get a ``CLAUDE.md`` or
        ``AGENTS.md`` as such a file, everything else as the system prompt.
        """
        prompt, as_file = self.prompt, self.is_instructions

        def answer(text):
            model = get_provider(provider)
            options = {}
            if as_file and isinstance(model, CodingAgentProvider):
                options["as_file"] = True
            return run_sync(ask_llm(use_prompt(prompt), to_text(text), provider, **options))

        self.name_function(answer)
        settings = {
            "test_cases": cases,
            "client": writer or provider,
            "scorer": scorer or fitting_scorer(cases),
        }
        return test(**settings)(answer)._autopromptix_id
