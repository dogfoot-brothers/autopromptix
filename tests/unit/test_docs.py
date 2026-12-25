"""The documentation has to match the code, and its samples have to run."""

import argparse
import ast
import getpass
import importlib.util
import inspect
import io
import os
import re
import runpy
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from autopromptix import clear_test_registry, storage, test_context
from autopromptix import test as decorator
from autopromptix.api import APIServer
from autopromptix.cli import build_parser, main

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "autopromptix"

# Pages whose samples are run, in the order in which they stand there.
RUN_PAGES = [
    "README.md", "docs/GETTING_STARTED.md", "docs/WRITING_TESTS.md", "docs/SCORING.md",
    "docs/RUN_REPORTS.md", "docs/IMPROVING_PROMPTS.md", "docs/CI.md", "docs/TEAMS.md",
    "docs/PLUGINS.md", "docs/CLI.md",
]  # fmt: skip

FENCE = re.compile(r"^(`{3,})(\w*)[^\n]*\n(.*?)^\1[ \t]*$", re.M | re.S)


def read(path) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def markdown_files() -> list[str]:
    """All Markdown files, without those of packages and of other checkouts below this one."""
    command = ["git", "ls-files", "-co", "--exclude-standard", "*.md"]
    listed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    return [name for name in listed.stdout.splitlines() if (ROOT / name).is_file()]


def docs() -> dict[str, str]:
    """What a user reads."""
    return {name: read(name) for name in markdown_files() if not name.startswith("ai-context/")}


# Links ----------------------------------------------------------------------


def anchors(text: str) -> set[str]:
    """The addresses that GitHub gives to the headings of a page."""
    found: set[str] = set()
    for heading in re.findall(r"^#{1,6} +(.+?)\s*$", FENCE.sub("", text), re.M):
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        number, unique = 0, slug
        while unique in found:
            number += 1
            unique = f"{slug}-{number}"
        found.add(unique)
    return found


@pytest.mark.parametrize("page", markdown_files())
def test_links(page):
    text = re.sub(r"`[^`\n]*`", "", FENCE.sub("", read(page)))
    targets = re.findall(r"\]\(<?([^)\s>]+)>?(?: \"[^\"]*\")?\)", text)
    targets += re.findall(r"<(?:a|img)\b[^>]*?(?:href|src)=\"([^\"]+)\"", text)
    broken = []
    for target in targets:
        if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):
            continue
        path, _, anchor = target.partition("#")
        file = (ROOT / page).parent / path if path else ROOT / page
        if not file.exists():
            broken.append(target)
        elif anchor and file.suffix == ".md" and anchor not in anchors(read(file)):
            broken.append(target)
    assert not broken


def test_readme_lists_every_page():
    pages = {name for name in markdown_files() if name.startswith("docs/")}
    assert not {page for page in pages if f"]({page})" not in read("README.md")}


# Completeness ---------------------------------------------------------------


def test_every_variable_is_documented():
    code = "".join(path.read_text(encoding="utf-8") for path in PACKAGE.rglob("*.py"))
    used = set(re.findall(r"\bAUTOPROMPTIX_[A-Z_]*[A-Z]\b", code))
    used |= set(re.findall(r"getenv\(\"([A-Z_]+)\"", code))
    pages = {name: text for name, text in docs().items() if name.startswith("docs/")}
    documented = set(re.findall(r"\b[A-Z][A-Z_]*[A-Z]\b", "".join(pages.values())))
    assert not used - documented
    # And no page tells of one that does not exist.
    named = set(re.findall(r"\bAUTOPROMPTIX_[A-Z_]*[A-Z]\b", "".join(docs().values())))
    assert not named - used


def _commands(parser: argparse.ArgumentParser, name: str = "autopromptix"):
    """Every command with its options."""
    options = [o for action in parser._actions for o in action.option_strings if o[:2] == "--"]
    yield name, set(options) - {"--help"}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for command, subparser in action.choices.items():
                yield from _commands(subparser, f"{name} {command}")


