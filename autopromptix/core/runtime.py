"""How a test run reaches into a user's function.

A test run has to try different prompts and parameters without editing the
function. Two mechanisms make that possible:

* the function takes a ``system_prompt`` / ``temperature`` / ``top_k`` argument,
  which the runner passes, or
* the function body reads its value through :func:`use_prompt` or
  :func:`use_param`, which return the runner's value during a test and the
  function's own default otherwise.
"""

import ast
import asyncio
import contextvars
import inspect
import textwrap
import threading
from contextlib import contextmanager
from typing import Any, Callable, Optional

_session: contextvars.ContextVar[Optional["Session"]] = contextvars.ContextVar(
    "autopromptix_session", default=None
)

PROMPT_PARAMETERS = ("system_prompt", "prompt", "prompt_template")


class Session:
    """Settings in force for one call, and the values the function asked for."""

    def __init__(
        self,
        overrides: Optional[dict] = None,
        defaults: Optional[dict] = None,
        testing: Optional[str] = None,
    ):
        # Id of the function that a test run is calling.
        self.testing = testing
        self.overrides = overrides or {}
        self.defaults = defaults or {}
        self.seen: dict[str, Any] = {}
        # Parameters that the function set but the LLM provider does not accept.
        self.ignored: set[str] = set()


@contextmanager
def active(session: Session):
    """Put ``session`` in force inside the ``with`` block."""
    token = _session.set(session)
    try:
        yield
    finally:
        _session.reset(token)


def is_testing(func_id: str) -> bool:
    """Whether a test run is calling this function, and has set and records everything itself."""
    session = _session.get()
    return session is not None and session.testing == func_id


def use_param(name: str, default: Any = None) -> Any:
    """Return the value to use for ``name`` in the current call.

    Order: the value under test, then the decorator's configuration, then
    ``default``.
    """
    session = _session.get()
    if session is None:
        return default
    value = session.overrides.get(name, session.defaults.get(name, default))
    session.seen[name] = value
    return value


def use_prompt(default: str) -> str:
    """Mark ``default`` as the prompt AutoPromptix may test and improve."""
    return use_param("system_prompt", default)


def mark_ignored(name: str):
    """Note that the parameter ``name`` has no effect in the current call."""
    session = _session.get()
    if session is not None:
        session.ignored.add(name)


def run_sync(coroutine) -> Any:
    """Run a coroutine from synchronous code, even inside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)

    outcome: dict[str, Any] = {}
    context = contextvars.copy_context()

    def target():
        try:
            outcome["value"] = context.run(asyncio.run, coroutine)
        except BaseException as error:
            outcome["error"] = error

    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


def call_in_session(func: Callable, args: tuple, kwargs: dict, session: Session) -> Any:
    """Call ``func`` (sync or async) with ``session`` active and return its result.

    The body of a generator only runs when it is read, so its values are
    collected here: joined if they are text, as a list otherwise.
    """
    with active(session):
        result = func(*args, **kwargs)
        if inspect.isawaitable(result):

            async def wait():
                return await result

            result = run_sync(wait())
        if inspect.isasyncgen(result):
            stream = result

            async def collect():
                return [item async for item in stream]

            return join_items(run_sync(collect()))
        return join_items(list(result)) if inspect.isgenerator(result) else result


def join_items(items: list) -> Any:
    """What a generator produced: text if every part is text, a list otherwise."""
    return "".join(items) if items and all(isinstance(i, str) for i in items) else items


def prompt_parameter(func: Callable) -> Optional[str]:
    """Name of the argument that carries the system prompt, if there is one.

    ``prompt`` is often the user's input, so any name other than
    ``system_prompt`` only counts when it has a default string.
    """
    parameters = inspect.signature(func).parameters
    for name in PROMPT_PARAMETERS:
        if name in parameters and (
            name == "system_prompt" or isinstance(parameters[name].default, str)
        ):
            return name
    return None


def _parse_source(func: Callable) -> Optional[ast.AST]:
    try:
        return ast.parse(textwrap.dedent(inspect.getsource(func)))
    except (OSError, TypeError, SyntaxError):
        return None


def find_marked_prompt(func: Callable) -> Optional[str]:
    """The text given to use_prompt() in the function's source.

    None if it is not a string or a module-level constant, or if there are several.
    """
    func = inspect.unwrap(func)
    tree = _parse_source(func)
    if tree is None:
        return None
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        name = getattr(node.func, "id", getattr(node.func, "attr", None))
        if name != "use_prompt":
            continue
        argument = node.args[0]
        value = None
        if isinstance(argument, ast.Constant):
            value = argument.value
        elif isinstance(argument, ast.Name) and argument.id not in func.__code__.co_varnames:
            value = func.__globals__.get(argument.id)
        found.add(value if isinstance(value, str) else None)
    return found.pop() if len(found) == 1 else None


def find_prompt_literal(func: Callable) -> Optional[str]:
    """Find a prompt written as a plain string in the function body.

    Such a prompt can be analysed, but not replaced during a test.
    """
    tree = _parse_source(func)
    if tree is None:
        return None

    def text(node) -> Optional[str]:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if any(n.lower() in PROMPT_PARAMETERS for n in names) and text(node.value):
                return text(node.value)
        elif isinstance(node, ast.keyword):
            if node.arg in ("system", "system_prompt") and text(node.value):
                return text(node.value)
        elif isinstance(node, ast.Dict):
            items = {text(k): text(v) for k, v in zip(node.keys, node.values) if k}
            if items.get("role") == "system" and items.get("content"):
                return items["content"]
    return None
