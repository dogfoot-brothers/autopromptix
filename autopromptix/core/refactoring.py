"""Suggests how to tidy up a prompt: repetition, contradictions, unused placeholders, length.

Finding is done by rules and free. :meth:`Refactoring.test` measures the suggestions and adopts
only those with which the function scores at least as well as before.
"""

import ast
import logging
import re
from typing import Any, Callable, Iterator, Optional

from .budgets import BudgetExceeded
from .decorators import get_test_registry
from .llm_integration import ask_llm, get_provider, json_task, parse_json_object
from .prompt_improver import _placeholders
from .runtime import _parse_source, run_sync
from .scorer import tokenize
from .storage import StorageManager
from .test_runner import TestRunner

logger = logging.getLogger(__name__)

LONG_PROMPT_WORDS = 400
# Words that do not change what an instruction demands.
_FILLERS = set("a an the please you must should shall always also and just need to be sure".split())
_NEGATIONS = {"not", "never", "don", "t", "do", "avoid", "without"}
_NEGATED = re.compile(r"\b(?:not|never|don['’]?t|avoid|without)\b", re.IGNORECASE)
_CONDITIONAL = re.compile(
    r"\b(?:if|when|whenever|unless|except|for|in case|otherwise|instead|translate)\b", re.IGNORECASE
)
_WORDY = (
    (r"\bin order to\b", "to"),
    (r"\bdue to the fact that\b", "because"),
    (r"\bat this point in time\b", "now"),
    (r"\bin the event that\b", "if"),
    (r"\b(?:please )?(?:note|be aware|keep in mind|remember) that ", ""),
    (r"\bit is (?:very |extremely )?(?:important|essential|crucial) (?:to note )?that ", ""),
    (r"\b(?:please )?make sure (?:that you|to) ", ""),
    (r"\bplease ", ""),
)
_UNIT = r"(words?|sentences?|characters?|lines?|paragraphs?)"
_AT_MOST = re.compile(
    rf"\b(?:at most|no more than|up to|fewer than|less than|maximum(?: of)?) (\d+) {_UNIT}", re.I
)
_AT_LEAST = re.compile(
    rf"\b(?:at least|no fewer than|more than|minimum(?: of)?) (\d+) {_UNIT}", re.I
)
_LANGUAGES = re.compile(
    r"\b(?:answer|respond|reply|write|output)\b[^.!?\n]*?\bin (english|korean|german|french|"
    r"spanish|italian|japanese|chinese|portuguese|russian|arabic|hindi)\b",
    re.IGNORECASE,
)
# Two demands that cannot both be met.
_OPPOSITES = (
    (
        r"\b(?:be (?:brief|concise|short)|briefly|concisely|one word|one sentence|single word|"
        r"short answer)\b",
        r"\b(?:in detail|detailed|comprehensive|thorough(?:ly)?|in depth|at length|elaborate)\b",
        "a short answer and a detailed one",
    ),
    (
        r"\b(?:only|just|nothing but) (?:valid |a )?json\b|\bjson only\b",
        r"\b(?:markdown|bullet points?|plain text|explain your|add an explanation)\b",
        "only JSON and something besides JSON",
    ),
)


def _segments(prompt: str) -> Iterator[tuple[int, int, str]]:
    """The sentences and lines of a prompt: where each starts, where the next one does, its text."""
    start = 0
    for gap in re.finditer(r"(?<=[.!?。])\s+|\n+", prompt):
        if prompt[start : gap.start()].strip():
            yield start, gap.end(), prompt[start : gap.start()]
        start = gap.end()
    if prompt[start:].strip():
        yield start, len(prompt), prompt[start:]


def _demand(text: str) -> tuple[str, ...]:
    """What a sentence demands, without the words that do not matter."""
    return tuple(word for word in tokenize(text) if word not in _FILLERS)


def _repetitions(prompt: str) -> list[tuple[int, int, str]]:
    seen, found = set(), []
    for start, end, text in _segments(prompt):
        demand = (_demand(text), tuple(re.findall(r"\{\w*\}", text)))
        if len(demand[0]) < 3:
            continue  # Headings and list items such as "Yes".
        if demand in seen:
            found.append((start, end, text.strip()))
        seen.add(demand)
    return found


def remove_repetitions(prompt: str) -> str:
    for start, end, _ in reversed(_repetitions(prompt)):
        prompt = prompt[:start] + prompt[end:]
    return prompt.rstrip() if prompt.strip() else prompt


def shorten_phrases(prompt: str) -> str:
    """Replace long-winded phrases. The first letter of a sentence stays a capital."""
    for pattern, short in _WORDY:

        def replacement(match: re.Match) -> str:
            before = prompt[: match.start()].rstrip(" ")
            if not before or before[-1] in ".!?\n-*:":
                return f"\0{short}" if match.group()[0].isupper() else short
            # Elsewhere, these words can be a part of what is meant: "the note that explains it".
            return short if short or match.group().lower() == "please " else match.group()

        prompt = re.sub(pattern, replacement, prompt, flags=re.IGNORECASE)
        prompt = re.sub(r"\0(.?)", lambda m: m.group(1).upper(), prompt)
    return prompt