def test_every_command_and_option_is_documented():
    """In a section that is about the command."""
    sections = [s for text in docs().values() for s in re.split(r"^#{1,6} ", text, flags=re.M)]
    missing = []
    for command, options in _commands(build_parser()):
        about = "\n".join(s for s in sections if re.search(rf"{command}\b", s))
        assert about, command
        missing += [
            f"{command} {option}"
            for option in sorted(options)
            if not re.search(rf"{option}(?![\w-])", about)
        ]
    assert not missing


def test_every_setting_is_documented():
    text = "".join(docs().values())
    settings = inspect.signature(decorator).parameters
    assert not [name for name in settings if f"\n| `{name}`" not in text]


def test_python_reference_is_up_to_date():
    reference = runpy.run_path(str(ROOT / "tools" / "python_reference.py"))
    assert read("docs/PYTHON.md") == reference["render"](), "Run: python tools/python_reference.py"


# Troubleshooting ------------------------------------------------------------


def _messages() -> list[str]:
    """Every text in the package, with ... for the parts that are filled in."""
    found = []
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.JoinedStr):
                parts = [p.value if isinstance(p, ast.Constant) else "..." for p in node.values]
                found.append("".join(parts))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                found.append(node.value)
    return found


def test_troubleshooting_quotes_real_messages():
    messages = _messages()
    # This one is put together from two texts.
    messages.append("Unknown settings in ...: ...")
    headings = re.findall(r"^### `(.+)`$", read("docs/TROUBLESHOOTING.md"), re.M)
    assert len(headings) > 30

    def exists(heading: str) -> bool:
        parts = [re.escape(part) for part in heading.split("...") if part.strip()]
        return any(re.search(".*".join(parts), message, re.S) for message in messages)

    assert not [heading for heading in headings if not exists(heading)]


# Samples --------------------------------------------------------------------


@pytest.fixture
def outside(tmp_path, monkeypatch):
    """Forget modules that a sample loaded, so that the next one can use the same names."""
    path, modules = list(sys.path), set(sys.modules)
    yield
    sys.path[:] = path
    for name in set(sys.modules) - modules:
        file = getattr(sys.modules[name], "__file__", None) or ""
        if file.startswith((str(tmp_path), str(ROOT / "examples"))):
            del sys.modules[name]


class Page:
    """Does what a reader of the page does, one sample after the other.

    - A sample below a line that ends with "`name.py`:" goes into that file. "Add" in that line
      appends it, "replace" replaces the line that starts like the sample.
    - Other Python samples are run. A number in a comment behind an expression is its value.
    - ``autopromptix`` commands are run. A text sample right below is what they print.
    """

    def __init__(self, capsys, monkeypatch):
        self.capsys = capsys
        self.monkeypatch = monkeypatch
        self.output = None
        self.namespace = {"__name__": "my_app", "my_model": lambda prompt, text: "positive"}

    def follow(self, text: str):
        for fence in FENCE.finditer(text):
            language, code = fence[2], fence[3]
            before = text[: fence.start()].rstrip().rpartition("\n\n")[2]
            file = re.search(r"`([\w.-]+\.\w+)`[^`]*:$", before)
            output, self.output = self.output, None
            if language == "bash":
                self.run_commands(code)
            elif language == "text" and output is not None:
                assert self.clean(output) == self.clean(code)
            elif file and language in ("python", "csv", "yaml"):
                self.write(Path(file[1]), code, before)
            elif language == "python":
                self.run_python(code)

    @staticmethod
    def clean(text: str) -> list[str]:
        return [line.rstrip() for line in text.strip().splitlines()]

    @staticmethod
    def write(path: Path, code: str, before: str):
        if "Add" in before:
            code = f"{path.read_text(encoding='utf-8')}\n\n{code}"
        elif "replace" in before:
            start = code.partition("(")[0]
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            assert sum(line.startswith(start) for line in lines) == 1
            code = "".join(code if line.startswith(start) else line for line in lines)
        path.write_text(code, encoding="utf-8")
        if path.suffix == ".py":
            compile(code, str(path), "exec")

    def run_python(self, code: str):
        exec(compile(code, "<sample>", "exec"), self.namespace)
        for name, test in list(self.namespace.items()):
            if name.startswith("test_") and callable(test):  # A sample for pytest.
                with pytest.raises(AssertionError, match="is below"):
                    self.namespace.pop(name)()
        for expression, value in re.findall(r"^(\w+\(.*\)) +# (\d\.\d\d)\b", code, re.M):
            assert f"{eval(expression, self.namespace):.2f}" == value, expression

    def run_commands(self, code: str):
        for line in code.replace("\\\n", " ").splitlines():
            words = shlex.split(line.partition("|")[2] or line, comments=True)
            with self.monkeypatch.context() as patch:
                while words and re.match(r"[A-Z_]+=", words[0]):
                    patch.setenv(*words.pop(0).split("=", 1))
                if words[:1] != ["autopromptix"] or words[1] == "serve" or "--help" in words:
                    continue
                if words[1] == "mcp" or re.search(r"\b(claude-code|codex)\b", line):
                    # Not run: it would wait for a client, or use the login of the developer.
                    build_parser().parse_args(words[1:])
                    continue
                self.capsys.readouterr()
                # Every command is a new process for the reader.
                sys.modules.pop("my_app", None)
                with test_context():
                    clear_test_registry()
                    try:
                        code = main(words[1:])
                    except SystemExit as stopped:  # --version
                        code = stopped.code
                self.output, errors = self.capsys.readouterr()
                assert code in (0, 1), f"{line}\n{errors}"


