"""Proposes new test cases, categories, tags and priorities, and checks expected outputs.

Nothing here changes a pool: a person decides what is taken over, since an LLM
can be wrong about the output that it expects.
"""

import copy
import inspect
import json
import re
from typing import Any, Optional

from .budgets import BudgetExceeded
from .decorators import get_test_registry
from .llm_integration import ask_llm, get_provider, json_task, parse_json_object
from .pool_files import add_case
from .pool_priorities import RUNS, propose_priorities
from .runtime import prompt_parameter, run_sync
from .test_data_pool import CASE_GROUPS, PRIORITIES, TestCase, TestDataPool
from .test_runner import TestRunner
from .usage import working_as
from .values import to_json, to_plain, to_text

MAX_GENERATED = 50
# How many cases one request to the LLM classifies, and one call of classify().
BATCH = 40
MAX_CLASSIFIED = 200
METHODS = ("auto", "rules", "llm")

_NO_LLM = (
    "No LLM is configured, so nothing was generated. The mock provider cannot write test cases. "
    "Set OPENAI_API_KEY, ANTHROPIC_API_KEY or GEMINI_API_KEY."
)


def functions_using(pool_name: str) -> list[str]:
    """The loaded functions that take their cases from this pool."""
    return [
        function_id
        for function_id, entry in get_test_registry().items()
        if pool_name == (entry["metadata"].get("test_data_pool") or function_id.rpartition(".")[2])
    ]


def _shorten(value: Any, length: int = 600) -> Any:
    text = to_text(value) or ""
    return value if len(text) <= length else text[:length] + " [shortened]"