def _contradictions(prompt: str) -> list[str]:
    plain = [text.strip() for _, _, text in _segments(prompt) if not _CONDITIONAL.search(text)]
    found = []
    for one, other, what in _OPPOSITES:
        sides = [
            next((t for t in plain if re.search(p, t, re.I) and not _NEGATED.search(t)), None)
            for p in (one, other)
        ]
        if all(sides):
            found.append(f'It asks for {what}: "{sides[0]}" and "{sides[1]}"')
    limits = [
        [(int(n), unit.lower().rstrip("s")) for t in plain for n, unit in pattern.findall(t)]
        for pattern in (_AT_MOST, _AT_LEAST)
    ]
    for most, unit in limits[0]:
        for least, other_unit in limits[1]:
            if unit == other_unit and least > most:
                found.append(f"It asks for at most {most} and at least {least} {unit}s")
    languages = dict.fromkeys(name.capitalize() for t in plain for name in _LANGUAGES.findall(t))
    if len(languages) > 1:
        found.append(f"It asks for an answer in {' and in '.join(languages)}")
    demands: dict[tuple, dict[bool, str]] = {}
    for text in plain:
        core = tuple(word for word in _demand(text) if word not in _NEGATIONS)
        if len(core) >= 2:
            demands.setdefault(core, {})[bool(_NEGATED.search(text))] = text
    for sides in demands.values():
        if len(sides) == 2:
            found.append(f'It demands and forbids the same: "{sides[False]}" and "{sides[True]}"')
    return found


def _filled_placeholders(func: Callable) -> Optional[set[str]]:
    """The names that the function's source fills in, or None if that cannot be told."""
    tree = _parse_source(func)
    if tree is None:
        return None
    names = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr == "format_map" or (
            node.func.attr == "format" and any(k.arg is None for k in node.keywords)
        ):
            return None  # Names from a dict.
        if node.func.attr == "format":
            names |= {k.arg for k in node.keywords} | {str(i) for i in range(len(node.args))}
        elif node.func.attr in ("replace", "substitute", "safe_substitute", "sub"):
            texts = [a.value for a in node.args if isinstance(a, ast.Constant)]
            names |= {t.strip("{}") for t in texts if isinstance(t, str)}
    return names


def find_suggestions(prompt: str, func: Optional[Callable] = None) -> list[dict[str, Any]]:
    """What could be tidied up. ``prompt`` holds the new version where a rule can write one."""
    found = []

    def suggest(kind: str, message: str, details: list[str], changed: Optional[str] = None):
        found.append({"kind": kind, "message": message, "details": details, "prompt": changed})

    repeated = _repetitions(prompt)
    if repeated:
        suggest(
            "repetition",
            "It says the same more than once. Remove the repetition.",
            [text for _, _, text in repeated],
            remove_repetitions(prompt),
        )
    contradictions = _contradictions(prompt)
    if contradictions:
        suggest(
            "contradiction",
            "It contradicts itself. Decide what you want and remove the other.",
            contradictions,
        )
    filled = _filled_placeholders(func) if func else None
    unused = sorted(_placeholders(prompt) - {""} - filled) if filled is not None else []
    if unused:
        suggest(
            "unused_placeholder",
            "The function does not seem to fill in these placeholders, so the model sees the "
            "braces. Fill them in or remove them, unless another function does it.",
            [f"{{{name}}}" for name in unused],
        )
    shorter = shorten_phrases(prompt)
    if shorter != prompt:
        saved = len(prompt.split()) - len(shorter.split())
        details = [f"{saved} word{'' if saved == 1 else 's'} fewer"]
        suggest("wordy", "It can say the same with fewer words.", details, shorter)
    words = len(prompt.split())
    if words > LONG_PROMPT_WORDS:
        suggest(
            "length",
            "It is long. Every call pays for it, and single instructions get lost more easily. "
            "Remove what the results do not need.",
            [f"{words} words"],
        )
    return found


