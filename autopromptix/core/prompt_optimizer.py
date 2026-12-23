"""Turns a short request into a better prompt by trying and scoring variations."""

import asyncio
import inspect
import logging
from dataclasses import dataclass, replace
from threading import Event
from typing import Any, AsyncIterator, Awaitable, Callable, Optional
from uuid import uuid4

from .budgets import BudgetExceeded
from .llm_integration import ask_llm, get_provider, json_task, parse_json_object
from .scorer import (
    contains,
    keyword_coverage,
    parse_grade,
    similarity_score,
    structure_score,
    tokenize,
)
from .tokens import Ledger
from .usage import active_usage, current_scope, working
from .values import check_known, is_number

logger = logging.getLogger(__name__)

DEFAULT_EXPECTED_OUTPUT = "Clear, specific, and practical response addressing the request"

CRITERIA = ("exclude_keywords", "product_name", "expected_output", "custom_requirements")

# Direction -> (variant name, instruction, words in a request that suggest it).
# Used as given when there is no LLM to analyse the request.
DIRECTIONS = {
    "Structure": (
        "structure",
        "Use a title, a short summary, and clearly headed sections.",
        ("plan", "report", "document", "proposal", "docs", "계획", "보고서", "문서", "제안서"),
    ),
    "Expertise": (
        "professional",
        "Use precise terminology and support claims with data or reasoning.",
        ("analysis", "technical", "api", "architecture", "분석", "기술", "설계"),
    ),
    "Persuasiveness": (
        "persuasive",
        "Lead with the reader's benefit and end with a clear call to action.",
        ("marketing", "sales", "pitch", "investor", "마케팅", "영업", "투자", "광고"),
    ),
    "Actionability": (
        "actionable",
        "Give numbered steps, each with an owner, a deadline and a result.",
        ("steps", "how to", "guide", "checklist", "방법", "가이드", "절차", "체크리스트"),
    ),
    "Specificity": (
        "specific",
        "Include specific numbers and examples.",
        (),
    ),
}


@dataclass
class Request:
    """What the user wants optimized."""

    user_input: str
    expected_output: str
    product_name: str
    exclude_keywords: list[str]
    custom_mutators: list[str]
    evaluation_weights: dict[str, float]

    def requirements(self) -> str:
        """The request's explicit requirements as prompt text."""
        parts = []
        if self.product_name:
            parts.append(
                f"Product/Service name: '{self.product_name}' - include naturally in the response."
            )
        if self.custom_mutators:
            parts.append(
                "Additional requirements:\n" + "\n".join(f"- {m}" for m in self.custom_mutators)
            )
        if self.exclude_keywords:
            parts.append(f"Important: Do not use these words: {', '.join(self.exclude_keywords)}")
        return "".join(f"\n\n{part}" for part in parts)


def build_request(
    user_input: Any,
    expected_output: Any = "",
    product_name: Any = "",
    exclude_keywords: Any = None,
    custom_mutators: Any = None,
    evaluation_weights: Any = None,
) -> Request:
    """Check the arguments and raise ValueError with a readable message."""

    def text(value, name):
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError(f"{name} must be a string")
        return value.strip()

    def texts(value, name):
        if value is None:
            return []
        if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{name} must be a list of strings")
        return [v.strip() for v in value if v.strip()]

    weights = evaluation_weights or {}
    if not isinstance(weights, dict):
        raise ValueError("evaluation_weights must be an object")
    check_known(weights, CRITERIA, "evaluation_weights")
    for name, weight in weights.items():
        if not is_number(weight) or weight < 0:
            raise ValueError(f"evaluation_weights.{name} must be a number of at least 0")

    request = Request(
        text(user_input, "user_input"),
        text(expected_output, "expected_output") or DEFAULT_EXPECTED_OUTPUT,
        text(product_name, "product_name"),
        texts(exclude_keywords, "exclude_keywords"),
        texts(custom_mutators, "custom_mutators"),
        weights,
    )
    if not request.user_input:
        raise ValueError("user_input is required")
    return request


