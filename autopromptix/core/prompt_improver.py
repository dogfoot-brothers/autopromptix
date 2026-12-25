"""Analyses prompts and proposes improved versions.

With an LLM available, the LLM rewrites the prompt based on the failing test
cases. Without one, fixed rules add whichever common element is missing. Either
way the result is a proposal: only a test run shows whether it is better.
"""

import json
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from .budgets import BudgetExceeded
from .llm_integration import ask_llm, get_provider, json_task, parse_json_object
from .runtime import run_sync
from .storage import StorageManager
from .usage import working_as
from .values import to_text

logger = logging.getLogger(__name__)

# What a prompt can contain, see parse_system_prompt.
ELEMENTS = ("roles", "instructions", "output_format", "constraints", "examples", "context")
# A change has to be measured this often before it counts as a pattern.
MIN_ATTEMPTS = 3
IMPROVEMENT_TYPES = ("auto", "clarity", "specificity", "completeness", "performance")


@dataclass
class PromptAnalysis:
    """Heuristic scores (0 to 1) and findings for a prompt."""

    clarity_score: float
    specificity_score: float
    completeness_score: float
    potential_issues: list[str]
    suggested_improvements: list[str]


@dataclass
class PromptImprovement:
    """A proposed prompt. ``changed`` is False when there was nothing to propose."""

    original_prompt: str
    improved_prompt: str
    improvement_reason: str
    confidence_score: float
    method: str  # "llm", "rules" or "none"

    @property
    def changed(self) -> bool:
        """Whether there is a proposal at all."""
        return self.improved_prompt != self.original_prompt


def _sentences_with(prompt: str, words: Iterable[str]) -> list[str]:
    pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, words))})\b", re.IGNORECASE)
    sentences = re.split(r"(?<=[.!?])\s+|\n+", prompt)
    return [s.strip() for s in sentences if s.strip() and pattern.search(s)]


def _placeholders(prompt: str) -> set[str]:
    """Names in ``{braces}`` that the calling code fills in."""
    return set(re.findall(r"(?<!\{)\{(\w*)\}(?!\})", prompt))