class Refactoring:
    """Suggestions for the prompts of registered functions, and their test."""

    # Steps of a test, in this order. Each starts from the best prompt so far.
    _REWRITES = (("repetition", remove_repetitions), ("wordy", shorten_phrases))

    def __init__(self, storage: StorageManager, runner: TestRunner):
        self._storage = storage
        self._runner = runner

    def _prompt(self, function_id: str, version: Optional[int]) -> Optional[str]:
        if version is None:
            return self._runner.current_prompt(function_id)
        saved = self._storage.get_prompt_version(function_id, version)
        if saved is None:
            raise ValueError(f"{function_id} has no prompt version {version}")
        return saved["prompt"]

    def suggest(self, function_id: str, version: Optional[int] = None) -> dict[str, Any]:
        """Suggestions for the prompt in the code or a saved version. Nothing runs."""
        entry = get_test_registry().get(function_id)
        if entry is None:
            raise KeyError(f"Function is not registered: {function_id}")
        prompt = self._prompt(function_id, version)
        found = find_suggestions(prompt, entry["function"]) if prompt else []
        return {"prompt": prompt, "version": version, "suggestions": found}

    def test(
        self,
        function_id: str,
        version: Optional[int] = None,
        use_llm: bool = True,
        concurrency: Optional[int] = None,
        repeat: Optional[int] = None,
        username: Optional[str] = None,
    ) -> dict[str, Any]:
        """Measure the suggestions one after the other and adopt those that do no harm.

        An adopted prompt is saved in the function's history. The code is never changed.
        """
        advice = self.suggest(function_id, version)
        measurement = self._runner.measurement(function_id, None, concurrency, repeat)
        report = measurement.report
        reference = measurement.measure()
        if measurement.obstacle:
            raise ValueError(measurement.obstacle)
        original = report.initial_prompt if version is None else advice["prompt"]
        if original != report.initial_prompt:
            reference = measurement.measure(original)
        # The function can have put its prompt together only while it ran.
        entry = get_test_registry()[function_id]
        suggestions = find_suggestions(original, entry["function"])

        notes, steps = list(report.notes), []
        usable = True
        if report.is_mock:
            usable = False
            notes.insert(0, "The mock provider answered, not a real LLM, so nothing is adopted.")
        elif reference["scoring_errors"]:
            usable = False
            notes.append("Some answers could not be scored, so nothing can be compared.")
        elif not measurement.judged:
            usable = False
            notes.append("No answer is judged, so a worse prompt would go unnoticed.")

        best, best_score = original, reference["score"]

        def improve():
            messages = {s["kind"]: s["message"] for s in suggestions}
            for kind, rewrite in self._REWRITES:
                candidate = rewrite(best)
                if candidate.strip() and candidate != best:
                    attempt(kind, messages.get(kind, "Tidied up"), candidate)
            client = entry["metadata"].get("client")
            if use_llm and suggestions and not get_provider(client).is_mock:
                try:
                    with measurement.improving():
                        candidate, reason = self._rewrite_with_llm(best, entry["function"], client)
                except BudgetExceeded:
                    raise
                except Exception as error:
                    logger.warning("The LLM could not refactor the prompt: %s", error)
                    notes.append(f"The LLM wrote no usable version: {error}")
                else:
                    attempt("llm", reason, candidate)

        def attempt(kind: str, message: str, candidate: str):
            nonlocal best, best_score
            entry = measurement.measure(candidate)
            adopted = entry["scoring_errors"] == 0 and entry["score"] >= best_score - 1e-9
            steps.append(
                {
                    "kind": kind, "message": message, "prompt": candidate,
                    "score": entry["score"], "score_before": best_score, "adopted": adopted,
                }
            )  # fmt: skip
            if adopted:
                best, best_score = candidate, entry["score"]

        if usable:
            try:
                improve()
            except BudgetExceeded as error:
                # What was measured until then counts.
                notes.append(f"It was stopped early. {error}")

        saved = None
        if best != original:
            kinds = ", ".join(step["kind"] for step in steps if step["adopted"])
            saved = self._storage.save_prompt_version(
                function_id, best, "run", f"refactored: {kinds}", username, score=best_score
            )["version"]
        return {
            "function_id": function_id,
            "original_prompt": original,
            "prompt": best,
            "changed": best != original,
            "saved_version": saved,
            "original_score": reference["score"],
            "score": best_score,
            "words_before": len(original.split()),
            "words_after": len(best.split()),
            "suggestions": suggestions,
            "steps": steps,
            "case_count": report.case_count,
            "repeat": report.repeat,
            "is_mock": report.is_mock,
            "notes": notes,
        }

    @staticmethod
    def _rewrite_with_llm(
        prompt: str, func: Callable, client: Optional[str]
    ) -> tuple[str, str]:
        message = json_task(
            "You tidy up system prompts. Rewrite the prompt so that it is as short and clear as "
            "possible and the listed problems are gone. Keep every demand that does not contradict "
            "another one, the language, and every {placeholder} exactly.",
            '{"prompt": "<full new prompt>", "reason": "<one sentence>"}',
            {
                "prompt": prompt,
                "problems": [
                    {"problem": s["message"], "where": s["details"]}
                    for s in find_suggestions(prompt, func)
                ],
            },
        )
        data = parse_json_object(run_sync(ask_llm(*message, client)))
        new = data.get("prompt")
        if not isinstance(new, str) or not new.strip():
            raise ValueError("the reply contained no prompt")
        if _placeholders(new) != _placeholders(prompt):
            raise ValueError("it changed the {placeholders}")
        if new.strip() == prompt.strip():
            raise ValueError("it changed nothing")
        return new, str(data.get("reason") or "Rewritten by the LLM")
