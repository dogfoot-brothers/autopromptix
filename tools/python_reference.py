"""Writes docs/PYTHON.md, the Python reference, from the docstrings in the package.

    python tools/python_reference.py

A test fails when the file no longer matches the code. The sections are the comments in
``__all__`` of ``autopromptix/core/__init__.py``.
"""

import ast
import inspect
import re
import sys
import textwrap
from dataclasses import is_dataclass
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs" / "PYTHON.md"

HEAD = """\
<!-- Written by tools/python_reference.py from the docstrings. Change those, then run it again. -->

# Python reference

Everything here can be imported from `autopromptix`, and from `autopromptix.core` just as well:

```python
from autopromptix import autopromptix, test_runner, use_prompt
```

The names on this page are the public ones. Others can change without notice.
"""

INTRODUCTIONS = {
    "Decorators": (
        "`autopromptix.test` is the same function as `test`. [Writing tests](WRITING_TESTS.md) "
        "explains how to use it."
    ),
    "Older decorator names": "They still work. New code should use `@autopromptix.test(...)`.",
    "Shared instances": (
        "Ready to use, with the settings in the [configuration](CONFIGURATION.md). They touch the "
        "disk on first use, not on import."
    ),
    "Scoring": "All scores are between 0 and 1. [Scoring](SCORING.md) helps to choose.",
    "Plugins": "[Writing a plugin](PLUGINS.md) has examples.",
}


def sections() -> dict[str, list[str]]:
    """The public names by the comment above them in ``__all__``."""
    source = (ROOT / "autopromptix/core/__init__.py").read_text(encoding="utf-8")
    found: dict[str, list[str]] = {}
    title = "Other"
    for line in source.split("__all__ = [", 1)[1].splitlines():
        line = line.strip()
        if line.startswith("#"):
            title = line.lstrip("# ")
        elif line.startswith('"'):
            found.setdefault(title, []).append(line.strip('",'))
    return found


def _tree(item: Any) -> Any:
    """The syntax tree of a function or class. It shows the code as it was written."""
    return ast.parse(textwrap.dedent(inspect.getsource(item))).body[0]


def _parameters(function: ast.FunctionDef, skip_first: bool) -> list[str]:
    arguments = function.args
    positional = [*arguments.posonlyargs, *arguments.args]
    defaults = [None] * (len(positional) - len(arguments.defaults)) + list(arguments.defaults)

    def show(argument: ast.arg, default: Optional[ast.expr], prefix: str = "") -> str:
        text = prefix + argument.arg
        if argument.annotation:
            text += f": {ast.unparse(argument.annotation)}"
        if default:
            text += f"{' = ' if argument.annotation else '='}{ast.unparse(default)}"
        return text

    shown = [show(*pair) for pair in zip(positional, defaults)][int(skip_first):]
    if arguments.vararg:
        shown.append(show(arguments.vararg, None, "*"))
    elif arguments.kwonlyargs:
        shown.append("*")
    shown += [show(*pair) for pair in zip(arguments.kwonlyargs, arguments.kw_defaults)]
    if arguments.kwarg:
        shown.append(show(arguments.kwarg, None, "**"))
    return shown


def signature(name: str, function: Any, method: bool = False) -> str:
    tree = _tree(function)
    static = any(getattr(d, "id", "") == "staticmethod" for d in tree.decorator_list)
    parameters = _parameters(tree, skip_first=method and not static)
    result = f" -> {ast.unparse(tree.returns)}" if tree.returns else ""
    prefix = "async " if isinstance(tree, ast.AsyncFunctionDef) else ""
    line = f"{prefix}{name}({', '.join(parameters)}){result}"
    if len(line) <= 88 or method:
        return line
    return f"{prefix}{name}(\n" + "".join(f"    {p},\n" for p in parameters) + f"){result}"


def _inline(text: str) -> str:
    text = re.sub(r":(?:func|meth):`~?([^`]+)`", r"``\1()``", text)
    text = re.sub(r":class:`~?([^`]+)`", lambda m: f"``{m[1].rpartition('.')[2]}``", text)
    return re.sub(r"``([^`]+)``", r"`\1`", text)