def _weakest(results: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    """The results with the lowest scores.

    Among equal scores, different expected outputs come first. With a poor prompt nearly
    everything scores 0, and the LLM would otherwise see only the kinds of cases listed first.
    """
    seen: Counter = Counter()
    ranked = []
    for result in results:
        score = result.get("score") or 0
        kind = (score, to_text(result.get("expected_output")))
        ranked.append((score, seen[kind], result))
        seen[kind] += 1
    return [result for _, _, result in sorted(ranked, key=lambda r: r[:2])[:count]]


class PromptImprover:
    """Parses, analyses and improves prompts."""

    # (improvement type, parsed element that makes the rule unnecessary, text, position)
    _RULES = (
        ("completeness", "roles", "You are a careful, knowledgeable assistant.", "start"),
        (
            "clarity",
            "instructions",
            "You must answer exactly what is asked, and nothing else.",
            "end",
        ),
        (
            "specificity",
            "output_format",
            "Use a short, clearly structured format for the answer.",
            "end",
        ),
        (
            "completeness",
            "constraints",
            "Never guess: if information is missing, say what is missing.",
            "end",
        ),
    )

    def __init__(self, storage_manager: StorageManager):
        self.storage = storage_manager

    # Analysis --------------------------------------------------------------

    def parse_system_prompt(self, prompt: str) -> dict[str, Any]:
        """Split a prompt into the elements the analysis looks for."""
        list_items = re.findall(r"^\s*(?:\d+\.|[-*•])\s+(.+)$", prompt, re.MULTILINE)
        instructions = list_items + [
            sentence
            for sentence in _sentences_with(
                prompt,
                ("should", "must", "need to", "have to", "create", "generate", "provide",
                 "ensure", "make sure", "answer", "write", "return", "respond", "classify",
                 "summarize", "translate", "explain"),
            )
            if not any(item in sentence for item in list_items)
        ]  # fmt: skip
        roles = re.findall(r"(?:you are|act as)\s+(?:an?\s+|the\s+)?([^.!?\n]+)", prompt, re.I)
        output_format = _sentences_with(
            prompt, ("format", "structure", "structured", "json", "xml", "html", "markdown",
                     "table", "list", "bullet", "one word", "one sentence"),
        )  # fmt: skip
        context = _sentences_with(
            prompt, ("context", "background", "scenario", "situation", "given", "assume")
        )
        parsed = {
            "raw_prompt": prompt,
            "instructions": instructions,
            "constraints": _sentences_with(
                prompt,
                ("do not", "don't", "never", "avoid", "cannot", "must not", "shouldn't",
                 "only", "except", "at most", "no more than"),
            ),
            "examples": _sentences_with(prompt, ("for example", "e.g", "such as", "example")),
            "context": (context or [""])[0],
            "output_format": (output_format or [""])[0],
            "roles": [role.strip() for role in roles],
            "word_count": len(prompt.split()),
            "character_count": len(prompt),
        }  # fmt: skip
        parsed["complexity_score"] = self._complexity(prompt, parsed)
        return parsed

    @staticmethod
    def _complexity(prompt: str, parsed: dict[str, Any]) -> float:
        conditions = len(re.findall(r"\b(?:if|when|unless|provided|given)\b", prompt, re.I))
        return min(
            parsed["word_count"] / 100 * 0.2
            + len(re.findall(r"[.!?]+", prompt)) / 10 * 0.2
            + len(parsed["instructions"]) / 5 * 0.3
            + len(parsed["constraints"]) / 3 * 0.1
            + len(re.findall(r"\([^)]*\)", prompt)) / 5 * 0.1
            + conditions / 3 * 0.1,
            1.0,
        )

    def analyze_prompt(self, prompt: str) -> PromptAnalysis:
        """Score a prompt by the elements it contains. No LLM is involved."""
        parsed = self.parse_system_prompt(prompt)
        elements = ("instructions", "constraints", "examples", "context", "output_format", "roles")
        has = {key: bool(parsed[key]) for key in elements}

        clarity = (
            0.3 * has["instructions"]
            + 0.2 * has["examples"]
            + 0.2 * has["roles"]
            + 0.2 * (parsed["complexity_score"] < 0.7)
            + 0.1 * (50 <= parsed["word_count"] <= 300)
        )
        specificity = (
            0.3 * has["constraints"]
            + 0.3 * has["output_format"]
            + 0.2 * (len(parsed["instructions"]) >= 3)
            + 0.2 * has["examples"]
        )
        completeness = 0.25 * (
            (has["context"] or has["roles"])
            + has["instructions"]
            + has["constraints"]
            + (has["examples"] or has["output_format"])
        )

        findings = [
            ("roles", "No role is defined", "Say who the model should act as"),
            ("instructions", "No clear instructions found", "State explicitly what to do"),
            ("output_format", "Output format not specified", "Specify the expected output format"),
            ("constraints", "No constraints are given", "Say what the model must not do"),
            ("examples", "No examples are given", "Add an example of a good answer"),
        ]
        missing = [(issue, advice) for key, issue, advice in findings if not has[key]]
        return PromptAnalysis(
            clarity_score=round(clarity, 2),
            specificity_score=round(specificity, 2),
            completeness_score=round(completeness, 2),
            potential_issues=[issue for issue, _ in missing],
            suggested_improvements=[advice for _, advice in missing],
        )

    # Learning --------------------------------------------------------------

    def learn(self, function_id: str, before: str, after: str, gain: float):
        """Remember how much a change of the prompt gained in a test. It can be negative."""
        old, new = self.parse_system_prompt(before), self.parse_system_prompt(after)
        added = [name for name in ELEMENTS if new[name] and not old[name]]
        self.storage.save_knowledge(
            function_id,
            "prompt_change",
            ", ".join(added) or "another wording",
            {"added": added, "gain": gain},
        )

    def patterns(self) -> list[dict[str, Any]]:
        """Which kinds of changes helped in the last 500 attempts, the best first."""
        gains = defaultdict(list)
        for row in self.storage.get_knowledge(knowledge_type="prompt_change", limit=500):
            data = json.loads(row["metadata"])
            for name in data["added"] or ["another wording"]:
                gains[name.replace("_", " ")].append(data["gain"])
        found = [
            {
                "change": name,
                "tried": len(values),
                "helped": sum(value > 0 for value in values),
                "average_gain": sum(values) / len(values),
            }
            for name, values in gains.items()
        ]
        return sorted(found, key=lambda pattern: -pattern["average_gain"])

    def _experience(self) -> dict[str, float]:
        """Average gain of the changes that were measured often enough."""
        return {
            p["change"]: p["average_gain"] for p in self.patterns() if p["tried"] >= MIN_ATTEMPTS
        }

    # Improvement -----------------------------------------------------------

    def improve_prompt(
        self,
        function_id: str,
        original_prompt: str,
        test_results: Optional[list[dict[str, Any]]] = None,
        improvement_type: str = "auto",
        *,
        provider_type: Optional[str] = None,
        tried: Optional[dict[str, float]] = None,
        save: bool = True,
    ) -> PromptImprovement:
        """Propose a better version of a prompt.

        Args:
            test_results: Results of the prompt (``input``, ``expected_output``,
                ``actual_output``, ``score``, ``error``), to learn from.
            improvement_type: ``auto``, ``clarity``, ``specificity``, ``completeness`` or
                ``performance``.
            provider_type: Provider that writes the prompt (default: the configured one).
            tried: Prompts that were already measured, with their scores.
            save: Whether to record the proposal in the storage.

        Raises BudgetExceeded if a budget does not allow to ask the LLM.
        """
        if improvement_type not in IMPROVEMENT_TYPES:
            raise ValueError(f"improvement_type must be one of {', '.join(IMPROVEMENT_TYPES)}")
        tried = {original_prompt: 0.0, **(tried or {})}

        improvement = None
        provider = get_provider(provider_type)
        if not provider.is_mock:
            try:
                with working_as("improver", function_id):
                    improvement = run_sync(
                        self._improve_with_llm(
                            original_prompt, test_results or [], improvement_type, provider_type,
                            tried,
                        )
                    )  # fmt: skip
            except BudgetExceeded:
                raise
            except Exception as error:
                logger.warning("The LLM could not improve the prompt, using rules: %s", error)
        if improvement is None:
            improvement = self._improve_with_rules(original_prompt, improvement_type, tried)

        if save and improvement.changed:
            self.storage.save_prompt_improvement(
                function_id,
                original_prompt,
                improvement.improved_prompt,
                improvement.improvement_reason,
                improvement.confidence_score,
            )
        return improvement

    async def _improve_with_llm(
        self,
        prompt: str,
        results: list[dict[str, Any]],
        improvement_type: str,
        provider_type: Optional[str],
        tried: dict[str, float],
    ) -> PromptImprovement:
        def shorten(value: Any) -> str:
            text = to_text(value) or ""
            return text if len(text) <= 1500 else text[:1500] + " [shortened]"

        weakest = _weakest(results, 5)
        analysis = self.analyze_prompt(prompt)
        material = {
            "current_prompt": prompt,
            "focus": "whatever helps most" if improvement_type == "auto" else improvement_type,
            "possible_weaknesses": analysis.potential_issues,
            "weakest_test_results": [
                {
                    "input": shorten(r.get("input")),
                    "expected": shorten(r.get("expected_output")),
                    "actual": shorten(r.get("actual_output")),
                    "error": r.get("error"),
                    "score": r.get("score"),
                }
                for r in weakest
            ],
            "already_tried": [
                {"prompt": text, "score": round(score, 3)}
                for text, score in list(tried.items())[-5:]
                if text != prompt
            ],
            "average_gain_of_earlier_changes": {
                change: round(gain, 3) for change, gain in self._experience().items()
            },
        }
        message = json_task(
            "You improve system prompts for AI functions. Rewrite current_prompt so that the "
            "weakest test results get closer to what was expected. Fix the general cause: do not "
            "copy test inputs or expected answers into the prompt. Keep every instruction that has "
            "nothing to do with these results, the purpose, the language and every {placeholder} "
            "exactly. Do not repeat a prompt in already_tried.",
            '{"improved_prompt": "<full new prompt>", "reason": "<one sentence>"}',
            material,
        )
        data = parse_json_object(await ask_llm(*message, provider_type))
        improved = data.get("improved_prompt")
        if not isinstance(improved, str) or not improved.strip():
            raise ValueError("the reply contained no improved prompt")
        if _placeholders(improved) != _placeholders(prompt):
            raise ValueError("the new prompt changed the {placeholders}")
        if improved in tried:
            raise ValueError("the reply repeated a prompt that was already tried")
        return PromptImprovement(
            prompt, improved, str(data.get("reason") or "Rewritten by the LLM"), 0.7, "llm"
        )

    def _improve_with_rules(
        self, prompt: str, improvement_type: str, tried: dict[str, float]
    ) -> PromptImprovement:
        """Add the first missing element that has not been tried yet."""
        parsed = self.parse_system_prompt(prompt)
        experience = self._experience()
        # What helped before comes first, what did harm last.
        rules = sorted(self._RULES, key=lambda r: -experience.get(r[1].replace("_", " "), 0))
        for kind, element, text, position in rules:
            if improvement_type not in ("auto", "performance", kind) or parsed[element]:
                continue
            improved = f"{text} {prompt}" if position == "start" else f"{prompt.rstrip()}\n\n{text}"
            if improved not in tried:
                reason = f"Added missing {element.replace('_', ' ')} ({kind})"
                return PromptImprovement(prompt, improved, reason, 0.4, "rules")
        return PromptImprovement(prompt, prompt, "No further rule applies", 0.0, "none")

    def get_improvement_history(self, function_id: str) -> list[dict[str, Any]]:
        """Better prompts that were found or proposed for a function, newest first."""
        return self.storage.get_prompt_improvements(function_id)