class PromptOptimizer:
    """Generates prompt variations, scores their outputs and refines the best one."""

    def __init__(self, max_generations: int = 2, target_score: float = 0.85):
        self.max_generations = max_generations
        self.target_score = target_score

    async def analyze_user_input(self, user_input: str) -> dict[str, str]:
        """Choose the direction in which to improve the prompt."""
        if not get_provider().is_mock:
            reply = await ask_llm(
                "Choose how a prompt for the user's request should be improved. Directions: "
                "Structure (documents, plans, reports), Expertise (technical terms, data, "
                "analysis), Specificity (numbers, examples), Persuasiveness (for investors or "
                "customers), Actionability (executable steps). Reply with only a JSON object: "
                '{"direction": "<one of the five>", "instructions": "<specific instructions, in '
                'the language of the request>"}',
                user_input,
            )
            data = parse_json_object(reply)
            if data.get("direction") in DIRECTIONS and isinstance(data.get("instructions"), str):
                return {"direction": data["direction"], "instructions": data["instructions"]}
            logger.warning("Unusable analysis, choosing the direction by keywords instead")

        lowered = user_input.lower()
        for direction, (_, instructions, hints) in DIRECTIONS.items():
            if any(contains(lowered, hint) for hint in hints):
                return {"direction": direction, "instructions": instructions}
        return {"direction": "Specificity", "instructions": DIRECTIONS["Specificity"][1]}

    def generate_mutations(
        self, request: Request, analysis: dict[str, str]
    ) -> list[tuple[str, str]]:
        """Build the variations. The first, ``base``, is the request as it came."""
        base = (
            f"User request: {request.user_input}\n\n"
            f"Expected result: {request.expected_output}\n\n"
            "Please provide a specific and practical response that addresses the request."
        )
        full = base + request.requirements()
        variant = DIRECTIONS[analysis["direction"]][0]
        mutations = [
            ("base", base),
            ("custom", full),
            (variant, f"{full}\n\nFollow these instructions:\n{analysis['instructions']}"),
            (
                "format",
                f"{full}\n\nUse this structure:\n- Title\n- Summary: key points in 2-3 lines\n"
                "- Details: numbered steps\n- Conclusion: actionable next steps",
            ),
        ]
        # Without explicit requirements "custom" equals "base".
        return [m for i, m in enumerate(mutations) if m[1] not in [p for _, p in mutations[:i]]]

    async def evaluate_output(self, output: str, request: Request) -> dict[str, Any]:
        """Score an output on every criterion that applies to the request.

        Keywords are checked exactly. The expected output and the custom
        requirements are graded by the LLM, or by word overlap without one.
        """
        breakdown: dict[str, float] = {}
        if request.exclude_keywords:
            found = sum(contains(output, word) for word in request.exclude_keywords)
            breakdown["exclude_keywords"] = 1.0 if found == 0 else 0.6 if found == 1 else 0.0
        if request.product_name:
            breakdown["product_name"] = keyword_coverage(output, [request.product_name])

        method, reasoning = "heuristic", ""
        graded = None
        if not get_provider().is_mock:
            graded = await self._grade(output, request)
        if graded:
            method, reasoning = "llm", graded["reasoning"]
            breakdown["expected_output"] = graded["expected_output"]
            if request.custom_mutators:
                breakdown["custom_requirements"] = graded["custom_requirements"]
        else:
            breakdown["expected_output"] = (
                0.7 * similarity_score(output, request.expected_output)
                + 0.3 * structure_score(output)
            )
            if request.custom_mutators:
                words = set(tokenize(" ".join(request.custom_mutators)))
                breakdown["custom_requirements"] = (
                    len(words & set(tokenize(output))) / len(words) if words else 1.0
                )

        weights = {name: request.evaluation_weights.get(name, 25) for name in breakdown}
        total = sum(weights.values())
        if total == 0:
            weights, total = dict.fromkeys(breakdown, 1), len(breakdown)
        score = sum(breakdown[name] * weight for name, weight in weights.items()) / total
        return {
            "score": score,
            "breakdown": {name: round(value, 3) for name, value in breakdown.items()},
            "method": method,
            "reasoning": reasoning,
        }

    @staticmethod
    async def _grade(output: str, request: Request) -> Optional[dict[str, Any]]:
        message = json_task(
            "Grade a response on two criteria, each from 0 to 100. expected_output: how well it "
            "achieves the expected result. custom_requirements: how many of the requirements it "
            "meets (100 when there are none).",
            '{"expected_output": <number>, "custom_requirements": <number>, '
            '"reasoning": "<what is missing or weak, in one or two sentences>"}',
            {
                "request": request.user_input,
                "expected_result": request.expected_output,
                "requirements": request.custom_mutators,
                "response": output,
            },
            purpose="grade",
        )
        data = parse_json_object(await ask_llm(*message))
        grades = {
            name: parse_grade(data.get(name)) for name in ("expected_output", "custom_requirements")
        }
        if None in grades.values():
            logger.warning("The judge returned no usable grades, using word overlap instead")
            return None
        return {**grades, "reasoning": str(data.get("reasoning") or "")}

    async def refine(self, best: dict[str, Any], request: Request) -> Optional[str]:
        """Have the LLM rewrite the best prompt to fix what the judge criticised."""
        message = json_task(
            "Improve a prompt so that the next response scores higher. Fix the weaknesses the "
            "grader named and keep every requirement.",
            '{"prompt": "<full new prompt>"}',
            {
                "prompt": best["prompt"],
                "scores": best["breakdown"],
                "weaknesses": best["reasoning"],
                "requirements": request.requirements().strip(),
            },
        )
        prompt = parse_json_object(await ask_llm(*message)).get("prompt")
        return prompt if isinstance(prompt, str) and prompt.strip() else None

    async def stream(
        self, request: Request, stop_event: Optional[Event] = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Optimize and yield progress events.

        The last event is ``final_results``, or ``stopped`` when ``stop_event``
        was set. Raises RuntimeError when every variation failed. When a budget is
        used up, the results are those of the variations measured until then.
        """
        ledger = Ledger(uuid4().hex)
        scope = current_scope()
        scope = replace(
            scope, purpose="optimizer", run_id=ledger.id, ledgers=(ledger, *scope.ledgers)
        )
        over_budget: Optional[BudgetExceeded] = None

        async def paid(answer: Awaitable[Any]) -> Any:
            # Not around a yield: there, the caller's code would run with this scope.
            with working(scope):
                return await answer

        def event(kind: str, message: str, **data) -> dict[str, Any]:
            return {"type": kind, "data": {**data, "message": message}}

        def stopped() -> bool:
            return stop_event is not None and stop_event.is_set()

        provider = get_provider()
        yield event("status", "Analyzing the request...", step="analysis")
        analysis = await paid(self.analyze_user_input(request.user_input))
        yield event("analysis", f"Direction: {analysis['direction']}", analysis=analysis)

        queue = self.generate_mutations(request, analysis)
        yield event(
            "mutations",
            f"Generated {len(queue)} variations",
            mutations=[{"name": name, "prompt": prompt} for name, prompt in queue],
        )

        trials: list[dict[str, Any]] = []
        errors: list[str] = []
        generation = 1
        while True:
            for index, (name, prompt) in enumerate(queue):
                if stopped():
                    yield event("stopped", "Optimization stopped")
                    return
                yield event(
                    "evaluation_start",
                    f"Evaluating {name} ({index + 1}/{len(queue)})",
                    name=name,
                    index=index,
                    total=len(queue),
                )
                try:
                    output = await paid(ask_llm(prompt, request.user_input))
                    yield event(
                        "llm_response", f"Got the response for {name}",
                        name=name, prompt=prompt, output=output,
                    )  # fmt: skip
                    evaluation = await paid(self.evaluate_output(output, request))
                except BudgetExceeded as error:
                    over_budget = error
                    break
                except Exception as error:
                    logger.warning("Variation %s failed: %s", name, error)
                    errors.append(f"{name}: {error}")
                    yield event("evaluation_error", f"{name} failed: {error}", name=name)
                    continue
                trial = {"name": name, "prompt": prompt, "output": output, **evaluation}
                trials.append(trial)
                yield event("evaluation_result", f"{name}: {trial['score']:.3f}", trial=trial)

            if over_budget and not trials:
                raise over_budget
            if not trials:
                raise RuntimeError("Every variation failed. " + "; ".join(errors))
            best = max(trials, key=lambda trial: trial["score"])
            if (
                generation >= self.max_generations
                or best["score"] >= self.target_score
                or provider.is_mock
                or over_budget
            ):
                break
            if stopped():
                yield event("stopped", "Optimization stopped")
                return

            yield event("status", "Refining the best variation...", step="refinement")
            try:
                refined = await paid(self.refine(best, request))
            except BudgetExceeded as error:
                over_budget = error
                break
            except Exception as error:
                logger.warning("Refining failed: %s", error)
                refined = None
            if not refined or refined in [trial["prompt"] for trial in trials]:
                break
            generation += 1
            queue = [(f"refined_{generation - 1}", refined)]

        # "base" can be missing when its own call failed.
        base = next((trial for trial in trials if trial["name"] == "base"), None)
        initial = base["score"] if base else None
        improvement = best["score"] - initial if base else None
        message = f"Best: {best['name']} with {best['score']:.3f}"
        if improvement is not None:
            message += f" ({improvement:+.3f} against the plain request)"
        if over_budget:
            message += f". Stopped early. {over_budget}"
        yield event(
            "final_results",
            message,
            best_prompt=best["prompt"],
            best_output=best["output"],
            best_score=round(best["score"], 3),
            best_variant=best["name"],
            initial_score=None if initial is None else round(initial, 3),
            score_improvement=None if improvement is None else round(improvement, 3),
            improvement_achieved=bool(improvement and improvement > 0),
            all_trials=trials,
            total_evaluations=len(trials),
            generations_completed=generation,
            errors=errors,
            provider=provider.name,
            # Mock output ignores the prompt, so its scores compare nothing.
            is_mock=provider.is_mock,
            evaluation_method=best["method"],
            usage=ledger.summary(active_usage().prices()),
            # Why a budget ended it early, or None.
            stopped=str(over_budget) if over_budget else None,
        )

    async def optimize(
        self, request: Request, on_progress: Optional[Callable[[str], None]] = None
    ) -> dict[str, Any]:
        """Optimize and return the final results. ``on_progress`` gets a message per step."""
        async for update in self.stream(request):
            if update["type"] == "final_results":
                return update["data"]
            if on_progress:
                on_progress(update["data"]["message"])
        raise RuntimeError("The optimization ended without a result")


MAX_REQUESTS = 100


async def optimize_many(
    requests: list[dict[str, Any]], concurrency: int = 3
) -> list[dict[str, Any]]:
    """Optimize several prompts, a few at the same time.

    Every request is a dict with the arguments of :func:`build_request`. The
    results are in the same order. A failed one is ``{"error": message}``.
    """
    if not isinstance(requests, list) or not 1 <= len(requests) <= MAX_REQUESTS:
        raise ValueError(f"requests must be a list of 1 to {MAX_REQUESTS} requests")
    if not is_number(concurrency) or concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    fields = list(inspect.signature(build_request).parameters)
    checked = []
    for number, data in enumerate(requests, 1):
        try:
            if not isinstance(data, dict):
                raise ValueError("it must be an object")
            check_known(data, fields, "field")
            checked.append(build_request(**{"user_input": "", **data}))
        except ValueError as error:
            raise ValueError(f"Request {number}: {error}") from error
    slots = asyncio.Semaphore(int(concurrency))

    async def work(request: Request) -> dict[str, Any]:
        async with slots:
            try:
                return await PromptOptimizer().optimize(request)
            except Exception as error:
                logger.warning("An optimization failed: %s", error)
                stopped = {"stopped": str(error)} if isinstance(error, BudgetExceeded) else {}
                return {"error": str(error), **stopped}

    return list(await asyncio.gather(*map(work, checked)))


async def optimize_prompt_simple(
    user_input: str,
    expected_output: str = "",
    product_name: str = "",
    exclude_keywords: Optional[list[str]] = None,
    custom_mutators: Optional[list[str]] = None,
    evaluation_weights: Optional[dict[str, float]] = None,
) -> dict[str, Any]:
    """Optimize a prompt and return the final results."""
    return await PromptOptimizer().optimize(
        build_request(
            user_input, expected_output, product_name,
            exclude_keywords, custom_mutators, evaluation_weights,
        )  # fmt: skip
    )


async def optimize_prompt_streaming(
    user_input: str,
    expected_output: str = "",
    product_name: str = "",
    exclude_keywords: Optional[list[str]] = None,
    custom_mutators: Optional[list[str]] = None,
    evaluation_weights: Optional[dict[str, float]] = None,
    stop_event: Optional[Event] = None,
) -> AsyncIterator[dict[str, Any]]:
    """Optimize a prompt and yield progress events, see PromptOptimizer.stream."""
    request = build_request(
        user_input, expected_output, product_name,
        exclude_keywords, custom_mutators, evaluation_weights,
    )  # fmt: skip
    async for update in PromptOptimizer().stream(request, stop_event):
        yield update