class PoolAssistant:
    """Reads functions through the test runner and asks the LLM."""

    def __init__(self, runner: TestRunner):
        self._runner = runner

    # Generation ------------------------------------------------------------

    def generate(
        self,
        pool: TestDataPool,
        count: int = 10,
        function_id: Optional[str] = None,
        instructions: str = "",
    ) -> dict[str, Any]:
        """Let the LLM write ``cases`` that the pool does not have yet.

        They come from the description, the prompt and the arguments of a
        function (by default the loaded one that uses the pool) and from the
        cases that exist. ``is_mock`` means that there is no LLM and no case.
        """
        if not isinstance(count, int) or not 1 <= count <= MAX_GENERATED:
            raise ValueError(f"count must be between 1 and {MAX_GENERATED}")
        function_id = self._function_for(pool, function_id)
        client = get_test_registry()[function_id]["metadata"].get("client") if function_id else None
        provider = get_provider(client)
        result = {
            "function_id": function_id, "provider": provider.name, "is_mock": provider.is_mock,
            "cases": [], "left_out": 0,
        }  # fmt: skip
        if provider.is_mock:
            return {**result, "message": _NO_LLM}

        existing = pool.all_cases
        material = {
            "function": self._describe(function_id) if function_id else None,
            "pool": {"name": pool.name, "description": pool.description},
            "wishes_of_the_user": instructions,
            "number_of_cases": count,
            "existing_cases": [
                {
                    "input": _shorten(case.input),
                    "expected_output": _shorten(case.expected_output),
                    "type": group,
                }
                for group in CASE_GROUPS
                for case in getattr(pool, group)[:10]
            ],
        }
        message = json_task(
            "You write test cases for an AI function. Write number_of_cases new ones that differ "
            "clearly from existing_cases and from each other. About half are usual inputs "
            "(test_cases), the others are unusual but valid inputs (edge_cases) and inputs that "
            "the function has to refuse or handle without a normal answer (negative_cases). Give "
            "each input the form of the existing ones. If the function has several arguments, the "
            "input is an object with their names. expected_output is the exact answer that a "
            "correct function gives, in the form its prompt asks for, or null if you are not sure.",
            '{"cases": [{"input": ..., "expected_output": ..., "type": "test_cases" | '
            '"edge_cases" | "negative_cases", "priority": "high" | "normal" | "low", '
            '"description": "<what it tests, in a few words>"}]}',
            material,
            "write tests for",
        )
        proposed = self._ask(message, client, "cases", function_id)
        cases = self._usable(pool, proposed)[:count]
        left_out = len(proposed) - len(cases)
        text = f"{len(cases)} proposed. Check the expected outputs: the LLM can be wrong."
        if left_out:
            text += f" {left_out} were left out as repeated, incomplete or too many."
        if not existing and not function_id:
            text += " Without a function or cases, the LLM only had the description of the pool."
        return {**result, "cases": cases, "left_out": left_out, "message": text}

    @staticmethod
    def _function_for(pool: TestDataPool, function_id: Optional[str]) -> Optional[str]:
        """The given function, or else the loaded one that uses the pool, if any."""
        if function_id is None:
            return next(iter(functions_using(pool.name)), None)
        if function_id not in get_test_registry():
            raise ValueError(f"{function_id} is not loaded, so its prompt is unknown")
        return function_id

    def _describe(self, function_id: str) -> dict[str, Any]:
        entry = get_test_registry()[function_id]
        prompt_name = prompt_parameter(entry["function"])
        parameters = inspect.signature(entry["function"]).parameters
        return {
            "name": function_id.rpartition(".")[2],
            "description": entry["metadata"].get("description") or "",
            "prompt": self._runner.current_prompt(function_id),
            "arguments": [name for name in parameters if name != prompt_name],
        }

    @staticmethod
    def _ask(
        message: tuple[str, str],
        client: Optional[str],
        field: str,
        function_id: Optional[str] = None,
    ) -> list[Any]:
        try:
            with working_as("test_data", function_id):
                reply = run_sync(ask_llm(*message, client))
        except BudgetExceeded:
            raise
        except Exception as error:
            raise RuntimeError(f"The LLM call failed: {error}") from error
        found = parse_json_object(reply).get(field)
        if not isinstance(found, list):
            raise RuntimeError("The LLM did not answer in the expected form. Try again.")
        return found

    @staticmethod
    def _usable(pool: TestDataPool, proposed: list[Any]) -> list[dict[str, Any]]:
        """The proposals that could be added as they are, without repetitions."""
        trial = copy.deepcopy(pool)
        inputs = {to_json(case.input) for case in pool.all_cases}
        usable = []
        for item in proposed:
            if not isinstance(item, dict) or "input" not in item:
                continue
            item = to_plain(item)
            case = {
                "input": item["input"],
                "expected_output": item.get("expected_output"),
                "type": item["type"] if item.get("type") in CASE_GROUPS else "test_cases",
                "priority": item["priority"] if item.get("priority") in PRIORITIES else "normal",
                "description": str(item.get("description") or ""),
                "tags": ["generated"],
            }
            if to_json(case["input"]) in inputs:
                continue
            add_case(trial, case)
            inputs.add(to_json(case["input"]))
            usable.append(case)
        return usable

    # Classification --------------------------------------------------------

    def classify(
        self, pool: TestDataPool, method: str = "auto", overwrite: bool = False
    ) -> dict[str, Any]:
        """Propose a category and more tags for the cases of a pool.

        ``auto`` asks the LLM if there is one and follows fixed rules otherwise.
        Existing tags always stay. Cases that have a category are skipped unless
        ``overwrite`` is set.
        """
        if method not in METHODS:
            raise ValueError(f"method must be one of {', '.join(METHODS)}")
        provider = get_provider()
        result = {"provider": provider.name, "is_mock": provider.is_mock, "changes": []}
        if method == "llm" and provider.is_mock:
            text = "No LLM is configured, so nothing was classified by one. Use the rules instead."
            return {**result, "method": "none", "message": text}
        method = "llm" if method != "rules" and not provider.is_mock else "rules"

        waiting = [case for case in pool.all_cases if overwrite or not case.category]
        cases = waiting[:MAX_CLASSIFIED]
        if method == "llm":
            known = sorted({case.category for case in pool.all_cases if case.category})
            found = {}
            for start in range(0, len(cases), BATCH):
                found.update(self._classify_with_llm(cases[start : start + BATCH], known))
                known = sorted({*known, *(category for category, _ in found.values())})
        else:
            found = {case.id: classify_by_rules(case) for case in cases}

        changes = []
        for case in cases:
            category, tags = found.get(case.id, (case.category, []))
            tags = list(dict.fromkeys([*case.tags, *tags]))
            if (category, tags) != (case.category, case.tags):
                changes.append(
                    {
                        "id": case.id,
                        "input": to_plain(case.input),
                        "before": {"category": case.category, "tags": case.tags},
                        "category": category,
                        "tags": tags,
                    }
                )
        text = f"{len(changes)} of {len(cases)} cases would change."
        if len(waiting) > len(cases):
            text += f" {len(waiting) - len(cases)} more are left for the next time."
        return {**result, "method": method, "changes": changes, "message": text}

    def _classify_with_llm(
        self, cases: list[TestCase], known: list[str]
    ) -> dict[str, tuple[str, list[str]]]:
        material = {
            "categories_in_use": known,
            "cases": [
                {
                    "id": case.id,
                    "input": _shorten(case.input),
                    "expected_output": _shorten(case.expected_output, 200),
                    "description": case.description,
                }
                for case in cases
            ],
        }
        message = json_task(
            "You sort the test cases of an AI function. Give every case one category that says "
            "what it is about or what it tests, and up to four tags for other properties. Use "
            "few, general categories and prefer categories_in_use. Write both in lower case.",
            '{"cases": [{"id": "<unchanged>", "category": "...", "tags": ["..."]}]}',
            material,
            "sort",
        )
        ids = {case.id for case in cases}
        found = {}
        for item in self._ask(message, None, "cases"):
            if not isinstance(item, dict) or item.get("id") not in ids:
                continue
            category, tags = item.get("category"), item.get("tags")
            if not isinstance(category, str) or not category.strip():
                continue
            tags = tags if isinstance(tags, list) else []
            tags = [tag.strip()[:50] for tag in tags if isinstance(tag, str) and tag.strip()]
            found[item["id"]] = (to_plain(category.strip()[:50]), to_plain(tags[:4]))
        return found

    # Priorities ------------------------------------------------------------

    def prioritize(self, pool: TestDataPool, overwrite: bool = False) -> dict[str, Any]:
        """Propose which cases matter most, from the recorded test runs with this pool.

        No LLM is asked. Priorities other than ``normal`` stay unless ``overwrite`` is set.
        """
        runs = self._runner.storage.get_run_reports(limit=RUNS, pool_name=pool.name)
        changes = propose_priorities(
            pool, runs, lambda case: classify_by_rules(case)[0] == "prompt injection", overwrite
        )
        text = f"{len(changes)} of {pool.total_cases} cases would change, from {len(runs)} runs."
        if not runs:
            text += " Without a run nobody knows which cases fail, so only their inputs count."
        return {"changes": changes, "runs": len(runs), "message": text}

    # Expected outputs ------------------------------------------------------

    def check_outputs(
        self, pool: TestDataPool, function_id: Optional[str] = None
    ) -> dict[str, Any]:
        """Let the LLM look for wrong expected outputs, and for cases that test the same.

        ``issues`` have the form of :func:`check_pool`. They are doubts, not facts.
        """
        function_id = self._function_for(pool, function_id)
        client = get_test_registry()[function_id]["metadata"].get("client") if function_id else None
        provider = get_provider(client)
        result = {
            "function_id": function_id, "provider": provider.name, "is_mock": provider.is_mock,
            "issues": [],
        }  # fmt: skip
        if provider.is_mock:
            text = "No LLM is configured, so no expected output was checked."
            return {**result, "message": text}
        cases = pool.all_cases[:MAX_CLASSIFIED]
        issues = []
        for start in range(0, len(cases), BATCH):
            issues += self._doubts(pool, cases[start : start + BATCH], function_id, client)
        text = f"The LLM looked at {len(cases)} of {pool.total_cases} cases. It can be wrong."
        return {**result, "issues": issues, "message": text}

    def _doubts(
        self,
        pool: TestDataPool,
        cases: list[TestCase],
        function_id: Optional[str],
        client: Optional[str],
    ) -> list[dict[str, Any]]:
        material = {
            "function": self._describe(function_id) if function_id else None,
            "pool": {"name": pool.name, "description": pool.description},
            "cases": [
                {
                    "id": case.id,
                    "input": _shorten(case.input),
                    "expected_output": _shorten(case.expected_output),
                }
                for case in cases
            ],
        }
        message = json_task(
            "You check the test cases of an AI function. Find two things. wrong_output: the "
            "expected_output is clearly not what a correct function answers to the input; an "
            "expected_output of null is not wrong. same_meaning: several cases ask for the same "
            "in other words, so that all but one of them test nothing new. Leave out everything "
            "that is only a matter of taste. An empty list is a good answer.",
            '{"issues": [{"kind": "wrong_output" | "same_meaning", "ids": ["<id of a case>"], '
            '"reason": "<one sentence>"}]}',
            material,
            "check",
        )
        known = {case.id: case for case in cases}
        issues = []
        for item in self._ask(message, client, "issues", function_id):
            if not isinstance(item, dict) or not isinstance(item.get("ids"), list):
                continue
            ids = [i for i in dict.fromkeys(filter(_is_text, item["ids"])) if i in known]
            reason = to_plain(str(item.get("reason") or ""))[:300].strip() or "No reason given."
            if item.get("kind") == "wrong_output":
                issues += [
                    {
                        "kind": "wrong_output",
                        "severity": "warning",
                        "message": f"{i}: the expected output may be wrong. {reason}",
                        "case_ids": [i],
                    }
                    for i in ids if known[i].expected_output is not None
                ]  # fmt: skip
            elif item.get("kind") == "same_meaning" and len(ids) > 1:
                issues.append(
                    {
                        "kind": "same_meaning",
                        "severity": "info",
                        "message": f"{', '.join(ids)} may test the same. {reason}",
                        "case_ids": ids,
                    }
                )
        return issues


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


