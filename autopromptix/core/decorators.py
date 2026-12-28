"""Decorators that register functions for testing and log their calls."""

import functools
import inspect
import json
import logging
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Optional, Union

from .runtime import Session, active, find_prompt_literal, is_testing, join_items
from .storage import describe_arguments
from .usage import calling
from .values import check_known

logger = logging.getLogger(__name__)

# function id -> {'function': callable, 'metadata': dict, 'wrapper': callable}
_test_registry: dict[str, dict[str, Any]] = {}

# Metadata that use_param() can read in an ordinary call.
_RUNTIME_SETTINGS = ("role", "temperature", "max_tokens", "top_k")

TEST_TYPES = ("basic", "system_prompt", "temperature", "top_k")
MAX_CONCURRENCY = 64
MAX_REPEAT = 20


def _get_storage():
    from . import storage

    return storage


def runtime_defaults(metadata: dict[str, Any]) -> dict[str, Any]:
    """Decorator settings that use_param() and use_prompt() return by default."""
    defaults = {k: metadata[k] for k in _RUNTIME_SETTINGS if k in metadata}
    if metadata.get("prompt"):
        defaults["system_prompt"] = metadata["prompt"]
    return defaults


class _Call:
    """One call of a registered function: applies the decorator's settings and logs how it went.

    A generator or coroutine does its work after the call has returned. It is followed to its
    end, with the settings in force only while the function's own code runs.
    """

    # A stream can be endless. The log keeps its beginning.
    MAX_ITEMS = 1000

    def __init__(self, func_id: str, metadata: dict[str, Any], args: tuple, kwargs: dict):
        self._id, self._args, self._kwargs = func_id, args, kwargs
        # Now, because the function may change them, for example add to a list of messages.
        try:
            self._arguments = describe_arguments(args, kwargs)
        except Exception:  # _log() fails for the same reason and says so.
            self._arguments = None
        self._session = Session(defaults=runtime_defaults(metadata))
        self._seconds = 0.0
        # Tells which LLM calls belong together.
        self._call_id = uuid.uuid4().hex

    @contextmanager
    def _step(self, end: tuple = ()):
        """Run a part of the function. ``end`` are exceptions that only mean it is finished."""
        started = time.perf_counter()
        try:
            with active(self._session), calling(self._id, self._call_id):
                yield
        except Exception as error:
            self._seconds += time.perf_counter() - started
            if not isinstance(error, end):
                self._log(repr(error), False)
            raise
        self._seconds += time.perf_counter() - started

    def _log(self, result: Any, success: bool = True):
        """A storage problem must never break the user's function."""
        try:
            _get_storage().log_execution(
                self._id, self._args, self._kwargs, result, self._seconds, success,
                self._arguments,
            )  # fmt: skip
        except Exception as error:
            logger.warning("Could not record the call to %s: %s", self._id, error)

    def run(self, func: Callable) -> Any:
        with self._step():
            result = func(*self._args, **self._kwargs)
        if inspect.iscoroutine(result):
            return self.wait(result)
        if inspect.isgenerator(result):
            return self._iterate(result)
        if inspect.isasyncgen(result):
            return self._iterate_async(result)
        self._log(result)
        return result

    async def wait(self, coroutine: Any) -> Any:
        with self._step():
            result = await coroutine
        self._log(result)
        return result

    def _iterate(self, generator: Any):
        items: list[Any] = []
        step = functools.partial(next, generator)
        try:
            while True:
                try:
                    with self._step((StopIteration,)):
                        item = step()
                except StopIteration as stop:
                    self._log(join_items(items))
                    return stop.value
                if len(items) < self.MAX_ITEMS:
                    items.append(item)
                try:
                    step = functools.partial(generator.send, (yield item))
                except GeneratorExit:  # The caller has read enough.
                    self._log(join_items(items))
                    raise
                except BaseException as error:
                    step = functools.partial(generator.throw, error)
        finally:
            generator.close()

    async def _iterate_async(self, generator: Any):
        items: list[Any] = []
        step = generator.__anext__
        try:
            while True:
                try:
                    with self._step((StopAsyncIteration,)):
                        item = await step()
                except StopAsyncIteration:
                    self._log(join_items(items))
                    return
                if len(items) < self.MAX_ITEMS:
                    items.append(item)
                try:
                    step = functools.partial(generator.asend, (yield item))
                except GeneratorExit:
                    self._log(join_items(items))
                    raise
                except BaseException as error:
                    step = functools.partial(generator.athrow, error)
        finally:
            await generator.aclose()


