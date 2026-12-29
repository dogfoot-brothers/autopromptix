"""Runs registered functions against test cases and searches for better prompts."""

import inspect
import logging
import re
import time
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Optional

from .budgets import BudgetExceeded
from .decorators import check_settings, get_test_registry, runtime_defaults, testable
from .evidence import UNLIKELY, chance_of_lead, gain_is_clear, lead_is_real, lead_per_case
from .llm_integration import LLMProvider, get_provider, observe_provider
from .plugins import plugins
from .prompt_improver import PromptImprover
from .runtime import (
    Session,
    call_in_session,
    find_marked_prompt,
    find_prompt_literal,
    prompt_parameter,
)
from .scorer import SCORERS, llm_judge_score, similarity_score
from .storage import StorageManager
from .test_data_pool import (
    CASE_GROUPS,
    PRIORITIES,
    TestCase,
    TestDataPool,
    TestDataPoolManager,
    load_cases,
)
from .tokens import CACHED, Ledger
from .usage import Scope, Usage, current_scope, working
from .values import is_number, to_plain, to_text

logger = logging.getLogger(__name__)

DEFAULT_TARGET_SCORE = 0.85
DEFAULT_MAX_ITERATIONS = 10
# Stop after this many LLM-written prompts in a row that did not score better.
PATIENCE = 2
# Share of the cases that the LLM does not see when it writes a prompt, and from how many cases on.
DEFAULT_HOLDOUT = 0.5
MIN_HOLDOUT_CASES = 8

# Version name of the function exactly as it is.
BASELINE = "v0"

SWEEPS = {"temperature": [0.0, 0.3, 0.7, 1.0], "top_k": [1, 10, 40]}
PROMPT_SUFFIXES = (
    "Be concise and specific.",
    "Provide detailed explanations.",
    "Focus on accuracy and clarity.",
)


@dataclass
class TestResult:
    """Outcome of one test case with one prompt version.

    Input and outputs are kept in a form that JSON can store.
    """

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
    # What the function needed for this case, without the scorer. None: unknown, or no LLM call
    # was seen.
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cached: bool = False  # at least one reply came from the cache, so the duration says little

    def to_dict(self) -> dict[str, Any]:
        """The result as a dict that JSON can store."""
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
    repeat: int = 1  # how often each case ran
    is_mock: bool = False  # the mock provider answered, at least in part
    # Where cases came from: name, version, digest of the content, and modified: the file was
    # edited by hand since that version.
    test_pool: Optional[dict[str, Any]] = None
    # The cases that the LLM did not see when it wrote prompts: their names in ``cases``, and the
    # ``initial_score`` and ``best_score`` on them alone. None: there were none.
    held_out: Optional[dict[str, Any]] = None
    # Why a budget ended the run early.
    stopped: Optional[str] = None
    # It ended before the unchanged function was measured on every case. The scores are then
    # those of the cases that were.
    incomplete: bool = False
    # Tokens and cost of the whole run, see tokens.Ledger.summary.
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """Whether the function reaches the target as it is, without changes."""
        return not self.incomplete and self.initial_score >= self.target_score

    @property
    def improved(self) -> bool:
        """Whether a version scored better than the unchanged function."""
        return self.best_score > self.initial_score

    def to_dict(self) -> dict[str, Any]:
        """The report as a dict, with ``passed`` and ``improved``. Report files show it."""
        return {**asdict(self), "passed": self.passed, "improved": self.improved}


@dataclass
class _Run:
    """What the steps of one test run share."""

    report: TestRunReport
    func: Callable
    metadata: dict[str, Any]
    cases: list[TestCase]
    concurrency: int = 1
    repeat: int = 1
    # One per case of the baseline. They show which settings the function reads.
    sessions: list[Session] = field(default_factory=list)
    # Parameters that had no effect, see Session.ignored.
    ignored: set[str] = field(default_factory=set)
    # The providers that ask_llm() used, by id().
    asked: set[int] = field(default_factory=set)
    # On whose behalf the LLM is called.
    scope: Scope = field(default_factory=Scope)
    # The best version so far: what it changes, and its results.
    best_overrides: dict[str, Any] = field(default_factory=dict)
    best_results: list[TestResult] = field(default_factory=list)
    # Positions of the cases that the LLM must not see when it writes a prompt.
    hidden: frozenset[int] = frozenset()

    @property
    def ledger(self) -> Ledger:
        return self.scope.ledgers[0]

    def note(self, text: str):
        self.report.notes.append(text)


def better_prompt(report: dict[str, Any]) -> Optional[str]:
    """The prompt that a run found to be better than the current one, if it found any."""
    prompt = report["best_prompt"]
    return prompt if report["improved"] and prompt != report["initial_prompt"] else None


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


class NoMatchingCasesError(ValueError):
    """A function has test cases, but none with the wanted priority."""


