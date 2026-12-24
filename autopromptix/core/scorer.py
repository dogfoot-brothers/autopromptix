"""Scoring functions. Every score is between 0 and 1.

The text metrics compare words, not meaning: a correct paraphrase scores low.
Use an LLM judge (``scorer="llm"``) when meaning matters. ``SCORERS`` are the others that a test
can choose by name.
"""

import json
import math
import re
from collections import Counter
from typing import Any, Callable, Optional

from rapidfuzz.distance import LCSseq

from .llm_integration import ask_llm, json_task, parse_json_object
from .runtime import run_sync
from .usage import working_as
from .values import check_known, is_number, to_text

# Chinese, Japanese and Korean text has no reliable word boundaries (Korean
# attaches particles to words), so those runs are compared by character pairs.
_CJK = "\u1100-\u11ff\u3040-\u30ff\u3130-\u318f\u3400-\u9fff\uac00-\ud7af"
_TOKENS = re.compile(rf"[{_CJK}]+|[^\W_{_CJK}]+")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for run in _TOKENS.findall(text.lower()):
        if re.match(f"[{_CJK}]", run) and len(run) > 1:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
        else:
            tokens.append(run)
    return tokens


def cosine_similarity(text1: str, text2: str) -> float:
    """Cosine of the two texts' word counts."""
    a, b = Counter(tokenize(text1)), Counter(tokenize(text2))
    if not a or not b:
        return 0.0
    dot = sum(count * b[token] for token, count in a.items())
    norms = math.sqrt(sum(c * c for c in a.values()) * sum(c * c for c in b.values()))
    return min(dot / norms, 1.0)


def rouge_l_score(text1: str, text2: str) -> float:
    """ROUGE-L F-measure: the longest word sequence both texts share, in order."""
    a, b = tokenize(text1), tokenize(text2)
    if not a or not b:
        return 0.0
    return 2 * LCSseq.similarity(a, b) / (len(a) + len(b))


def contains(text: str, word: str) -> bool:
    """Whether ``word`` occurs in ``text``, ignoring case.

    Latin words must match whole, so "can" is not found in "cannot".
    """
    word = word.strip()
    if not word:
        return False
    if re.search(f"[{_CJK}]", word):
        return word.lower() in text.lower()
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text, re.I | re.A) is not None


def keyword_coverage(text: str, keywords: Optional[list[str]]) -> float:
    """Share of the keywords that occur in the text."""
    if not keywords:
        return 1.0
    return sum(contains(text, keyword) for keyword in keywords) / len(keywords)


def structure_score(text: str) -> float:
    """Rough measure of layout: headings, lists, paragraphs and length."""
    score = 0.0
    if re.search(r"^\s*(#+|\d+\.)\s+", text, re.MULTILINE):
        score += 0.3
    if re.search(r"^\s*[-*•]\s+", text, re.MULTILINE):
        score += 0.2
    if len([p for p in text.split("\n\n") if p.strip()]) > 1:
        score += 0.2
    words = len(text.split())
    if 50 <= words <= 500:
        score += 0.3
    elif words > 500:
        score += 0.2
    elif words > 20:
        score += 0.1
    return min(score, 1.0)


def similarity_score(output: Any, expected: Any) -> float:
    """How close an output is to the expected one. Equal values score 1."""
    if output == expected:
        return 1.0
    output_text, expected_text = to_text(output) or "", to_text(expected) or ""
    if " ".join(output_text.lower().split()) == " ".join(expected_text.lower().split()):
        return 1.0
    return (
        cosine_similarity(output_text, expected_text) + rouge_l_score(output_text, expected_text)
    ) / 2


def exact_score(output: Any, expected: Any) -> float:
    """1 if the output is the expected one apart from case and spaces, else 0."""
    if output == expected:
        return 1.0
    texts = [" ".join((to_text(value) or "").lower().split()) for value in (output, expected)]
    return float(texts[0] == texts[1])


def contains_score(output: Any, expected: Any) -> float:
    """Whether the expected text occurs in the output, as whole words and in any case.

    For a list of texts, the share of them that occur.
    """
    wanted = expected if isinstance(expected, (list, tuple, set)) else [expected]
    words = [to_text(word) or "" for word in wanted]
    if not any(word.strip() for word in words):
        raise ValueError("There is no expected text to look for")
    return keyword_coverage(to_text(output) or "", words)