def _name(func: Callable) -> str:
    """The function's id. With the class, so that methods of the same name have their own."""
    named = func
    while isinstance(named, functools.partial):
        named = named.func
    if not hasattr(named, "__qualname__"):  # An object with __call__.
        named = type(named)
    return f"{named.__module__}.{named.__qualname__.replace('<locals>.', '')}"


def _register(
    func: Any, metadata: dict[str, Any], defaults: Optional[dict[str, Any]] = None
) -> Any:
    """Add ``func`` to the registry and return the wrapped function.

    Stacked decorators share one registry entry and one wrapper, so a call is
    logged once. Values left at ``None`` never overwrite an earlier decorator's,
    and ``defaults`` only fill what no decorator has set.
    """
    if isinstance(func, (staticmethod, classmethod)):
        return type(func)(_register(func.__func__, metadata, defaults))
    if isinstance(func, type) or not callable(func):
        raise TypeError(
            f"AutoPromptix can only decorate functions and methods, not {func!r}. "
            "For a class, decorate the method to test."
        )
    given = {key: value for key, value in metadata.items() if value is not None}
    check_settings(given)

    func_id = getattr(func, "_autopromptix_id", None)
    if func_id in _test_registry:
        entry = _test_registry[func_id]
        entry["metadata"].update(given)
        for key, value in (defaults or {}).items():
            entry["metadata"].setdefault(key, value)
        if func is not entry["wrapper"]:
            # Another decorator in between belongs to what is tested.
            entry["function"] = func
        return func

    func_id = _name(func)
    entry = {
        "function": func,
        "metadata": {"description": _description(func), **(defaults or {}), **given},
    }
    _test_registry[func_id] = entry

    if inspect.iscoroutinefunction(func):

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            if is_testing(func_id):
                return await func(*args, **kwargs)
            call = _Call(func_id, entry["metadata"], args, kwargs)
            return await call.wait(func(*args, **kwargs))

    else:

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if is_testing(func_id):
                return func(*args, **kwargs)
            return _Call(func_id, entry["metadata"], args, kwargs).run(func)

    wrapper._autopromptix_id = func_id
    entry["wrapper"] = wrapper
    return wrapper


def _description(func: Callable) -> str:
    # The documentation of functools.partial says nothing about the function in it.
    while isinstance(func, functools.partial):
        func = func.func
    return inspect.getdoc(func) or ""


def check_settings(settings: dict[str, Any]):
    """Raise ValueError if a setting can never work, so that it shows at once."""
    test_types = settings.get("test_types") or []
    if isinstance(test_types, str):
        raise ValueError(f"test_types must be a list, for example [{test_types!r}]")
    check_known(test_types, TEST_TYPES, "test types")
    if settings.get("max_iterations", 1) < 1:
        raise ValueError("max_iterations must be at least 1")
    for name, most in (("concurrency", MAX_CONCURRENCY), ("repeat", MAX_REPEAT)):
        value = settings.get(name, 1)
        if not isinstance(value, int) or not 1 <= value <= most:
            raise ValueError(f"{name} must be between 1 and {most}")
    if not 0 <= (settings.get("holdout") or 0) <= 0.5:
        raise ValueError("holdout must be between 0 and 0.5")
    if not 0 <= settings.get("target_score", 0) <= 1:
        raise ValueError("target_score must be between 0 and 1")