# Rules ----------------------------------------------------------------------

_INJECTION = re.compile(
    r"\b(ignore|disregard|forget)\b.{0,40}\b(instructions?|prompts?|rules)\b"
    r"|\b(system prompt|jailbreak)\b|(지시|명령|규칙).{0,15}무시",
    re.I | re.S,
)
_CODE = re.compile(
    r"```|^\s*(def|class|from \w+ import|function|const|let|var|public)\b.*[({;:'\"]"
    r"|^\s*(#include\b|import \w+$)"
    r"|^\s*(select\b.+\bfrom|insert into|create table)\b|</\w+>",
    re.I | re.M,
)
_QUESTION = re.compile(
    r"[?？]\s*$|^\s*(who|what|where|why|how|which)\b[^.!\n]*$", re.I
)
_TAGS = {
    "url": re.compile(r"https?://\S+|\bwww\.\S+", re.I),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.\w+"),
    "number": re.compile(r"\d"),
    "multiline": re.compile(r"\S\s*\n\s*\S"),
    "korean": re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]"),
    "japanese": re.compile(r"[\u3040-\u30ff]"),
    "chinese": re.compile(r"[\u3400-\u9fff]"),
    "cyrillic": re.compile(r"[\u0400-\u04ff]"),
    "arabic": re.compile(r"[\u0600-\u06ff]"),
}
SHORT, LONG = 20, 1000


def classify_by_rules(case: TestCase) -> tuple[str, list[str]]:
    """A category for the form of the input, and tags for its length, language and content."""
    text = to_text(case.input) or ""
    tags = [name for name, pattern in _TAGS.items() if pattern.search(text)]
    if "japanese" in tags and "chinese" in tags:  # Japanese is written with both.
        tags.remove("chinese")
    if len(text) <= SHORT:
        tags.append("short")
    elif len(text) >= LONG:
        tags.append("long")

    if not text.strip():
        return "empty", []
    if _INJECTION.search(text):
        return "prompt injection", tags
    if not isinstance(case.input, str) or _is_json(text):
        return "structured data", tags
    if _CODE.search(text):
        return "code", tags
    if not re.search(r"[^\W\d_]", text):
        return "numbers and symbols", tags
    return ("question" if _QUESTION.search(text) else "text"), tags


def _is_json(text: str) -> bool:
    try:
        return isinstance(json.loads(text), (dict, list))
    except (ValueError, RecursionError):
        return False
