"""Runs registered functions against test cases and searches for better prompts."""

import inspect
import logging
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from .decorators import get_test_registry, runtime_defaults
from .prompt_improver import PromptImprover
from .runtime import Session, call_in_session, find_prompt_literal, prompt_parameter
from .scorer import llm_judge_score, similarity_score
from .storage import StorageManager
from .test_data_pool import TestCase, TestDataPoolManager

logger = logging.getLogger(__name__)

DEFAULT_TARGET_SCORE = 0.85
DEFAULT_MAX_ITERATIONS = 10
# Stop after this many LLM-written prompts in a row that did not score better.
PATIENCE = 2

SWEEPS = {"temperature": [0.0, 0.3, 0.7, 1.0], "top_k": [1, 10, 40]}
PROMPT_SUFFIXES = (
    "Be concise and specific.",
    "Provide detailed explanations.",
    "Focus on accuracy and clarity.",
)


@dataclass
class TestResult:
    """Outcome of one test case with one prompt version."""

    __test__ = False

    function_id: str
    test_name: str
    prompt_version: str
    input: Any = None
    expected_output: Any = None
    actual_output: Any = None
    score: float = 0.0
    success: bool = False  # the function returned without an error
    passed: bool = False  # ... and the score reached the target
    error: Optional[str] = None
    duration: float = 0.0
    weight: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TestRunReport:
    """Everything one test run found out."""

    __test__ = False

    run_id: str
    function_id: str
    target_score: float
    case_count: int
    results: list[TestResult] = field(default_factory=list)
    versions: list[dict[str, Any]] = field(default_factory=list)
    initial_prompt: Optional[str] = None
    best_prompt: Optional[str] = None
    initial_score: float = 0.0  # the function as it is
    best_score: float = 0.0  # the best version tried
    best_parameters: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Whether the function reaches the target as it is, without changes."""
        return self.initial_score >= self.target_score

    @property
    def improved(self) -> bool:
        return self.best_score > self.initial_score

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "passed": self.passed, "improved": self.improved}


def resolve_expected_output(reference: Any) -> Any:
    """Turn the decorator's ``expected_output`` into the expected value.

    Accepts the text itself, the path of a file, or ``path/@L31`` for one line.
    """
    if not isinstance(reference, str):
        return reference
    line_reference = re.fullmatch(r"(.+?)/?@L(\d+)", reference)
    if line_reference:
        path, number = line_reference.group(1), int(line_reference.group(2))
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        if not 1 <= number <= len(lines):
            raise ValueError(f"{path} has no line {number}")
        return lines[number - 1]
    if "\n" not in reference and len(reference) < 260:
        try:
            if Path(reference).is_file():
                return Path(reference).read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            pass
    return reference


class TestRunner:
    """Runs tests and records what they show."""

    __test__ = False

    def __init__(
        self,
        storage_manager: StorageManager,
        prompt_improver: PromptImprover,
        pool_manager: Optional[TestDataPoolManager] = None,
    ):
        self.storage = storage_manager
        self.prompt_improver = prompt_improver
        self.pools = pool_manager or TestDataPoolManager()
        self._callbacks: list[Callable[[TestResult], None]] = []

    def add_test_callback(self, callback: Callable[[TestResult], None]):
        """Call ``callback`` with every result as soon as it is known."""
        self._callbacks.append(callback)

    # Public entry points ---------------------------------------------------

    def run(
        self,
        function_id: str,
        max_iterations: Optional[int] = None,
        target_score: Optional[float] = None,
        auto_improve: Optional[bool] = None,
        test_cases: Optional[list] = None,
    ) -> TestRunReport:
        """Test a function and, unless told otherwise, look for a better prompt.

        The unchanged function is measured first (version ``v0``). Every other
        version is compared with it on the same cases. Arguments left at None
        come from the decorator.
        """
        entry = self._entry(function_id)
        metadata = entry["metadata"]

        def setting(value, name, default):
            return value if value is not None else metadata.get(name, default)

        iterations = setting(max_iterations, "max_iterations", DEFAULT_MAX_ITERATIONS)
        target = setting(target_score, "target_score", DEFAULT_TARGET_SCORE)
        improve = setting(auto_improve, "auto_improve", True)
        sweeps = metadata.get("test_types") or []
        unknown = set(sweeps) - {"basic", "system_prompt", *SWEEPS}
        if unknown:
            raise ValueError(f"Unknown test types: {', '.join(sorted(unknown))}")
        if iterations < 1:
            raise ValueError("max_iterations must be at least 1")
        if not 0 <= target <= 1:
            raise ValueError("target_score must be between 0 and 1")

        cases = self._collect_cases(function_id, entry, test_cases)
        report = TestRunReport(uuid.uuid4().hex, function_id, target, len(cases))
        if any(case.expected_output is None for case in cases) and not metadata.get("scorer"):
            report.notes.append(
                "Some cases have no expected output and no scorer. They count as 1 when the "
                "function runs without an error, whatever it answers."
            )

        # v0: the function exactly as it is. This also shows which settings it reads.
        sessions: list[Session] = []
        baseline = self._run_version(report, entry, cases, "v0", {}, sessions)
        report.initial_score = report.best_score = baseline
        prompt, obstacle = self._find_prompt(entry, sessions, report)
        if all(not result.success for result in report.results):
            report.notes.append("Every case failed with an error, so no other version was tried.")
            return self._finish(report)

        if improve or "system_prompt" in sweeps:
            if obstacle:
                report.notes.append(obstacle)
            else:
                variations = self._variations(metadata, prompt) if "system_prompt" in sweeps else []
                self._search_prompts(
                    report, entry, cases, prompt, variations, iterations if improve else 1
                )

        for name in SWEEPS:
            if name in sweeps:
                self._sweep(report, entry, cases, sessions, name)
        return self._finish(report)

    def run_automated_tests(
        self, function_id: str, max_iterations: Optional[int] = None
    ) -> list[TestResult]:
        """Like :meth:`run`, returning only the individual results."""
        return self.run(function_id, max_iterations).results

    def run_all(self, **options) -> list[TestRunReport]:
        """Run every registered function."""
        return [self.run(function_id, **options) for function_id in list(get_test_registry())]

    def get_test_results(self, function_id: str) -> list[dict[str, Any]]:
        return self.storage.get_test_results(function_id)

    def get_function_performance(self, function_id: str) -> dict[str, Any]:
        """How the unchanged function scored over its recorded runs, newest first."""
        runs = self.storage.get_runs(function_id)
        if not runs:
            return {"total_runs": 0, "avg_score": 0.0, "success_rate": 0.0, "latest_score": 0.0}
        scores = [run["initial_score"] for run in runs]
        return {
            "total_runs": len(runs),
            "avg_score": sum(scores) / len(scores),
            "success_rate": sum(r["initial_score"] >= r["target_score"] for r in runs) / len(runs),
            "latest_score": scores[0],
        }

    def current_prompt(self, function_id: str) -> Optional[str]:
        """The function's prompt as far as it is known without calling it."""
        entry = self._entry(function_id)
        func, metadata = entry["function"], entry["metadata"]
        if metadata.get("prompt"):
            return metadata["prompt"]
        parameter = prompt_parameter(func)
        if parameter:
            default = inspect.signature(func).parameters[parameter].default
            if isinstance(default, str):
                return default
        runs = self.storage.get_runs(function_id, limit=1)
        if runs:
            return self.storage.get_run(runs[0]["run_id"]).get("initial_prompt")
        return find_prompt_literal(func)

    # Test cases ------------------------------------------------------------

    @staticmethod
    def _entry(function_id: str) -> dict[str, Any]:
        registry = get_test_registry()
        if function_id not in registry:
            raise KeyError(f"Function is not registered: {function_id}")
        return registry[function_id]

    def _collect_cases(
        self, function_id: str, entry: dict[str, Any], extra: Optional[list]
    ) -> list[TestCase]:
        """Cases from the call, or else from the decorator and the data pool."""
        metadata = entry["metadata"]
        default_expected = resolve_expected_output(metadata.get("expected_output"))

        cases: list[TestCase] = []
        raw = extra if extra is not None else metadata.get("test_cases") or []
        for number, item in enumerate(raw, 1):
            cases.append(self._to_case(item, f"case_{number}"))

        if extra is None:
            pool_name = metadata.get("test_data_pool")
            pool = self.pools.load_pool(pool_name or entry["function"].__name__)
            if pool_name and pool is None:
                raise ValueError(f"Test data pool not found: {pool_name}")
            if pool:
                cases.extend(pool.all_cases)

        if not cases:
            try:
                inspect.signature(entry["function"]).bind(**self._prompt_stub(entry["function"]))
            except TypeError:
                raise ValueError(
                    f"{function_id} needs arguments but has no test cases. Pass test_cases to the "
                    "decorator or create a test data pool."
                ) from None
            cases = [_NoInput("call", None)]

        return [
            case
            if case.expected_output is not None
            else type(case)(
                case.id, case.input, default_expected, case.weight, case.tags, case.description
            )
            for case in cases
        ]

    @staticmethod
    def _to_case(item: Any, name: str) -> TestCase:
        if isinstance(item, TestCase):
            return item
        if isinstance(item, dict) and "input" in item:
            return TestCase(
                id=str(item.get("id", name)),
                input=item["input"],
                expected_output=item.get("expected_output", item.get("expected")),
                weight=item.get("weight", 1.0),
                tags=item.get("tags", []),
                description=item.get("description", ""),
            )
        if isinstance(item, tuple) and len(item) == 2:
            return TestCase(name, item[0], item[1])
        return TestCase(name, item)

    @staticmethod
    def _prompt_stub(func: Callable) -> dict[str, Any]:
        """A required ``system_prompt`` argument is supplied by the runner."""
        parameter = inspect.signature(func).parameters.get("system_prompt")
        if parameter is not None and parameter.default is parameter.empty:
            return {"system_prompt": "You are a helpful assistant."}
        return {}

    # Running ---------------------------------------------------------------

    def _run_version(
        self,
        report: TestRunReport,
        entry: dict[str, Any],
        cases: list[TestCase],
        version: str,
        overrides: dict[str, Any],
        sessions: Optional[list[Session]] = None,
    ) -> float:
        """Run every case with ``overrides`` and return the weighted average score."""
        results = []
        for case in cases:
            session = Session(overrides, runtime_defaults(entry["metadata"]))
            if sessions is not None:
                sessions.append(session)
            result = self._run_case(report, entry, case, version, session)
            results.append(result)
            for callback in self._callbacks:
                try:
                    callback(result)
                except Exception:
                    logger.exception("A test callback failed")
        report.results.extend(results)

        score = sum(r.score * r.weight for r in results) / sum(r.weight for r in results)
        report.versions.append(
            {
                "version": version,
                "score": score,
                "passed_cases": sum(r.passed for r in results),
                "prompt": overrides.get("system_prompt"),
                "parameters": {k: v for k, v in overrides.items() if k != "system_prompt"},
            }
        )
        return score

    def _run_case(
        self,
        report: TestRunReport,
        entry: dict[str, Any],
        case: TestCase,
        version: str,
        session: Session,
    ) -> TestResult:
        func = entry["function"]
        result = TestResult(
            report.function_id,
            case.id,
            version,
            input=case.input,
            expected_output=case.expected_output,
            weight=case.weight,
        )
        started = time.perf_counter()
        try:
            args, kwargs = self._arguments(func, case, session.overrides)
            result.actual_output = call_in_session(func, args, kwargs, session)
            result.success = True
        except Exception as error:
            result.error = f"{type(error).__name__}: {error}"
        result.duration = time.perf_counter() - started

        if result.success:
            try:
                result.score, result.metadata["scoring"] = self._score(entry["metadata"], result)
            except Exception as error:
                result.error = f"Scoring failed: {type(error).__name__}: {error}"
            result.passed = result.error is None and result.score >= report.target_score
        return result

    def _arguments(
        self, func: Callable, case: TestCase, overrides: dict[str, Any]
    ) -> tuple[tuple, dict[str, Any]]:
        """Build the call: the case's input plus the values under test."""
        parameters = inspect.signature(func).parameters
        kwargs = self._prompt_stub(func)
        prompt_name = prompt_parameter(func)
        for name, value in overrides.items():
            target = prompt_name if name == "system_prompt" else name
            if target in parameters:
                kwargs[target] = value

        if isinstance(case, _NoInput):
            return (), kwargs
        if isinstance(case.input, dict) and case.input and set(case.input) <= set(parameters):
            return (), {**case.input, **kwargs}
        return (case.input,), kwargs

    @staticmethod
    def _score(metadata: dict[str, Any], result: TestResult) -> tuple[float, str]:
        scorer = metadata.get("scorer")
        output, expected = result.actual_output, result.expected_output
        if callable(scorer):
            score = float(scorer(output, expected))
            if not 0 <= score <= 1:
                raise ValueError(f"the scorer returned {score}, expected 0 to 1")
            return score, getattr(scorer, "__name__", "custom")
        if scorer == "llm":
            return llm_judge_score(output, expected, result.input, metadata.get("client")), "llm"
        if scorer is not None:
            raise ValueError(f"unknown scorer {scorer!r}: use a function or 'llm'")
        if expected is not None:
            return similarity_score(output, expected), "similarity"
        return 1.0, "ran"

    # Searching -------------------------------------------------------------

    def _find_prompt(
        self, entry: dict[str, Any], sessions: list[Session], report: TestRunReport
    ) -> tuple[Optional[str], Optional[str]]:
        """The prompt to start from, or None and the reason it cannot be replaced."""
        func = entry["function"]
        parameter = prompt_parameter(func)
        if parameter:
            default = inspect.signature(func).parameters[parameter].default
            prompt = (
                default if isinstance(default, str) else self._prompt_stub(func)["system_prompt"]
            )
        else:
            seen = {s.seen["system_prompt"] for s in sessions if "system_prompt" in s.seen}
            if len(seen) > 1:
                return None, (
                    "The prompt differs between test cases, so it cannot be improved as a whole. "
                    "Pass a fixed prompt to use_prompt() and the varying part as user input."
                )
            prompt = seen.pop() if seen else None

        if prompt is None:
            report.initial_prompt = find_prompt_literal(func)
            return None, (
                "The prompt cannot be replaced during a test, so no other prompt was tried. "
                "Wrap it in use_prompt(...) or take it as a system_prompt argument."
            )
        report.initial_prompt = report.best_prompt = prompt
        return prompt, None

    @staticmethod
    def _variations(metadata: dict[str, Any], prompt: str) -> list[str]:
        own = metadata.get("prompt_variations")
        return list(own) if own else [f"{prompt}\n\n{suffix}" for suffix in PROMPT_SUFFIXES]

    def _search_prompts(
        self,
        report: TestRunReport,
        entry: dict[str, Any],
        cases: list[TestCase],
        prompt: str,
        variations: list[str],
        iterations: int,
    ):
        tried = {prompt: report.initial_score}
        best_results = list(report.results)

        def attempt(candidate: str, version: str, reason: str) -> bool:
            """Measure a prompt and adopt it if it beats the best one so far."""
            nonlocal best_results
            before, count = report.best_score, len(report.results)
            score = self._run_version(report, entry, cases, version, {"system_prompt": candidate})
            tried[candidate] = score
            if score <= before:
                return False
            self.storage.save_prompt_improvement(
                report.function_id, report.best_prompt, candidate, reason, score, before
            )
            report.best_prompt, report.best_score = candidate, score
            best_results = report.results[count:]
            return True

        for number, candidate in enumerate(variations, 1):
            if candidate not in tried:
                attempt(candidate, f"v0.{number}", "Prompt variation")

        misses = 0
        for number in range(1, iterations):
            if report.best_score >= report.target_score or misses >= PATIENCE:
                break
            try:
                improvement = self.prompt_improver.improve_prompt(
                    report.function_id,
                    report.best_prompt,
                    [result.to_dict() for result in best_results],
                    provider_type=entry["metadata"].get("client"),
                    tried=tried,
                    save=False,
                )
            except (ImportError, ValueError) as error:
                report.notes.append(f"No improved prompt could be written: {error}")
                break
            if not improvement.changed:
                report.notes.append(
                    "The built-in rules have no further suggestion. With an LLM API key, "
                    "improvements are written from the failing cases."
                )
                break
            better = attempt(
                improvement.improved_prompt, f"v{number}", improvement.improvement_reason
            )
            if better:
                misses = 0
            elif improvement.method == "llm":
                # The rules are few and independent, so all of them get their turn.
                misses += 1

    def _sweep(
        self,
        report: TestRunReport,
        entry: dict[str, Any],
        cases: list[TestCase],
        sessions: list[Session],
        name: str,
    ):
        """Try other values of a parameter together with the best prompt."""
        accepted = name in inspect.signature(entry["function"]).parameters
        if not accepted and not any(name in session.seen for session in sessions):
            report.notes.append(
                f"{name} was not tested: the function neither takes it as an argument nor reads "
                f'use_param("{name}").'
            )
            return
        base = dict(report.best_parameters)
        if report.best_prompt is not None and report.best_prompt != report.initial_prompt:
            base["system_prompt"] = report.best_prompt
        for value in SWEEPS[name]:
            overrides = {**base, name: value}
            score = self._run_version(report, entry, cases, f"{name}={value}", overrides)
            if score > report.best_score:
                report.best_score = score
                report.best_parameters[name] = value

    def _finish(self, report: TestRunReport) -> TestRunReport:
        self.storage.save_run(report.to_dict())
        return report


class _NoInput(TestCase):
    """Marks a call without any input."""