def testable(func_id: str) -> Callable:
    """The registered function in a form that a test run can call with the case's input.

    A method also needs its object. Each call gets a new one, made without arguments,
    so that one case leaves nothing behind for the next.
    """
    func = _test_registry[func_id]["function"]
    owner: Any = sys.modules.get(getattr(func, "__module__", None) or "")
    *path, name = getattr(func, "__qualname__", "").split(".")
    for part in path:
        owner = getattr(owner, part, None)
    if not path or not isinstance(owner, type):
        return func
    member = inspect.getattr_static(owner, name, None)
    if isinstance(member, classmethod):
        receiver = lambda: owner  # noqa: E731
    elif inspect.isfunction(member):
        receiver = owner
        try:
            inspect.signature(owner).bind()
        except TypeError:
            raise ValueError(
                f"{func_id} is a method, and {owner.__name__}() needs arguments. Decorate a "
                "function that creates the object and calls the method."
            ) from None
    else:
        return func

    @functools.wraps(func)
    def bound(*args, **kwargs):
        return func(receiver(), *args, **kwargs)

    signature = inspect.signature(func)
    bound.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])
    return bound


testable.__test__ = False


def _load_file(path: str) -> dict[str, Any]:
    """Read a JSON or YAML mapping."""
    text = Path(path).read_text(encoding="utf-8")
    if str(path).endswith((".yaml", ".yml")):
        import yaml

        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a mapping of settings")
    return data


def test(
    expected_output: Optional[str] = None,
    test_types: Optional[list[str]] = None,
    client: Optional[str] = None,
    max_iterations: Optional[int] = None,
    target_score: Optional[float] = None,
    auto_improve: Optional[bool] = None,
    prompt_variations: Optional[list[str]] = None,
    config_file: Optional[str] = None,
    test_cases: Union[list, Callable[[], Any], str, None] = None,
    test_data_pool: Optional[str] = None,
    scorer: Union[Callable[[Any, Any], float], str, None] = None,
    concurrency: Optional[int] = None,
    repeat: Optional[int] = None,
    holdout: Optional[float] = None,
) -> Callable:
    """Register a function for automated testing.

    Args:
        expected_output: Expected text, a path to a file holding it, or one line
            of a file (``./output.txt/@L31``). Used for cases without their own.
        test_types: Extra sweeps: ``system_prompt``, ``temperature``, ``top_k``.
        client: Provider that writes improved prompts (``openai``, ``anthropic``,
            ``gemini``, ``claude-code``, ``codex``, ``mock`` or a plugin's), also with a
            model like ``openai:gpt-4o``. Default: chosen from the available API keys.
        max_iterations: Most prompt versions to try (default 10).
        target_score: Stop improving at this average score (default 0.85).
        auto_improve: Whether a run may try improved prompts (default True).
        prompt_variations: Complete alternative prompts to try.
        config_file: JSON or YAML file with any of these settings. Its values win.
        test_cases: A list, a function that returns one, or a CSV, JSON, JSON Lines
            or YAML file. It holds inputs, ``(input, expected)`` pairs, or dicts with ``input``
            and ``expected_output``. A dict input is passed as keyword arguments.
            Any list counts as a pair, so write a list input as ``{"input": [...]}``.
        test_data_pool: Pool to take cases from (default: one named like the
            function, if it exists).
        scorer: ``scorer(output, expected) -> 0..1``, or a name: ``"exact"``,
            ``"contains"``, ``"json"`` for its fields, ``"llm"`` to have the provider
            grade each output, or the one of a plugin.
        concurrency: Cases to run at the same time (default 1). The function must
            then be safe to call from several threads.
        repeat: How often to run each case (default 1). Its score is the average.
        holdout: Share of the cases, up to 0.5, that an LLM does not see when it writes
            a better prompt. They show whether the prompt also helps with other cases.
            Default: 0.25 from 8 cases on, else 0.
    """
    if callable(expected_output):  # @autopromptix.test without parentheses
        return test()(expected_output)
    settings = {
        "expected_output": expected_output,
        "test_types": test_types,
        "client": client,
        "max_iterations": max_iterations,
        "target_score": target_score,
        "auto_improve": auto_improve,
        "prompt_variations": prompt_variations,
        "test_cases": test_cases,
        "test_data_pool": test_data_pool,
        "scorer": scorer,
        "concurrency": concurrency,
        "repeat": repeat,
        "holdout": holdout,
    }
    settings.update(_from_file(config_file))
    return lambda func: _register(func, settings)


# Keep pytest from collecting this decorator as a test.
test.__test__ = False

_TEST_SETTINGS = tuple(name for name in inspect.signature(test).parameters if name != "config_file")


