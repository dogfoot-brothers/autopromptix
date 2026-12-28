"""Compares saved prompts, and models, side by side on groups of test cases."""

import uuid
from collections import defaultdict
from statistics import mean
from typing import Any, Optional

from .diagnosis import CASE_TYPES, diagnose
from .evidence import UNLIKELY, chance_of_lead
from .llm_integration import provider_for
from .storage import StorageManager, timestamp
from .test_runner import TestRunner

GROUPINGS = ("tag", "type")
MAX_VARIANTS = 12
ALL_CASES = "All cases"


class PromptComparison:
    """Runs a function's cases with several prompts and models and compares per scenario."""

    def __init__(self, storage: StorageManager, runner: TestRunner):
        self._storage = storage
        self._runner = runner

    def compare(
        self,
        function_id: str,
        versions: Optional[list[int]] = None,
        models: Optional[list[str]] = None,
        group_by: str = "tag",
        test_cases: Optional[list] = None,
        concurrency: Optional[int] = None,
        repeat: Optional[int] = None,
    ) -> dict[str, Any]:
        """Measure the prompt in the code and saved ``versions``, with each of ``models``.

        ``models`` are written as ``openai`` or ``openai:gpt-4o``. Without them, the function's
        usual model answers. A scenario is a tag of the cases, or their type. The result is kept,
        but does not count as a test run of the function.
        """
        versions, models = versions or [], models or []
        if group_by not in GROUPINGS:
            raise ValueError(f"group_by must be one of {', '.join(GROUPINGS)}")
        for name, values, kind in (("versions", versions, int), ("models", models, str)):
            if not isinstance(values, list) or not all(type(v) is kind for v in values):
                raise ValueError(
                    f"{name} must be a list of {'numbers' if kind is int else 'names'}"
                )
        versions, models = list(dict.fromkeys(versions)), list(dict.fromkeys(models))
        prompts = {}
        for number in versions:
            saved = self._storage.get_prompt_version(function_id, number)
            if saved is None:
                raise ValueError(f"{function_id} has no prompt version {number}")
            prompts[number] = saved["prompt"]
        # Before anything runs: a missing key must not waste the first half.
        providers = [(name, provider_for(name)) for name in models] or [(None, None)]
        total = (len(prompts) + 1) * len(providers)
        if total < 2:
            raise ValueError("Choose at least one saved prompt or two models to compare")
        if total > MAX_VARIANTS:
            raise ValueError(
                f"That makes {total} combinations. At most {MAX_VARIANTS} can be compared at once"
            )

        measurement = self._runner.measurement(function_id, test_cases, concurrency, repeat)
        report, variants = measurement.report, []
        current: Optional[int] = None  # The saved version that equals the prompt in the code.
        for model, provider in providers:
            for number in (None, *prompts):
                if number is not None and number == current:
                    continue
                entry = measurement.measure(None if number is None else prompts[number], provider)
                if len(variants) == 0:
                    if prompts and measurement.obstacle:
                        raise ValueError(measurement.obstacle)
                    same = [n for n, text in prompts.items() if text == report.initial_prompt]
                    current = same[0] if same else None
                    if total == 2 and current is not None:
                        raise ValueError(
                            f"Version {current} is the prompt in the code. Choose another one"
                        )
                version = current if number is None else number
                prompt = report.initial_prompt if number is None else prompts[number]
                variants.append(_variant(entry, version, number is None, model, prompt))

        result = {
            "comparison_id": uuid.uuid4().hex,
            "function_id": function_id,
            "group_by": group_by,
            "case_count": report.case_count,
            "repeat": report.repeat,
            "is_mock": report.is_mock,
            "variants": [{k: v for k, v in x.items() if k != "results"} for x in variants],
            "scenarios": _scenarios(variants, group_by),
            "cases": _side_by_side(variants),
            "notes": list(report.notes),
        }
        if report.is_mock:
            result["notes"].insert(
                0, "The mock provider answered, not a real LLM. The scores compare nothing."
            )
        self._storage.save_comparison(result)
        return {**result, "timestamp": timestamp()}


def _variant(
    entry: dict[str, Any], version: Optional[int], in_code: bool, model: Optional[str],
    prompt: Optional[str],
) -> dict[str, Any]:  # fmt: skip
    if in_code:
        label = f"Version {version} (in the code)" if version else "Prompt in the code"
    else:
        label = f"Version {version}"
    results = entry["results"]
    return {
        "label": f"{label}, {model}" if model else label,
        "version": version,
        "in_code": in_code,
        "model": model,
        "prompt": prompt,
        "score": entry["score"],
        "passed_cases": entry["passed_cases"],
        "errors": sum(not r.success for r in results),
        "scoring_errors": entry["scoring_errors"],
        "average_seconds": mean(r.duration for r in results),
        # Whether the cache answered, so that the seconds say little.
        "cached": any(r.cached for r in results),
        # What all cases together needed, as if nothing came from the cache. None: unknown.
        **{name: entry[name] for name in ("input_tokens", "output_tokens", "cost")},
        "results": results,
    }


def _scenarios(variants: list[dict[str, Any]], group_by: str) -> list[dict[str, Any]]:
    members: dict[str, list[int]] = defaultdict(list)
    for index, result in enumerate(variants[0]["results"]):
        if group_by == "type":
            names = [CASE_TYPES[result.metadata["type"]].capitalize()]
        else:
            names = list(dict.fromkeys(map(str, result.metadata["tags"]))) or ["Without a tag"]
        for name in names:
            members[name].append(index)
    everything = list(range(len(variants[0]["results"])))
    groups = [(ALL_CASES, everything), *sorted(members.items())]
    return [_scenario(name, cases, variants) for name, cases in groups]


def _scenario(name: str, cases: list[int], variants: list[dict[str, Any]]) -> dict[str, Any]:
    scores = []
    for variant in variants:
        chosen = [variant["results"][i] for i in cases]
        weight = sum(r.weight for r in chosen)
        scores.append(
            {
                "score": sum(r.score * r.weight for r in chosen) / weight if weight else None,
                "passed_cases": sum(r.passed for r in chosen),
                # An average with answers that could not be scored says nothing.
                "complete": not any(r.success and r.error for r in chosen),
            }
        )
    ranked = sorted(
        (i for i, s in enumerate(scores) if s["score"] is not None and s["complete"]),
        key=lambda i: -scores[i]["score"],
    )
    best, clear = None, False
    if len(ranked) > 1 and scores[ranked[0]]["score"] > scores[ranked[1]]["score"] + 1e-9:
        best = ranked[0]
        first, second = (variants[i]["results"] for i in ranked[:2])
        lead = [(first[i].score - second[i].score) * first[i].weight for i in cases]
        clear = chance_of_lead(lead) <= UNLIKELY
    return {"name": name, "cases": len(cases), "scores": scores, "best": best, "clear": clear}


def _side_by_side(variants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for index, first in enumerate(variants[0]["results"]):
        answers = []
        for variant in variants:
            result = variant["results"][index].to_dict()
            found = diagnose(result)
            answers.append(
                {
                    **{k: result[k] for k in ("actual_output", "score", "passed", "error")},
                    "diagnosis": found["label"] if found else None,
                }
            )
        rows.append(
            {
                "test_name": first.test_name,
                "input": first.input,
                "expected_output": first.expected_output,
                "tags": first.metadata["tags"],
                "type": first.metadata["type"],
                "answers": answers,
            }
        )
    return rows