def json_score(output: Any, expected: Any) -> float:
    """Share of the expected fields that the JSON in the output has with the same value.

    Other fields do not matter. An output that is not JSON gets 0, also if it is JSON with text
    around it, since a program could not read that either.
    """
    if isinstance(expected, str):
        expected = json.loads(expected)
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except json.JSONDecodeError:
            return 0.0
    if not isinstance(expected, dict) or not expected:
        return float(output == expected)
    if not isinstance(output, dict):
        return 0.0
    missing = object()
    return sum(output.get(k, missing) == v for k, v in expected.items()) / len(expected)


# By the name that a test gives as its ``scorer``. "llm" needs more than these two arguments.
SCORERS: dict[str, Callable[[Any, Any], float]] = {
    "similarity": similarity_score,
    "exact": exact_score,
    "contains": contains_score,
    "json": json_score,
}


def _metrics(output: str, expected_output: str, keywords: Optional[list[str]]) -> dict[str, float]:
    return {
        "cosine": cosine_similarity(output, expected_output),
        "rouge": rouge_l_score(output, expected_output),
        "keywords": keyword_coverage(output, keywords),
        "structure": structure_score(output),
    }


def composite_score(
    output: str,
    expected_output: str,
    keywords: Optional[list[str]] = None,
    weights: Optional[dict[str, float]] = None,
) -> float:
    """Weighted mean of the cosine, rouge, keywords and structure scores."""
    weights = weights or {"cosine": 0.3, "rouge": 0.3, "keywords": 0.2, "structure": 0.2}
    scores = _metrics(output, expected_output, keywords)
    total = sum(weights.get(metric, 0) for metric in scores)
    if total <= 0:
        raise ValueError("At least one weight must be greater than 0")
    return sum(score * weights.get(metric, 0) for metric, score in scores.items()) / total


def final_score_with_forbidden_check(
    base_score: float, output: str, forbidden_words: Optional[list[str]]
) -> float:
    """Subtract 0.3 for one forbidden word, 0.6 for more."""
    found = sum(contains(output, word) for word in forbidden_words or [])
    return max(0.0, base_score - (0.0 if found == 0 else 0.3 if found == 1 else 0.6))


def evaluate_prompt_quality(
    output: str,
    expected_output: str,
    keywords: Optional[list[str]] = None,
    forbidden_words: Optional[list[str]] = None,
    custom_criteria: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Score an output on every text metric and return the breakdown.

    ``custom_criteria`` may hold ``min_length`` and ``max_length`` (in words) and
    ``contains_phrase``. Together they make up 20% of the final score.
    """
    base_score = composite_score(output, expected_output, keywords)
    after_penalty = final_score_with_forbidden_check(base_score, output, forbidden_words)

    checks = {
        "min_length": lambda limit: len(output.split()) >= limit,
        "max_length": lambda limit: len(output.split()) <= limit,
        "contains_phrase": lambda phrase: phrase.lower() in output.lower(),
    }
    check_known(custom_criteria or {}, checks, "criteria")
    custom = {
        name: 1.0 if checks[name](value) else 0.0 for name, value in (custom_criteria or {}).items()
    }

    metrics = _metrics(output, expected_output, keywords)
    final_score = after_penalty
    if custom:
        final_score = after_penalty * 0.8 + sum(custom.values()) / len(custom) * 0.2
    return {
        "final_score": final_score,
        "base_score": base_score,
        "components": {
            "cosine_similarity": metrics["cosine"],
            "rouge_l": metrics["rouge"],
            "keyword_coverage": metrics["keywords"],
            "structure": metrics["structure"],
            "forbidden_penalty": base_score - after_penalty,
        },
        "custom_criteria": custom,
    }


def parse_grade(value: Any) -> Optional[float]:
    """An LLM's grade from 0 to 100 as a score, or None when it is not a number."""
    return max(0.0, min(1.0, value / 100)) if is_number(value) else None


def llm_judge_score(
    output: Any, expected: Any, input_data: Any = None, provider_type: Optional[str] = None
) -> float:
    """Have the configured LLM grade an output against the expected one."""
    prompt, material = json_task(
        "You grade the output of an AI function. Judge meaning, not wording. If expected is "
        "null, judge how well the output answers the input.",
        '{"score": <number from 0 to 100>, "reasoning": "<one sentence>"}',
        {"input": input_data, "expected": expected, "actual": output},
        purpose="grade",
    )
    with working_as("judge"):
        reply = run_sync(ask_llm(prompt, material, provider_type))
    score = parse_grade(parse_json_object(reply).get("score"))
    if score is None:
        raise ValueError(f"The judge returned no score: {reply[:200]}")
    return score
