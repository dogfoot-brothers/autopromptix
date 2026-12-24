import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import autopromptix as autopromptix_package
from autopromptix import autopromptix
from autopromptix.core import (
    auto_test,
    client,
    desiredoutput,
    get_function_metadata,
    get_test_registry,
    prompt_template,
    self_test_k,
    self_test_system_prompt,
    self_test_temperature,
    storage,
    test as register,
    test_config as register_from_file,
    test_context as registry_context,
    use_param,
    use_prompt,
)
from autopromptix.core.runtime import (
    Session,
    call_in_session,
    find_prompt_literal,
    prompt_parameter,
    run_sync,
)


def function_id(func):
    return func._autopromptix_id


def test_importing_the_package_creates_no_files(tmp_path):
    root = Path(autopromptix_package.__file__).parent.parent
    subprocess.run(
        [sys.executable, "-c", "import autopromptix, autopromptix.api"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(root)},
        check=True,
    )
    assert list(tmp_path.iterdir()) == []


def test_use_param_returns_the_default_outside_a_session():
    assert use_param("temperature", 0.5) == 0.5
    assert use_prompt("Hi") == "Hi"


def test_session_overrides_win_over_defaults():
    session = Session({"temperature": 0.1}, {"temperature": 0.7, "top_k": 5})

    def func():
        return use_param("temperature", 1), use_param("top_k", 1), use_param("other", 9)

    assert call_in_session(func, (), {}, session) == (0.1, 5, 9)
    assert session.seen == {"temperature": 0.1, "top_k": 5, "other": 9}
    assert use_param("temperature", 1) == 1


def test_run_sync_works_inside_a_running_loop():
    async def value():
        return 3

    async def fail():
        raise KeyError("x")

    async def outer():
        with pytest.raises(KeyError):
            run_sync(fail())
        return run_sync(value())

    assert run_sync(value()) == 3
    assert asyncio.run(outer()) == 3


def test_async_function_sees_the_session_inside_a_running_loop():
    async def func():
        return use_prompt("default")

    async def outer():
        return call_in_session(func, (), {}, Session({"system_prompt": "new"}))

    assert asyncio.run(outer()) == "new"


def test_prompt_parameter():
    assert prompt_parameter(lambda text, system_prompt: 0) == "system_prompt"
    assert prompt_parameter(lambda text, prompt="Be nice": 0) == "prompt"
    # A required "prompt" is the user's input.
    assert prompt_parameter(lambda prompt: 0) is None


def test_find_prompt_literal():
    def assigned():
        system_prompt = "From a variable"
        return system_prompt

    def keyword(llm):
        return llm(system="From a keyword")

    def message(llm):
        return llm([{"role": "system", "content": "From a message"}])

    def nothing():
        return "text"

    assert find_prompt_literal(assigned) == "From a variable"
    assert find_prompt_literal(keyword) == "From a keyword"
    assert find_prompt_literal(message) == "From a message"
    assert find_prompt_literal(nothing) is None
    assert find_prompt_literal(len) is None


def test_decorating_registers_without_a_call():
    @register(test_cases=["hello"], target_score=0.5)
    def sample(text):
        """Echo."""
        return text

    metadata = get_function_metadata(function_id(sample))
    assert metadata == {"description": "Echo.", "test_cases": ["hello"], "target_score": 0.5}
    assert sample("x") == "x"


def test_stacked_decorators_share_one_entry_and_log_once():
    @self_test_system_prompt
    @client("mock")
    @desiredoutput("expected")
    def sample():
        return 1

    assert len(get_test_registry()) == 1
    metadata = get_function_metadata(function_id(sample))
    assert metadata["client"] == "mock"
    assert metadata["expected_output"] == "expected"
    assert metadata["test_types"] == ["system_prompt"]
    sample()
    assert len(storage.get_execution_history(function_id(sample))) == 1


def test_sweep_decorators():
    assert get_function_metadata(function_id(self_test_temperature(lambda: 0)))["test_types"] == [
        "temperature"
    ]
    assert get_function_metadata(function_id(self_test_k(lambda: 0)))["test_types"] == ["top_k"]


def test_model_settings_reach_the_function():
    @autopromptix(role="poet", temperature=0.2, max_tokens=5)
    def sample():
        return use_param("role"), use_param("temperature", 1), use_param("max_tokens")

    assert sample() == ("poet", 0.2, 5)


def test_autopromptix_test_is_the_test_decorator():
    assert autopromptix.test is register


def test_calls_and_failures_are_logged():
    @register()
    def sample(value):
        if value < 0:
            raise ValueError("negative")
        return value

    @register()
    async def sample_async(value):
        if value < 0:
            raise ValueError("negative")
        return value

    for call in (sample, lambda v: asyncio.run(sample_async(v))):
        assert call(1) == 1
        with pytest.raises(ValueError):
            call(-1)
    for func in (sample, sample_async):
        stats = storage.get_function_stats(function_id(func))
        assert (stats["execution_count"], stats["failure_count"]) == (2, 1)


def test_a_storage_problem_does_not_break_the_function(tmp_path, monkeypatch, caplog):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("AUTOPROMPTIX_STORAGE_DIR", str(tmp_path / "file"))

    @register()
    def sample():
        return "fine"

    assert sample() == "fine"
    assert "Could not record the call" in caplog.text


@pytest.mark.parametrize("suffix", ["json", "yaml"])
def test_settings_from_a_file(tmp_path, suffix):
    path = tmp_path / f"config.{suffix}"
    path.write_text(json.dumps({"target_score": 0.4}))  # JSON is valid YAML.

    @register_from_file(str(path))
    def sample():
        pass

    assert get_function_metadata(function_id(sample))["target_score"] == 0.4


def test_bad_settings_files(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"target_scroe": 1}')
    with pytest.raises(ValueError, match="target_scroe"):
        register_from_file(str(path))
    path.write_text("[]")
    with pytest.raises(ValueError, match="mapping"):
        register_from_file(str(path))


def test_prompt_template(tmp_path):
    path = tmp_path / "template.yaml"
    path.write_text("prompt: From the file\nvariations: [A, B]\n")

    @prompt_template(str(path))
    def sample():
        return use_prompt("default")

    assert sample() == "From the file"
    metadata = get_function_metadata(function_id(sample))
    assert metadata["prompt_variations"] == ["A", "B"]


def test_auto_test_detects_the_prompt():
    @auto_test
    def sample():
        system_prompt = "Detected"
        return system_prompt

    assert get_function_metadata(function_id(sample))["detected_prompts"] == ["Detected"]


def test_context_undoes_registrations():
    before = dict(get_test_registry())
    with registry_context():
        register()(lambda: 0)
        assert get_test_registry() != before
    assert get_test_registry() == before


def test_methods_with_the_same_name_have_their_own_ids():
    class First:
        @register(target_score=0.1)
        def answer(self):
            pass

    class Second:
        @register(target_score=0.2)
        def answer(self):
            pass

    assert function_id(First.answer).endswith(".First.answer")
    assert get_function_metadata(function_id(First.answer))["target_score"] == 0.1
    assert get_function_metadata(function_id(Second.answer))["target_score"] == 0.2