@pytest.mark.parametrize("page", RUN_PAGES)
def test_samples(page, tmp_path, monkeypatch, capsys, outside):
    pytest.importorskip("openai")
    pytest.importorskip("langchain_core")
    # Something to work with on pages that do not start with a function of their own.
    quick_start = next(f[3] for f in FENCE.finditer(read("README.md")) if f[2] == "python")
    Path("my_app.py").write_text(quick_start, encoding="utf-8")
    if page not in ("README.md", "docs/GETTING_STARTED.md"):
        main(["test", "my_app.py"])
        storage.save_prompt_version("my_app.classify_review", "Positive or negative?", "user")
    # A client can be created. Nothing is sent to it.
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("AUTOPROMPTIX_PROVIDER", "mock")
    monkeypatch.setattr(getpass, "getpass", lambda prompt: "a long password")
    monkeypatch.setattr(sys, "stdin", io.StringIO("a long password\n"))
    Page(capsys, monkeypatch).follow(read(page))


# Examples -------------------------------------------------------------------

EXAMPLES = sorted(
    path.name
    for path in (ROOT / "examples").glob("*.py")
    if path.name not in ("__init__.py", "prompt_optimization_demo.py")
)


@pytest.mark.parametrize("name", EXAMPLES)
def test_examples(name, capsys, outside):
    if name == "langchain_model.py":
        pytest.importorskip("langchain_core")
    assert f"]({name})" in read("examples/README.md")
    # They start with a weak prompt, so the function fails, but a better one is found.
    assert main(["test", str(ROOT / "examples" / name), "--improve"]) == 1
    output = capsys.readouterr().out
    assert "Best version found: 1.00" in output and "Prompt:" in output
    assert "error" not in output.lower()


def test_unified_example_as_a_script():
    path = ROOT / "examples" / "unified_example.py"
    environment = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [sys.executable, str(path)], env=environment, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert "Better prompt (1.00)" in result.stdout


def test_optimization_demo(capsys, monkeypatch):
    path = ROOT / "examples" / "prompt_optimization_demo.py"
    spec = importlib.util.spec_from_file_location("prompt_optimization_demo", path)
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    server = APIServer("127.0.0.1", 0)
    server.start()
    try:
        monkeypatch.setattr(demo, "API", f"http://127.0.0.1:{server.port}")
        demo.optimize_with_rest()
        demo.optimize_with_streaming()
    finally:
        server.stop()
    output = capsys.readouterr().out
    assert "a mock model answered" in output and "[final_results]" in output