def documentation(item: Any) -> str:
    """The docstring as Markdown."""
    text = _inline(inspect.getdoc(item) or "")
    blocks = []
    for block in text.split("\n\n"):
        head, _, rest = block.partition("\n")
        if head != "Args:":
            blocks.append(" ".join(block.split()))
            continue
        # One bullet for each argument. Its further lines are indented deeper.
        entries = re.split(r"\n(?=\S)", textwrap.dedent(rest))
        bullets = []
        for entry in entries:
            name, _, explanation = " ".join(entry.split()).partition(": ")
            bullets.append(f"- `{name}`: {explanation}")
        blocks.append("\n".join(bullets))
    return "\n\n".join(blocks)


def _fields(cls: type) -> list[str]:
    """The fields of a dataclass, with the comments behind them."""
    source = textwrap.dedent(inspect.getsource(cls))
    lines = source.splitlines()
    shown = []
    for node in ast.parse(source).body[0].body:
        if isinstance(node, ast.AnnAssign):
            field = f"- `{node.target.id}: {ast.unparse(node.annotation)}`"
            comment = lines[node.lineno - 1].partition("  # ")[2]
            shown.append(field + (f": {comment.lstrip('. ')}" if comment else ""))
    return shown


def _members(cls: type) -> list[str]:
    """What a class adds to its base classes."""
    shown = []
    for name, member in vars(cls).items():
        inherited = any(hasattr(base, name) for base in cls.__mro__[1:])
        if name.startswith("_") or inherited:
            continue
        if isinstance(member, property):
            line = f"- `{name}`"
        elif inspect.isfunction(inspect.unwrap(getattr(member, "__func__", member))):
            member = getattr(member, "__func__", member)
            line = f"- `{signature(name, member, method=True)}`"
        else:
            continue
        text = documentation(member)
        if text:
            # A longer docstring continues inside the bullet.
            line += ": " + text.replace("\n\n", "\n\n    ").replace("\n- ", "\n    - ")
            if "\n" in line:
                line += "\n"  # MkDocs needs an empty line before the next bullet.
        shown.append(line)
    return shown


def describe(name: str, item: Any) -> str:
    parts = [f"### `{name}`"]
    if item.__name__ != name:
        return f"{parts[0]}\n\nAnother name for [`{item.__name__}`](#{item.__name__.lower()})."
    if not inspect.isclass(item):
        parts += [f"```python\n{signature(name, item)}\n```", documentation(item)]
    else:
        if is_dataclass(item):
            parts += [documentation(item), "\n".join(_fields(item))]
        else:
            constructor = item.__dict__.get("__init__")
            line = f"{name}()"
            if constructor:
                line = signature(name, constructor, method=True)
            parts += [f"```python\n{line}\n```", documentation(item)]
        parts.append("\n".join(_members(item)))
    return "\n\n".join(part for part in parts if part)


def render() -> str:
    from autopromptix import core

    parts = [HEAD.rstrip()]
    for title, names in sections().items():
        parts.append(f"## {title}")
        if title in INTRODUCTIONS:
            parts.append(INTRODUCTIONS[title])
        instances = []
        for name in names:
            item = getattr(core, name)
            if inspect.isclass(item) or inspect.isfunction(item):
                parts.append(describe(name, item))
            else:
                instances.append((name, type(item)))
        for name, cls in instances:
            if cls.__name__ in core.__all__:
                link = f"[`{cls.__name__}`](#{cls.__name__.lower()})"
                parts.append(f"- `{name}`: {link}")
            else:
                parts += [f"`{name}` offers:", "\n".join(_members(cls))]
    text = "\n\n".join(parts) + "\n"
    return re.sub(r"(?m)^(- `\w+`: \[.*)\n\n(?=- `\w+`: \[)", r"\1\n", text)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    TARGET.write_text(render(), encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET}")