class TestRunner:
    """Runs tests and records what they show."""

    __test__ = False

    def __init__(
        self,
        storage_manager: StorageManager,
        prompt_improver: PromptImprover,
        pool_manager: Optional[TestDataPoolManager] = None,
        usage: Optional[Usage] = None,
    ):
        self.storage = storage_manager
        self.prompt_improver = prompt_improver
        self.pools = pool_manager or TestDataPoolManager()
        self.usage = usage or Usage(storage_manager)
        self._callbacks: list[Callable[[TestResult], None]] = []
        self._run_callbacks: list[Callable[[TestRunReport], None]] = []

    def add_test_callback(self, callback: Callable[[TestResult], None]):
        """Call ``callback`` with every result as soon as it is known."""
        self._callbacks.append(callback)

    def add_run_callback(self, callback: Callable[[TestRunReport], None]):
        """Call ``callback`` with the report of every run when it is finished."""
        self._run_callbacks.append(callback)

    # Public entry points ---------------------------------------------------

    def run(
        self,
        function_id: str,
        max_iterations: Optional[int] = None,
        target_score: Optional[float] = None,
        auto_improve: Optional[bool] = None,
        test_cases: Optional[list] = None,
        concurrency: Optional[int] = None,
        prompts: Optional[list[str]] = None,
        repeat: Optional[int] = None,
        priority: Optional[str] = None,
        holdout: Optional[float] = None,
    ) -> TestRunReport:
        """Test a function and, unless told otherwise, look for a better prompt.

        The unchanged function is measured first (version ``v0``). Every other
        version is compared with it on the same cases. Arguments left at None
        come from the decorator. ``prompts`` are measured in any case, also
        without ``auto_improve``. A version that scores higher is measured again,
        together with the best one so far, and only adopted if it still leads.
        With ``priority`` only cases that are at least this important run. The most
        important ones always come first. With ``repeat`` every case runs several
        times: its score is the average, and the spread shows how stable the function
        is. ``holdout`` is the share of the cases that an LLM does not see when it writes
        a prompt. A prompt that is not clearly better on them too may only fit the others,
        so it is not adopted. When a budget is used up, the run ends before the next LLM
        call and the report has what was measured until then.
        """
        prompts = [] if prompts is None else prompts
        if not isinstance(prompts, list) or not all(isinstance(p, str) for p in prompts):
            raise ValueError("prompts must be a list of strings")
        metadata = self._entry(function_id)["metadata"]

        def setting(value, name, default):
            return value if value is not None else metadata.get(name, default)

        iterations = setting(max_iterations, "max_iterations", DEFAULT_MAX_ITERATIONS)
        improve = setting(auto_improve, "auto_improve", True)
        sweeps = metadata.get("test_types") or []
        share = setting(holdout, "holdout", None)
        check_settings({"test_types": sweeps, "max_iterations": iterations, "holdout": share})
        outer = current_scope()
        run = self._start(
            function_id, target_score, test_cases, concurrency, repeat, priority
        )
        report, cases = run.report, run.cases

        run.scope = replace(run.scope, run_id=report.run_id)
        try:
            with working(run.scope):
                complete = self._explore(run, prompts, improve, iterations, sweeps, share)
        except BudgetExceeded as error:
            report.stopped = str(error)
            run.note(f"The run was stopped early. {error}")
            if report.incomplete:
                run.note(
                    f"Only {len(report.results)} of {len(cases)} cases were measured, so the "
                    "function did not pass and the score is not comparable."
                )
                self._find_prompt(run)
            complete = not report.incomplete
        self._compare_held_out(run)
        if complete:
            self._record_prompts(report, prompts)
        report.notes += self.usage.budgets.remarks(
            function_id, run.ledger, outer.ledgers, bool(report.stopped)
        )
        report.usage = run.ledger.summary(self.usage.prices())
        return self._finish(report)

    def _explore(
        self,
        run: _Run,
        prompts: list[str],
        improve: bool,
        iterations: int,
        sweeps: list[str],
        holdout: Optional[float],
    ) -> bool:
        """Measure the function and then other versions. False if the first showed no score."""
        report, cases = run.report, run.cases
        baseline = self._run_version(run, BASELINE, {})
        run.best_results = list(report.results)
        obstacle = self._find_prompt(run)
        if all(not result.success for result in report.results):
            run.note("Every case failed with an error, so no other version was tried.")
            return False
        if baseline["scoring_errors"]:
            run.note(
                f"{baseline['scoring_errors']} of {len(cases)} cases could not be scored and count "
                "as 0. Nothing can be compared with that, so no other version was tried."
            )
            return False

        if improve or prompts or "system_prompt" in sweeps:
            if obstacle:
                run.note(obstacle)
            else:
                variations = self._variations(run) if "system_prompt" in sweeps else []
                self._search_prompts(
                    run, prompts + variations, iterations if improve else 1, holdout
                )

        for name in SWEEPS:
            if name in sweeps:
                self._sweep(run, name)
        return True

    def _start(
        self,
        function_id: str,
        target_score: Optional[float],
        test_cases: Optional[list],
        concurrency: Optional[int],
        repeat: Optional[int],
        priority: Optional[str] = None,
    ) -> _Run:
        """Check the settings and collect the cases. Nothing runs yet."""
        entry = self._entry(function_id)
        metadata = entry["metadata"]

        def setting(value, name, default):
            return value if value is not None else metadata.get(name, default)

        target = setting(target_score, "target_score", DEFAULT_TARGET_SCORE)
        workers = setting(concurrency, "concurrency", 1)
        times = setting(repeat, "repeat", 1)
        check_settings({"concurrency": workers, "repeat": times, "target_score": target})

        cases, pool = self._collect_cases(function_id, entry, test_cases)
        available = len(cases)
        cases = self._by_priority(function_id, cases, priority)
        report = TestRunReport(uuid.uuid4().hex, function_id, target, len(cases), repeat=times)
        run = _Run(report, entry["function"], metadata, cases, workers, times)
        outer = current_scope()
        run.scope = replace(
            outer,
            function_id=function_id,
            ledgers=(Ledger(report.run_id), *outer.ledgers),
            usage=self.usage,
        )
        if pool:
            report.test_pool = pool.identity()
        if len(cases) < available:
            run.note(
                f"Only the {len(cases)} of {available} cases with the priority {priority} or "
                "higher ran. The score says nothing about the others."
            )
        if any(case.expected_output is None for case in cases) and not metadata.get("scorer"):
            run.note(
                "Some cases have no expected output and no scorer. They count as 1 when the "
                "function runs without an error, whatever it answers."
            )
        return run

    def measurement(
        self,
        function_id: str,
        test_cases: Optional[list] = None,
        concurrency: Optional[int] = None,
        repeat: Optional[int] = None,
    ) -> "Measurement":
        """Compare prompts and models of your choice. Unlike :meth:`run` it records nothing."""
        return Measurement(self, self._start(function_id, None, test_cases, concurrency, repeat))

    def run_automated_tests(
        self, function_id: str, max_iterations: Optional[int] = None
    ) -> list[TestResult]:
        """Like :meth:`run`, returning only the individual results."""
        return self.run(function_id, max_iterations).results

    def run_all(self, **options) -> list[TestRunReport]:
        """Run every registered function."""
        return [self.run(function_id, **options) for function_id in list(get_test_registry())]

    def get_test_results(self, function_id: str) -> list[dict[str, Any]]:
        """Recorded results of a function from all runs, newest first."""
        return self.storage.get_test_results(function_id)

    def get_function_performance(self, function_id: str) -> dict[str, Any]:
        """How the unchanged function scored over its recorded runs, newest first."""
        runs = [run for run in self.storage.get_runs(function_id) if not run["incomplete"]]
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
        # The source comes first: the newest run may be older than the last edit.
        marked = find_marked_prompt(func)
        if marked is not None:
            return marked
        latest = self.storage.get_latest_run(function_id)
        return latest.get("initial_prompt") if latest else find_prompt_literal(func)

    # Test cases ------------------------------------------------------------

    @staticmethod
    def _entry(function_id: str) -> dict[str, Any]:
        registry = get_test_registry()
        if function_id not in registry:
            raise KeyError(f"Function is not registered: {function_id}")
        return {**registry[function_id], "function": testable(function_id)}

    def _collect_cases(
        self, function_id: str, entry: dict[str, Any], extra: Optional[list]
    ) -> tuple[list[TestCase], Optional[TestDataPool]]:
        """Cases from the call, or else from the decorator and the data pool."""
        metadata = entry["metadata"]
        default_expected = resolve_expected_output(metadata.get("expected_output"))

        cases: list[TestCase] = []
        pool = None
        raw = extra if extra is not None else load_cases(metadata.get("test_cases") or [])
        for number, item in enumerate(raw, 1):
            cases.append(self._to_case(item, f"case_{number}"))

        if extra is None:
            pool_name = metadata.get("test_data_pool")
            try:
                pool = self.pools.load_pool(pool_name or function_id.rpartition(".")[2])
            except ValueError:
                if pool_name:
                    raise
                pool = None  # "<lambda>" cannot be the name of a pool.
            if pool_name and pool is None:
                raise ValueError(f"Test data pool not found: {pool_name}")
            if pool:
                cases.extend(
                    _GroupedCase(**vars(case), group=group)
                    for group in CASE_GROUPS
                    for case in getattr(pool, group)
                )

        if not cases:
            try:
                inspect.signature(entry["function"]).bind(**self._prompt_stub(entry["function"]))
            except TypeError:
                raise ValueError(
                    f"{function_id} needs arguments but has no test cases. Pass test_cases to the "
                    "decorator or create a test data pool."
                ) from None
            cases = [_NoInput("call", None)]

        for case in cases:
            if not is_number(case.weight) or case.weight < 0:
                raise ValueError(f"The weight of {case.id} must be a number of at least 0")

        cases = [
            case
            if case.expected_output is not None
            else replace(case, expected_output=default_expected)
            for case in cases
        ]
        return cases, pool

    @staticmethod
    def _by_priority(
        function_id: str, cases: list[TestCase], lowest: Optional[str]
    ) -> list[TestCase]:
        """The most important cases first, without those below ``lowest``."""
        for case in cases:
            if case.priority not in PRIORITIES:
                raise ValueError(
                    f"The priority of {case.id} must be one of {', '.join(PRIORITIES)}"
                )
        if lowest is not None:
            if lowest not in PRIORITIES:
                raise ValueError(f"priority must be one of {', '.join(PRIORITIES)}")
            wanted = PRIORITIES[: PRIORITIES.index(lowest) + 1]
            cases = [case for case in cases if case.priority in wanted]
            if not cases:
                raise NoMatchingCasesError(
                    f"{function_id} has no test cases with the priority {lowest} or higher"
                )
        if not any(case.weight for case in cases):
            raise ValueError("At least one test case needs a weight greater than 0")
        return sorted(cases, key=lambda case: PRIORITIES.index(case.priority))

    @staticmethod
    def _to_case(item: Any, name: str) -> TestCase:
        if isinstance(item, TestCase):
            return item
        if isinstance(item, dict) and "input" in item:
            return _GroupedCase(
                group=item["type"] if item.get("type") in CASE_GROUPS else CASE_GROUPS[0],
                id=str(item.get("id", name)),
                input=item["input"],
                expected_output=item.get("expected_output", item.get("expected")),
                weight=item.get("weight", 1.0),
                tags=item.get("tags", []),
                description=item.get("description", ""),
                priority=item.get("priority") or "normal",
                category=item.get("category") or "",
            )
        # JSON and YAML have no tuples, so a pair may also be a list.
        if isinstance(item, (tuple, list)):
            if len(item) != 2:
                raise ValueError(
                    f"{name} is a list of {len(item)} values, but only (input, expected) pairs are "
                    'understood. To pass a list to the function, write {"input": [...]}.'
                )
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
        run: _Run,
        version: str,
        overrides: dict[str, Any],
        provider: Optional[LLMProvider] = None,
    ) -> dict[str, Any]:
        """Measure a version, add it to the report and return its entry there.

        Raises BudgetExceeded after recording what was measured until then.
        """
        entry, results, refusal = self._measure(run, version, overrides, provider)
        run.report.results.extend(results)
        if results:
            run.report.versions.append(entry)
        if version == BASELINE:
            run.report.initial_score = run.report.best_score = entry["score"]
            run.report.incomplete = entry["incomplete"]
        if refusal:
            raise BudgetExceeded(refusal)
        return entry

    def _measure(
        self,
        run: _Run,
        version: str,
        overrides: dict[str, Any],
        provider: Optional[LLMProvider] = None,
        again: bool = False,
    ) -> tuple[dict[str, Any], list[TestResult], Optional[str]]:
        """Run every case with ``overrides``. Returns the numbers and the results.

        The last value is the reason if a budget ended it early. With ``again`` the replies do
        not come from the cache, since those would be the ones of the first time.
        """
        defaults = runtime_defaults(run.metadata)
        sessions = [Session(overrides, defaults, run.report.function_id) for _ in run.cases]
        if version == BASELINE and not again:
            run.sessions = sessions
        ledger = Ledger()
        scope = replace(
            run.scope,
            prompt_version=version,
            ledgers=(*run.scope.ledgers, ledger),
            refusals=[],
        )
        fresh = again or run.repeat > 1
        measured = self._run_cases(run, version, sessions, scope, provider, fresh)
        results = []
        for result in measured:
            if result is None:
                continue
            results.append(result)
            for callback in () if again else self._callbacks:
                try:
                    callback(result)
                except Exception:
                    logger.exception("A test callback failed")
        run.ignored.update(*(session.ignored for session in sessions))

        total = sum(r.weight for r in results)
        score = sum(r.score * r.weight for r in results) / total if total else 0.0
        entry = {
            "version": version,
            "score": score,
            "passed_cases": sum(r.passed for r in results),
            # The function answered, but the answer could not be scored.
            "scoring_errors": sum(r.success and r.error is not None for r in results),
            "prompt": overrides.get("system_prompt"),
            "parameters": {k: v for k, v in overrides.items() if k != "system_prompt"},
            # A budget ended the run before every case was measured.
            "incomplete": bool(scope.refusals),
            # Whether a higher score lasted when it was measured again. None: it was not higher.
            "confirmed": None,
            # It scored higher, but not clearly higher on the cases that the LLM did not see.
            "overfitted": False,
            # Of the function alone, as if nothing came from the cache. None: unknown.
            **ledger.needed(self.usage.prices()),
        }
        return entry, results, scope.refusals[0] if scope.refusals else None

    def _adopt_if_better(
        self,
        run: _Run,
        entry: dict[str, Any],
        overrides: dict[str, Any],
        hidden: frozenset[int] = frozenset(),
    ) -> bool:
        """Make the version that was just measured the best one, if it really is.

        Its score only counts if it is complete. The highest of several scores is often luck, so
        a version that leads is measured again, and so is the one it has to beat. The report then
        shows the second measurement, which is not chosen for being high. ``hidden`` are the cases
        that the author of the version did not see. It has to be clearly better on them too.
        """
        report = run.report
        if entry["scoring_errors"]:
            run.note(
                f"{entry['version']} was left out of the comparison: {entry['scoring_errors']} of "
                f"{len(run.cases)} cases could not be scored."
            )
            return False
        if entry["score"] <= report.best_score:
            return False

        version, first_score, cases = entry["version"], entry["score"], len(run.cases)
        first = report.results[-cases:]
        entry["confirmed"] = False

        def measure_again(name: str, values: dict[str, Any]) -> Optional[list[TestResult]]:
            numbers, results, refusal = self._measure(run, name, values, again=True)
            if refusal:
                run.note(
                    f"{version} scored {first_score:.2f}, but there was no budget left to measure "
                    "it again, so it was not adopted."
                )
                raise BudgetExceeded(refusal)
            if numbers["scoring_errors"]:
                run.note(f"{version} was not adopted: not every answer could be scored again.")
                return None
            if name == version:
                entry.update({key: numbers[key] for key in ("score", "passed_cases")})
                report.results[-cases:] = results
            return results

        again = measure_again(version, overrides)
        if again is None:
            return False
        if entry["score"] > report.best_score:
            other = measure_again(run.best_results[0].prompt_version, run.best_overrides)
            if other is None:
                return False

            def scores(*measured: list[TestResult], only=range(cases)):
                return tuple([results[i].score for i in only] for results in measured)

            weights = [case.weight for case in run.cases]
            entry["confirmed"] = lead_is_real(
                scores(first, again), scores(run.best_results, other), weights
            )
            unseen = sorted(hidden)
            gains = lead_per_case(
                scores(first, again, only=unseen),
                scores(run.best_results, other, only=unseen),
                [weights[i] for i in unseen],
            )
            room = self._room(run.best_results, hidden)
            entry["overfitted"] = (
                bool(unseen) and entry["confirmed"] and not gain_is_clear(gains, room)
            )
        if not entry["confirmed"]:
            run.note(
                f"{version} scored {first_score:.2f} at first and {entry['score']:.2f} when it was "
                "measured again. That is no clear lead, so it was not adopted."
            )
            return False
        if entry["overfitted"]:
            run.note(
                f"{version} scored {entry['score']:.2f}, but without a clear gain on the "
                f"{_count(len(hidden), 'case')} that the LLM did not see. It may fit only the "
                "cases that it was written from, so it was not adopted."
            )
            return False
        if unseen and chance_of_lead(gains) > UNLIKELY:
            run.note(
                f"{version} was adopted, but its gain on the {_count(len(hidden), 'case')} that "
                f"the LLM did not see could be luck: the chance is {chance_of_lead(gains):.0%}. "
                "More cases would show that."
            )
        report.best_score = entry["score"]
        run.best_overrides, run.best_results = overrides, again
        return True

    def _run_cases(
        self,
        run: _Run,
        version: str,
        sessions: list[Session],
        scope: Scope,
        provider: Optional[LLMProvider],
        fresh: bool,
    ):
        """Yield the results in the order of the cases, None for those a budget did not allow."""

        def run_case(case: TestCase, session: Session) -> Optional[TestResult]:
            attempts = []
            for _ in range(run.repeat):
                if scope.refusals:
                    return None
                attempt = self._run_case(run, case, version, session, scope, provider, fresh)
                if attempt is None:
                    return None
                attempts.append(attempt)
            return attempts[0] if run.repeat == 1 else _summarize(attempts, run.report.target_score)

        if run.concurrency == 1:
            # In this thread, for functions that are bound to it.
            yield from map(run_case, run.cases, sessions)
            return
        with ThreadPoolExecutor(run.concurrency, "autopromptix") as pool:
            yield from pool.map(run_case, run.cases, sessions)

    def _run_case(
        self,
        run: _Run,
        case: TestCase,
        version: str,
        session: Session,
        scope: Scope,
        provider: Optional[LLMProvider],
        fresh: bool,
    ) -> Optional[TestResult]:
        result = TestResult(
            run.report.function_id,
            case.id,
            version,
            input=to_plain(case.input),
            expected_output=to_plain(case.expected_output),
            weight=case.weight,
            metadata={
                "tags": to_plain(case.tags), "type": getattr(case, "group", CASE_GROUPS[0]),
            },
        )  # fmt: skip
        output = None
        ledger, refusals = Ledger(), []
        function_scope = replace(
            scope,
            purpose="function",
            test_name=case.id,
            call_id=uuid.uuid4().hex,
            ledgers=(*scope.ledgers, ledger),
            refusals=refusals,
        )
        started = time.perf_counter()
        with observe_provider(provider, fresh) as use:
            try:
                args, kwargs = self._arguments(run, case, session.overrides)
                with working(function_scope):
                    if run.ledger.self_reported:
                        # Its calls do not go through ask_llm(), so nothing else checks the budgets.
                        self.usage.check(run.ledger.reported_model)
                    output = call_in_session(run.func, args, kwargs, session)
                result.success = True
            except Exception as error:
                result.error = to_plain(f"{type(error).__name__}: {error}")
        result.duration = time.perf_counter() - started
        run.asked.update(id(asked) for asked in use.asked)
        if any(asked.is_mock for asked in use.asked):
            run.report.is_mock = True
        needed = ledger.needed({})
        result.input_tokens, result.output_tokens = needed["input_tokens"], needed["output_tokens"]
        result.cached = any(row["status"] == CACHED for row in ledger.rows())

        if result.success and not refusals:
            judge_scope = replace(
                function_scope,
                purpose="judge",
                call_id=uuid.uuid4().hex,
                ledgers=run.scope.ledgers,
            )
            try:
                with working(judge_scope):
                    result.score, result.metadata["scoring"] = self._score(
                        run.metadata, case, output
                    )
            except Exception as error:
                result.error = to_plain(f"Scoring failed: {type(error).__name__}: {error}")
            # Only now: the scorer gets the real object.
            result.actual_output = to_plain(output)
            result.passed = result.error is None and result.score >= run.report.target_score
        if refusals:
            # The function or its scorer missed an answer, whatever they made of that.
            scope.refusals.extend(refusals)
            return None
        return result

    def _arguments(
        self, run: _Run, case: TestCase, overrides: dict[str, Any]
    ) -> tuple[tuple, dict[str, Any]]:
        """Build the call: the case's input plus the values under test."""
        func = run.func
        signature = inspect.signature(func)
        parameters = signature.parameters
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

        # The input goes to the first argument that no version of this run replaces.
        under_test = {prompt_name, *(run.metadata.get("test_types") or [])}
        for name, parameter in parameters.items():
            if name in under_test or parameter.kind is parameter.VAR_KEYWORD:
                continue
            several = parameter.kind is parameter.VAR_POSITIONAL
            call = signature.bind_partial()
            call.arguments = {**kwargs, name: (case.input,) if several else case.input}
            return call.args, call.kwargs
        raise TypeError("The function has no argument for the input of the test case")

    @staticmethod
    def _score(metadata: dict[str, Any], case: TestCase, output: Any) -> tuple[float, str]:
        scorer, expected = metadata.get("scorer"), case.expected_output
        if isinstance(scorer, str) and scorer != "llm":
            name = scorer
            # A plugin may replace a scorer of ours.
            scorer = plugins.get("scorer", name)
            if scorer is None and name in SCORERS:
                if expected is None:
                    raise ValueError(f"the scorer {name!r} needs an expected output")
                return SCORERS[name](output, expected), name
            if scorer is None:
                known = ", ".join(["llm", *SCORERS, *plugins.names("scorer")])
                raise ValueError(f"unknown scorer {name!r}: use a function or one of: {known}")
        if callable(scorer):
            score = float(scorer(output, expected))
            if not 0 <= score <= 1:
                raise ValueError(f"the scorer returned {score}, expected 0 to 1")
            return score, getattr(scorer, "__name__", "custom")
        if scorer == "llm":
            return llm_judge_score(output, expected, case.input, metadata.get("client")), "llm"
        if scorer is not None:
            raise ValueError(f"the scorer must be a function or a name, not {scorer!r}")
        if expected is not None:
            return similarity_score(output, expected), "similarity"
        return 1.0, "ran"

    # Searching -------------------------------------------------------------

    def _find_prompt(self, run: _Run) -> Optional[str]:
        """Record the prompt to start from. Returns the reason if it cannot be replaced."""
        func, report = run.func, run.report
        parameter = prompt_parameter(func)
        if parameter:
            default = inspect.signature(func).parameters[parameter].default
            prompt = (
                default if isinstance(default, str) else self._prompt_stub(func)["system_prompt"]
            )
        else:
            seen = {s.seen["system_prompt"] for s in run.sessions if "system_prompt" in s.seen}
            if len(seen) > 1:
                return (
                    "The prompt differs between test cases, so it cannot be improved as a whole. "
                    "Pass a fixed prompt to use_prompt() and the varying part as user input."
                )
            prompt = seen.pop() if seen else None

        if prompt is None:
            report.initial_prompt = find_prompt_literal(func)
            return (
                "The prompt cannot be replaced during a test, so no other prompt was tried. "
                "Wrap it in use_prompt(...) or take it as a system_prompt argument."
            )
        report.initial_prompt = report.best_prompt = prompt
        return None

    @staticmethod
    def _variations(run: _Run) -> list[str]:
        own, prompt = run.metadata.get("prompt_variations"), run.report.initial_prompt
        return list(own) if own else [f"{prompt}\n\n{suffix}" for suffix in PROMPT_SUFFIXES]

    @staticmethod
    def _hold_out(run: _Run, share: Optional[float]) -> frozenset[int]:
        """Choose the cases that the LLM must not see, evenly from the bad to the good ones.

        The worst case is never one of them, since the LLM learns most from it.
        """
        usable = [i for i, case in enumerate(run.cases) if case.weight > 0]
        if share is None:
            share = DEFAULT_HOLDOUT if len(usable) >= MIN_HOLDOUT_CASES else 0
        if not share or len(usable) < 2:
            return frozenset()

        def rank(i: int) -> tuple[float, int]:
            # Cases often come sorted by kind. The checksum mixes those with the same score.
            text = f"{run.cases[i].id} {to_text(run.cases[i].input)}"
            return run.best_results[i].score, zlib.crc32(text.encode())

        usable.sort(key=rank)
        count = min(max(1, round(len(usable) * share)), len(usable) // 2)
        step = len(usable) / count
        return frozenset(usable[int((n + 0.5) * step)] for n in range(count))

    @staticmethod
    def _room(results: list[TestResult], hidden: frozenset[int]) -> int:
        """On how many of the hidden cases a prompt can still gain something."""
        return sum(results[i].score < 1 for i in hidden)

    @staticmethod
    def _compare_held_out(run: _Run):
        """Report the scores on the cases that the LLM did not see."""
        report = run.report
        if not run.hidden:
            return

        def score(results: list[TestResult]) -> float:
            chosen = [results[i] for i in sorted(run.hidden)]
            return sum(r.score * r.weight for r in chosen) / sum(r.weight for r in chosen)

        before, after = score(report.results[: len(run.cases)]), score(run.best_results)
        report.held_out = {
            "cases": [run.cases[i].id for i in sorted(run.hidden)],
            "initial_score": before,
            "best_score": after,
        }
        if better_prompt(report.to_dict()) and after <= before < 1:
            run.note(
                f"On the {_count(len(run.hidden), 'case')} that the LLM did not see, the better "
                f"prompt scored {after:.2f} after {before:.2f}. It may only help with cases like "
                "those that it was written from. More cases would show that."
            )

    def _search_prompts(
        self, run: _Run, variations: list[str], iterations: int, holdout: Optional[float]
    ):
        report = run.report
        tried = {report.initial_prompt: report.initial_score}

        def attempt(
            candidate: str, version: str, reason: str, hidden: frozenset[int] = frozenset()
        ) -> bool:
            """Measure a prompt and adopt it if it beats the best one so far."""
            before, overrides = report.best_score, {"system_prompt": candidate}
            entry = self._run_version(run, version, overrides)
            better = self._adopt_if_better(run, entry, overrides, hidden)
            score = entry["score"]
            # The LLM sees these scores. One that is no success must not look like one.
            tried[candidate] = min(score, before) if entry["overfitted"] else score
            if not entry["scoring_errors"]:
                gain = score - before if better else min(score - before, 0.0)
                self.prompt_improver.learn(report.function_id, report.best_prompt, candidate, gain)
            if not better:
                return False
            self.storage.save_prompt_improvement(
                report.function_id, report.best_prompt, candidate, reason, score, before
            )
            report.best_prompt = candidate
            return True

        for number, candidate in enumerate(variations, 1):
            if candidate not in tried:
                attempt(candidate, f"{BASELINE}.{number}", "Prompt variation")

        misses, hidden = 0, self._hold_out(run, holdout)
        for number in range(1, iterations):
            if report.best_score >= report.target_score or misses >= PATIENCE:
                break
            shown = [r for i, r in enumerate(run.best_results) if i not in hidden]
            if run.hidden and all(result.passed for result in shown):
                run.note(
                    f"All {len(shown)} cases that the LLM may see pass, so it cannot learn more "
                    f"from them. What fails is among the {len(hidden)} that were held out. Add "
                    "more cases of that kind."
                )
                break
            room = self._room(run.best_results, hidden)
            try:
                writer = get_provider(run.metadata.get("client"))
                if hidden and not writer.is_mock and not gain_is_clear([1.0] * room, room):
                    run.note(
                        f"Of the {_count(len(hidden), 'case')} that the LLM does not see, {room} "
                        "can still get better. That is too few to show whether a new prompt "
                        "helps, so the search ends here. Add cases that fail now, or let the LLM "
                        "see all cases with holdout=0."
                    )
                    break
                improvement = self.prompt_improver.improve_prompt(
                    report.function_id,
                    report.best_prompt,
                    [result.to_dict() for result in shown],
                    provider_type=run.metadata.get("client"),
                    tried=tried,
                    save=False,
                )
            except (ImportError, ValueError) as error:
                run.note(f"No improved prompt could be written: {error}")
                break
            if not improvement.changed:
                run.note(
                    "The built-in rules have no further suggestion. With an LLM API key, "
                    "improvements are written from the failing cases."
                )
                break
            if improvement.method == "llm":
                run.hidden = hidden
            better = attempt(
                improvement.improved_prompt,
                f"v{number}",
                improvement.improvement_reason,
                hidden if improvement.method == "llm" else frozenset(),
            )
            if better:
                misses = 0
            elif improvement.method == "llm":
                # The rules are few and independent, so all of them get their turn.
                misses += 1

    def _sweep(self, run: _Run, name: str):
        """Try other values of a parameter together with the best prompt."""
        report = run.report
        accepted = name in inspect.signature(run.func).parameters
        if not accepted and not any(name in session.seen for session in run.sessions):
            run.note(
                f"{name} was not tested: the function neither takes it as an argument nor reads "
                f'use_param("{name}").'
            )
            return
        ignored = f"{name} was not tested: the LLM provider does not accept it."
        if name in run.ignored:
            run.note(ignored)
            return
        base = dict(report.best_parameters)
        if report.best_prompt is not None and report.best_prompt != report.initial_prompt:
            base["system_prompt"] = report.best_prompt
        for value in SWEEPS[name]:
            overrides = {**base, name: value}
            entry = self._run_version(run, f"{name}={value}", overrides)
            if name in run.ignored:  # Every value would send the same request.
                run.note(ignored)
                return
            if self._adopt_if_better(run, entry, overrides):
                report.best_parameters[name] = value

    def _record_prompts(self, report: TestRunReport, given: list[str]):
        """Add the prompts that matter to the function's history, with their scores."""
        if report.initial_prompt is None:
            return
        for entry in report.versions:
            prompt = entry["prompt"] or report.initial_prompt
            if entry["parameters"] or entry["scoring_errors"] or entry["incomplete"]:
                continue
            if prompt in (report.initial_prompt, report.best_prompt, *given):
                self.storage.save_prompt_version(
                    report.function_id,
                    prompt,
                    "code" if entry["version"] == BASELINE else "run",
                    run_id=report.run_id,
                    score=entry["score"],
                )

    def _finish(self, report: TestRunReport) -> TestRunReport:
        self.storage.save_run(report.to_dict())
        for callback in self._run_callbacks:
            try:
                callback(report)
            except Exception:
                logger.exception("A run callback failed")
        return report


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _summarize(attempts: list[TestResult], target: float) -> TestResult:
    """One result for several runs of a case: the average, with the worst attempt's output.

    The worst one shows best what can go wrong. A case only passes if no attempt had an error.
    """

    def rank(result: TestResult) -> tuple:
        # An answer that could not be scored makes the average useless, so it comes first.
        return (result.error is None, not (result.success and result.error), result.score)

    worst = min(attempts, key=rank)
    score = sum(a.score for a in attempts) / len(attempts)
    kept = ("score", "success", "passed", "error", "duration", "actual_output")

    def tokens(name: str) -> Optional[int]:
        used = [getattr(a, name) for a in attempts]
        return None if None in used else round(sum(used) / len(used))

    return replace(
        worst,
        score=score,
        passed=score >= target and all(a.error is None for a in attempts),
        duration=sum(a.duration for a in attempts) / len(attempts),
        input_tokens=tokens("input_tokens"),
        output_tokens=tokens("output_tokens"),
        metadata={
            **worst.metadata,
            "attempts": [{name: getattr(a, name) for name in kept} for a in attempts],
        },
    )


class Measurement:
    """Versions of a function's prompt, and models, on the same cases. The first is ``v0``."""

    def __init__(self, runner: TestRunner, run: _Run):
        self._runner = runner
        self._run = run
        self.report = run.report
        # Why the prompt cannot be replaced, if so. Known after the first measurement.
        self.obstacle: Optional[str] = None

    @property
    def cases(self) -> list[TestCase]:
        return self._run.cases

    def improving(self):
        """For LLM calls that write a prompt to measure. They count with the measurement."""
        return working(replace(self._run.scope, purpose="improver"))

    @property
    def judged(self) -> bool:
        """Whether any answer was compared with something. Otherwise every version scores 1."""
        return any(r.metadata.get("scoring") not in (None, "ran") for r in self.report.results)

    def measure(
        self, prompt: Optional[str] = None, provider: Optional[LLMProvider] = None
    ) -> dict[str, Any]:
        """Run all cases. Returns the version's entry with its ``results``.

        Raises ValueError if the function does not use ``prompt`` or ``provider``, and
        BudgetExceeded if a budget does not allow all of it.
        """
        run, first = self._run, not self.report.versions
        if first and prompt is not None:
            raise ValueError("The first measurement is the function's own prompt")
        if prompt is not None and self.obstacle:
            raise ValueError(self.obstacle)
        count = len(self.report.results)
        run.asked.clear()
        version = BASELINE if first else f"{BASELINE}.{len(self.report.versions)}"
        overrides = {} if prompt is None else {"system_prompt": prompt}
        entry = self._runner._run_version(run, version, overrides, provider)
        results = self.report.results[count:]
        if first:
            self.obstacle = self._runner._find_prompt(run)
        if provider is not None and run.asked != {id(provider)} and any(
            r.success for r in results
        ):
            raise ValueError(
                "The function does not leave the choice of the model to AutoPromptix, so models "
                "cannot be compared. Call ask_llm() without a provider in it."
            )
        return {**entry, "results": results}


@dataclass
class _GroupedCase(TestCase):
    """A case that knows whether it is an ordinary, an edge or a negative one."""

    group: str = CASE_GROUPS[0]


class _NoInput(TestCase):
    """Marks a call without any input."""
