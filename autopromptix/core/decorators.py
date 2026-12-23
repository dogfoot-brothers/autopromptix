"""Decorators that register functions for testing and log their calls."""

import functools
import inspect
import json
import logging
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Optional, Union

from .runtime import Session, active, find_prompt_literal
from .values import check_known

logger = logging.getLogger(__name__)

# function id -> {'function': callable, 'metadata': dict}
_test_registry: dict[str, dict[str, Any]] = {}

# Metadata that use_param() can read in an ordinary call.
_RUNTIME_SETTINGS = ("role", "temperature", "max_tokens", "top_k")


def _get_storage():
    from . import storage

    return storage


def _log(func_id: str, args: tuple, kwargs: dict, result: Any, started: float, success: bool):
    """Record a call. A storage problem must never break the user's function."""
    try:
        _get_storage().log_execution(
            func_id, args, kwargs, result, time.perf_counter() - started, success
        )
    except Exception as error:
        logger.warning("Could not record the call to %s: %s", func_id, error)


def runtime_defaults(metadata: dict[str, Any]) -> dict[str, Any]:
    """Decorator settings that use_param() and use_prompt() return by default."""
    defaults = {k: metadata[k] for k in _RUNTIME_SETTINGS if k in metadata}
    if metadata.get("prompt"):
        defaults["system_prompt"] = metadata["prompt"]
    return defaults


@contextmanager
def _recorded(func_id: str, metadata: dict[str, Any], args: tuple, kwargs: dict):
    """Surround one call: apply the decorator's settings and log how it went."""
    call = SimpleNamespace(result=None)
    started = time.perf_counter()
    try:
        with active(Session(defaults=runtime_defaults(metadata))):
            yield call
    except Exception as error:
        _log(func_id, args, kwargs, repr(error), started, False)
        raise
    _log(func_id, args, kwargs, call.result, started, True)


def _register(func: Callable, metadata: dict[str, Any]) -> Callable:
    """Add ``func`` to the registry and return the wrapped function.

    Stacked decorators share one registry entry and one wrapper, so a call is
    logged once. Values left at ``None`` never overwrite an earlier decorator's.
    """
    given = {key: value for key, value in metadata.items() if value is not None}

    func_id = getattr(func, "_autopromptix_id", None)
    if func_id in _test_registry:
        _test_registry[func_id]["metadata"].update(given)
        return func

    # With the class, so that methods of the same name do not share one entry.
    func_id = f"{func.__module__}.{func.__qualname__.replace('<locals>.', '')}"
    entry = {
        "function": func,
        "metadata": {"description": inspect.getdoc(func) or "", **given},
    }
    _test_registry[func_id] = entry

    if inspect.iscoroutinefunction(func):

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            with _recorded(func_id, entry["metadata"], args, kwargs) as call:
                call.result = await func(*args, **kwargs)
            return call.result

    else:

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with _recorded(func_id, entry["metadata"], args, kwargs) as call:
                call.result = func(*args, **kwargs)
            return call.result

    wrapper._autopromptix_id = func_id
    return wrapper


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
) -> Callable:
    """Register a function for automated testing.

    Args:
        expected_output: Expected text, a path to a file holding it, or one line
            of a file (``./output.txt/@L31``). Used for cases without their own.
        test_types: Extra sweeps: ``system_prompt``, ``temperature``, ``top_k``.
        client: Provider that writes improved prompts (``openai``, ``anthropic``,
            ``gemini``, ``mock`` or a plugin's). Default: chosen from the available API keys.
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
        scorer: ``scorer(output, expected) -> 0..1``, ``"llm"`` to have the
            provider grade each output, or the name of a plugin's scorer.
        concurrency: Cases to run at the same time (default 1). The function must
            then be safe to call from several threads.
        repeat: How often to run each case (default 1). Its score is the average.
    """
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
    }
    if config_file:
        from_file = _load_file(config_file)
        check_known(from_file, settings, f"settings in {config_file}")
        settings.update(from_file)

    return lambda func: _register(func, settings)


# Keep pytest from collecting this decorator as a test.
test.__test__ = False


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
    role: str = "assistant",
    temperature: float = 0.7,
    max_tokens: int = 100,
    test_data_pool: Optional[str] = None,
    **options,
) -> Callable:
    """Register a function with its model settings.

    The function reads them with ``use_param("temperature")`` and so on, which
    also lets a test run vary them. Any option of :func:`test` is accepted too.
    """
    metadata = {
        "role": role,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "test_data_pool": test_data_pool,
        **options,
    }
    return lambda func: _register(func, metadata)


# Supports the documented ``@autopromptix.test(...)`` after
# ``from autopromptix import autopromptix``.
autopromptix.test = test


class test_context:
    """Undo every registration made inside the ``with`` block."""

    __test__ = False

    def __enter__(self):
        self._saved = dict(_test_registry)
        return self

    def __exit__(self, *exc_info):
        _test_registry.clear()
        _test_registry.update(self._saved)


# Older names.
selftest = test


def desiredoutput(path: str) -> Callable:
    return test(expected_output=path)


def self_test_system_prompt(func: Callable) -> Callable:
    return test(test_types=["system_prompt"])(func)


def self_test_temperature(func: Callable) -> Callable:
    return test(test_types=["temperature"])(func)


def self_test_k(func: Callable) -> Callable:
    return test(test_types=["top_k"])(func)


def client(client_type: str) -> Callable:
    return test(client=client_type)


def get_test_registry() -> dict[str, Any]:
    return _test_registry


def clear_test_registry():
    _test_registry.clear()


def get_function_metadata(func_id: str) -> dict[str, Any]:
    return _test_registry.get(func_id, {}).get("metadata", {})