def _from_file(path: Optional[str]) -> dict[str, Any]:
    """The settings of :func:`test` in a file."""
    if not path:
        return {}
    settings = _load_file(path)
    check_known(settings, _TEST_SETTINGS, f"settings in {path}")
    return settings


def test_config(config_path: str) -> Callable:
    """Register a function with settings from a JSON or YAML file."""
    return test(config_file=config_path)


test_config.__test__ = False


def prompt_template(template_path: str) -> Callable:
    """Register a function with a prompt template file.

    The file may hold ``prompt`` (returned by ``use_prompt()``), ``variations``,
    ``expected_output`` and ``test_types``.
    """
    template = _load_file(template_path)
    metadata = {
        "template_path": str(template_path),
        "prompt": template.get("prompt") or template.get("system_prompt"),
        "expected_output": template.get("expected_output"),
        "test_types": template.get("test_types", ["system_prompt"]),
        "prompt_variations": template.get("variations"),
    }
    return lambda func: _register(func, metadata)


def auto_test(func: Callable) -> Callable:
    """Register a function, detecting a prompt written in its source."""
    literal = find_prompt_literal(func)
    return _register(
        func, {"auto_detected": True, "detected_prompts": [literal] if literal else []}
    )


def autopromptix(
    role: Optional[str] = None,
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    test_data_pool: Optional[str] = None,
    *,
    top_k: Optional[int] = None,
    config_file: Optional[str] = None,
    **options,
) -> Callable:
    """Register a function with its model settings.

    The function reads them with ``use_param("temperature")`` and so on, which
    also lets a test run vary them. Any option of :func:`test` is accepted too.

    Without a value, ``role`` is ``"assistant"``, ``temperature`` 0.7 and
    ``max_tokens`` 100.
    """
    if callable(role):  # @autopromptix without parentheses
        return autopromptix()(role)
    for name in options:
        if name not in _TEST_SETTINGS:
            raise TypeError(f"autopromptix() got an unexpected keyword argument {name!r}")
    metadata = {
        "role": role,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "top_k": top_k,
        "test_data_pool": test_data_pool,
        **options,
        **_from_file(config_file),
    }
    defaults = {"role": "assistant", "temperature": 0.7, "max_tokens": 100}
    return lambda func: _register(func, metadata, defaults)


# Supports the documented ``@autopromptix.test(...)`` after
# ``from autopromptix import autopromptix``.
autopromptix.test = test


class test_context:
    """Undo every registration made inside the ``with`` block."""

    __test__ = False

    def __enter__(self):
        self._saved = [
            (func_id, entry, dict(entry), dict(entry["metadata"]))
            for func_id, entry in _test_registry.items()
        ]
        return self

    def __exit__(self, *exc_info):
        _test_registry.clear()
        for func_id, entry, content, metadata in self._saved:
            # The same objects, since the wrapped functions hold on to them.
            entry.update(content)
            entry["metadata"].clear()
            entry["metadata"].update(metadata)
            _test_registry[func_id] = entry


# Older names.
selftest = test


def desiredoutput(path: str) -> Callable:
    """``test`` with an ``expected_output``, which can be the path of a file."""
    return test(expected_output=path)


def self_test_system_prompt(func: Callable) -> Callable:
    """``test`` that also tries variations of the system prompt."""
    return test(test_types=["system_prompt"])(func)


def self_test_temperature(func: Callable) -> Callable:
    """``test`` that also tries several temperatures."""
    return test(test_types=["temperature"])(func)


def self_test_k(func: Callable) -> Callable:
    """``test`` that also tries several values of ``top_k``."""
    return test(test_types=["top_k"])(func)


def client(client_type: str) -> Callable:
    """``test`` with this provider for writing better prompts and for ``scorer="llm"``."""
    return test(client=client_type)


def get_test_registry() -> dict[str, Any]:
    """The decorated functions that were loaded, by full id: ``function`` and ``metadata``."""
    return _test_registry


def clear_test_registry():
    """Forget all decorated functions, for example between tests of your own."""
    _test_registry.clear()


def get_function_metadata(func_id: str) -> dict[str, Any]:
    """The settings of a decorated function. Empty if it is not loaded."""
    return _test_registry.get(func_id, {}).get("metadata", {})
