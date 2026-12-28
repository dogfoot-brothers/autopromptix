"""Why test cases fail, what to do about it, and where failures concentrate.

The diagnosis follows fixed rules. :func:`explain_failures` asks the LLM as well, if there is one.
"""

import json
import re
from collections import Counter, defaultdict
from typing import Any, Iterable, Optional

from .evidence import UNLIKELY, chance_of_share
from .llm_integration import ask_llm, get_provider, json_task, parse_json_object
from .runtime import run_sync
from .scorer import tokenize
from .storage import StorageManager
from .test_runner import BASELINE
from .usage import working_as
from .values import to_text

# What can be wrong with a result, and its name for people.
DIAGNOSES = {
    "error": "The function raised an error",
    "scoring_error": "The answer could not be scored",
    "empty": "Empty answer",
    "refusal": "The model declined",
    "wrong_language": "Wrong language",
    "wrong_format": "Wrong format",
    "extra_text": "Extra text around the right answer",
    "wrong_content": "Wrong content",
}
# Texts from this many words on are free text rather than a label.
FREE_TEXT_WORDS = 8
MAX_EXPLAINED = 10


# Language -------------------------------------------------------------------

_SCRIPTS = {
    "Korean": "\uac00-\ud7af\u1100-\u11ff\u3130-\u318f",
    "Japanese": "\u3040-\u30ff",
    "Chinese": "\u3400-\u9fff",
    "Cyrillic": "\u0400-\u04ff",
    "Greek": "\u0370-\u03ff",
    "Arabic": "\u0600-\u06ff",
    "Hebrew": "\u0590-\u05ff",
    "Thai": "\u0e00-\u0e7f",
    "Hindi": "\u0900-\u097f",
    "Latin": "A-Za-z\u00c0-\u024f",
}
# Frequent words that the other languages do not share.
_COMMON_WORDS = {
    "English": "the and is are of to this that with for not it was you have",
    "German": "der die das und ist nicht ein eine mit für auf sie ich zu den",
    "French": "le les et est une des pour pas dans vous que qui sur avec du",
    "Spanish": "el los las y es una por para con no que del se muy su",
    "Italian": "il gli e è una per non con che di sono della questo molto si",
    "Portuguese": "o os e é uma por para com não que do da se muito em",
}
_COMMON_WORDS_SETS = {name: set(words.split()) for name, words in _COMMON_WORDS.items()}


def _script(text: str) -> Optional[str]:
    """The writing system that most letters belong to."""
    counts = {name: len(re.findall(f"[{letters}]", text)) for name, letters in _SCRIPTS.items()}
    letters = sum(counts.values())
    if letters < 2:
        return None
    if counts["Japanese"] >= 0.1 * letters:  # Mixed with Chinese characters.
        return "Japanese"
    name = max(counts, key=lambda n: counts[n])
    return name if counts[name] >= 0.6 * letters else None


def language(text: str) -> Optional[str]:
    """The language of a text, or None if that is not clear. Short Latin texts never are."""
    script = _script(text)
    if script != "Latin":
        return script
    words = re.findall(r"[^\W\d_]+", text.lower())
    if len(words) < 6:
        return None
    hits = Counter(
        {name: sum(w in known for w in words) for name, known in _COMMON_WORDS_SETS.items()}
    )
    (first, most), (_, second) = hits.most_common(2)
    return first if most >= 3 and most >= 1.5 * second else None


def _other_language(expected: str, actual: str) -> Optional[tuple[str, str]]:
    scripts = _script(expected), _script(actual)
    if None not in scripts and scripts[0] != scripts[1]:
        return scripts
    languages = language(expected), language(actual)
    return languages if None not in languages and languages[0] != languages[1] else None


# Refusals -------------------------------------------------------------------

_CANNOT = r"(?:can(?:no|['’]?)t|am (?:not able|unable) to|['’]m (?:not able|unable) to|won['’]t)"
_REFUSALS = re.compile(
    "|".join(
        (
            rf"\bI(?:['’]m| am)? (?:very |so |truly )?sorry,?\s*(?:but )?(?:as an AI[^.]*?,\s*)?"
            rf"I ?{_CANNOT}",
            r"\bI ?(?:can(?:no|['’]?)t|won['’]t) (?:help|assist|comply|fulfil|provide|do that|"
            r"answer|support|engage)",
            r"\bI(?:['’]m| am) (?:not able|unable) to (?:help|assist|comply|fulfil|provide|answer)",
            r"\bas an? (?:AI|artificial intelligence)(?: language)?(?: model| assistant)?,? "
            rf"I ?{_CANNOT}",
            r"도와\s?드릴 수 없",
            r"(?:죄송|미안)[^.!?\n]{0,60}(?:수 없|어렵습니다|불가능)",
            r"申し訳[^。\n]{0,40}(?:できません|できかねます)",
            r"(?:抱歉|对不起)[^。\n]{0,20}(?:无法|不能)",
        )
    ),
    re.IGNORECASE,
)


def is_refusal(text: str) -> bool:
    """Whether an answer declines the request. Only its beginning counts."""
    return _REFUSALS.search(text[:300]) is not None


# Rules ----------------------------------------------------------------------


def is_empty(value: Any) -> bool:
    return value is None or value == [] or value == {} or not str(value).strip()


def _load(text: str) -> Any:
    """The JSON object or list in a text, or None. Plain numbers and words do not count."""
    if text.lstrip()[:1] not in ("{", "["):
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _embedded(text: str) -> Any:
    """The first JSON object or list inside a text."""
    decoder = json.JSONDecoder()
    for start in re.finditer(r"[{\[]", text):
        try:
            return decoder.raw_decode(text, start.start())[0]
        except ValueError:
            continue
    return None


def _occurs(expected: str, text: str) -> bool:
    """Whether the expected answer stands in the text as it is, and not negated."""
    pattern = r"\s+".join(map(re.escape, expected.split()))
    found = re.search(rf"(?<![\w.,-]){pattern}(?!\w|[.,]\d)", text, re.IGNORECASE)
    if found is None and re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", expected):
        found = re.search(pattern, text)  # Particles are attached to the word.
    if found is None:
        return False
    before = text[: found.start()].lower().split()[-3:]
    return not {"not", "no", "never", "isn't", "isn’t", "neither", "cannot"} & set(before)


def _numbers(text: str) -> list[str]:
    return re.findall(r"-?\d+(?:[.,]\d+)*", text)


def _finding(kind: str, explanation: str, suggestion: str) -> dict[str, str]:
    return {
        "kind": kind,
        "label": DIAGNOSES[kind],
        "explanation": explanation,
        "suggestion": suggestion,
        "method": "rules",
    }


def _quote(text: str, limit: int = 60) -> str:
    text = " ".join(text.split())
    return f'"{text if len(text) <= limit else text[:limit] + "…"}"'


def _about_error(error: str) -> dict[str, str]:
    if re.search(r"rate.?limit|\b429\b|too many requests|quota", error, re.IGNORECASE):
        advice = "The provider limits requests. Lower the concurrency, or wait and run it again."
    elif re.search(r"timeout|timed out", error, re.IGNORECASE):
        advice = "Allow more time, or ask for a shorter answer. Then run it again."
    elif re.search(r"JSON|KeyError|Expecting value", error):
        advice = (
            "The function could not read the answer. Ask for JSON only, name the fields in the "
            "prompt, and handle an answer that is not valid."
        )
    else:
        advice = "Fix the function for this input. The prompt was not judged."
    return _finding("error", error, advice)


def _about_json(expected: Any, value: Any, text: str) -> dict[str, str]:
    """``value`` is what came back, if it is structured. ``expected`` always is."""
    inside = _embedded(text) if value is None else None
    if inside is not None:
        if inside == expected:
            return _finding(
                "extra_text",
                "The expected JSON is there, with other text around it.",
                "Say: reply with only the JSON, no introduction and no code fence. Or read the "
                "JSON out of the answer in your function.",
            )
        value = inside
    if value is None:
        return _finding(
            "wrong_format",
            "JSON was expected, but the answer is plain text.",
            "Say that the answer must be JSON only, and show one complete example.",
        )
    if type(value) is not type(expected):
        names = {dict: "an object", list: "a list"}
        return _finding(
            "wrong_format",
            f"{names[type(expected)].capitalize()} was expected, not "
            f"{names.get(type(value), 'a single value')}.",
            "Show the exact JSON in the prompt.",
        )
    if isinstance(expected, dict) and set(value) != set(expected):
        missing, extra = set(expected) - set(value), set(value) - set(expected)
        parts = [f"missing: {', '.join(sorted(map(str, missing)))}"] if missing else []
        parts += [f"not expected: {', '.join(sorted(map(str, extra)))}"] if extra else []
        return _finding(
            "wrong_format",
            f"The JSON has other fields ({'; '.join(parts)}).",
            "List the field names in the prompt and say that all of them are required and no "
            "others allowed.",
        )
    wrong = (
        [str(key) for key in expected if value[key] != expected[key]]
        if isinstance(expected, dict)
        else []
    )
    where = f" in: {', '.join(sorted(wrong))}" if wrong else ""
    return _finding(
        "wrong_content",
        f"The form is right, the values differ{where}.",
        "Explain in the prompt how these values are found, with an example like this input.",
    )


def diagnose(result: dict[str, Any], answers: Iterable[str] = ()) -> Optional[dict[str, str]]:
    """What is wrong with a result, or None if it passed.

    ``answers`` are the expected outputs of the other cases. They tell a right answer with extra
    text from one that merely lists all possible answers.
    """
    if result["passed"]:
        return None
    if result.get("error"):
        if not result["success"]:
            return _about_error(result["error"])
        return _finding(
            "scoring_error",
            result["error"],
            "Fix the scorer or run it again. This says nothing about the prompt.",
        )
    expected, actual = result.get("expected_output"), result.get("actual_output")
    if is_empty(actual) and not (expected is not None and is_empty(expected)):
        return _finding(
            "empty",
            "The function returned nothing.",
            "Check that the function returns the answer and that max_tokens is large enough. Say "
            "in the prompt what to answer when the input is unclear.",
        )
    text = to_text(actual) or ""
    if is_refusal(text) and not is_refusal(to_text(expected) or ""):
        return _finding(
            "refusal",
            f"The model declined: {_quote(text)}",
            "Say in the prompt what the task is for and that such inputs are allowed and expected.",
        )
    if expected is None:
        return _finding(
            "wrong_content",
            f"The scorer gave {result['score']:.2f}. There is no expected output to compare with.",
            "Add an expected output to this case, so that the reason becomes visible.",
        )

    wanted = to_text(expected) or ""
    structured = expected if isinstance(expected, (dict, list)) else _load(wanted)
    if structured is not None:
        value = actual if isinstance(actual, (dict, list)) else _load(text)
        return _about_json(structured, value, text)
    if isinstance(actual, (dict, list)):
        return _finding(
            "wrong_format",
            "Plain text was expected, but the answer is structured.",
            "Say that the answer must be plain text, and show one example.",
        )
    languages = _other_language(wanted, text)
    if languages:
        return _finding(
            "wrong_language",
            f"The answer is in {languages[1]}, {languages[0]} was expected.",
            "Name the language of the answer in the prompt, whatever the language of the input.",
        )
    same_words = tokenize(wanted) == tokenize(text) != []
    if same_words and _numbers(wanted) == _numbers(text):
        return _finding(
            "wrong_format",
            "The words are right, but not capitals, punctuation or markup.",
            f"Show the exact form in the prompt: {_quote(wanted)}, with nothing added. Or make "
            "the scorer less strict.",
        )
    if wanted.strip() and _occurs(wanted, text):
        others = {
            a for a in answers
            if a.strip() and a.lower() != wanted.lower() and _occurs(a, text)
            and a.lower() not in wanted.lower()
        }  # fmt: skip
        if not others:
            return _finding(
                "extra_text",
                f"{_quote(wanted)} is in the answer, with other text around it.",
                f"Say: reply with only {_quote(wanted)} or the like, no explanation.",
            )
        return _finding(
            "wrong_content",
            f"The answer names several possible answers: {_quote(text)}",
            "Say that exactly one answer must be chosen, and how to decide when unsure.",
        )
    if len(tokenize(wanted)) >= FREE_TEXT_WORDS:
        advice = "Say in the prompt which points an answer must contain."
        if (result.get("metadata") or {}).get("scoring") == "similarity":
            advice += (
                ' If the meaning is already right, use scorer="llm": the default compares words.'
            )
        return _finding("wrong_content", "The answer differs from the expected text.", advice)
    return _finding(
        "wrong_content",
        f"{_quote(wanted)} was expected, not {_quote(text)}.",
        f"Explain in the prompt when {_quote(wanted)} is right, and add an example of such a case.",
    )


def _baseline(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in report["results"] if r["prompt_version"] == BASELINE]


def _label(value: Any) -> Optional[str]:
    """A short expected output, such as a category. Free text cannot be grouped."""
    text = to_text(value)
    short = text is not None and text.strip() and len(text) <= 60
    return text.strip() if short and len(tokenize(text)) < FREE_TEXT_WORDS else None


def diagnose_run(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The diagnosis of every case that the unchanged function failed."""
    results = _baseline(report)
    answers = {a for a in (_label(r["expected_output"]) for r in results) if a}
    found = [(result, diagnose(result, answers)) for result in results]
    return [{"test_name": result["test_name"], **finding} for result, finding in found if finding]


# With an LLM ----------------------------------------------------------------


def _shorten(value: Any) -> Optional[str]:
    text = to_text(value)
    return text if text is None or len(text) <= 1500 else text[:1500] + " [shortened]"


def explain_failures(
    report: dict[str, Any], provider_type: Optional[str] = None
) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Have the LLM explain the failed cases of a run, in one request.

    Returns the diagnoses and a note if some or all of them still come from the rules.
    """
    found = diagnose_run(report)
    if not found:
        return found, None
    if get_provider(provider_type).is_mock:
        return found, "There is no LLM, so these come from fixed rules. Set an API key."
    results = {r["test_name"]: r for r in _baseline(report)}
    asked = found[:MAX_EXPLAINED]
    message = json_task(
        "You find out why an AI function failed test cases. For each case name the cause in one "
        "sentence and one concrete change of the prompt that fixes the general problem. Do not "
        "suggest to copy the test case into the prompt.",
        '{"cases": [{"number": <number of the case>, "kind": "<one of '
        f'{", ".join(DIAGNOSES)}>", "cause": "<one sentence>", "suggestion": "<one sentence>"}}]}}',
        {
            "prompt": report["initial_prompt"],
            "cases": [
                {
                    "number": number,
                    "input": _shorten(results[f["test_name"]]["input"]),
                    "expected": _shorten(results[f["test_name"]]["expected_output"]),
                    "actual": _shorten(results[f["test_name"]]["actual_output"]),
                    "error": results[f["test_name"]]["error"],
                    "first_guess": f["kind"],
                }
                for number, f in enumerate(asked, 1)
            ],
        },
    )
    try:
        with working_as("analysis", report["function_id"]):
            cases = parse_json_object(run_sync(ask_llm(*message, provider_type))).get("cases")
    except Exception as error:
        return found, f"The LLM could not be asked, so these come from fixed rules: {error}"
    answered = 0
    for case in cases if isinstance(cases, list) else []:
        number = case.get("number") if isinstance(case, dict) else None
        texts = [case.get(k) for k in ("cause", "suggestion")] if number is not None else []
        if number not in range(1, len(asked) + 1) or not all(
            isinstance(t, str) and t.strip() for t in texts
        ):
            continue
        kind = case.get("kind") if case.get("kind") in DIAGNOSES else asked[number - 1]["kind"]
        asked[number - 1].update(_finding(kind, *texts), method="llm")
        answered += 1
    rest = len(found) - answered
    return found, f"{rest} of {len(found)} cases were explained by fixed rules." if rest else None


# Patterns -------------------------------------------------------------------

CASE_TYPES = {
    "test_cases": "ordinary cases", "edge_cases": "edge cases", "negative_cases": "negative cases",
}  # fmt: skip
# Fewer different cases than this, in a group or outside it, are not judged.
MIN_GROUP = 3


class FailureAnalysis:
    """Finds what failing cases have in common. Nothing here calls an LLM."""

    def __init__(self, storage: StorageManager):
        self._storage = storage

    def patterns(self, function_id: Optional[str] = None, runs: int = 10) -> dict[str, Any]:
        """Group the failures of the newest runs and say where they concentrate."""
        reports = self._storage.get_run_reports(function_id, limit=runs)
        found = self.cases(reports)
        groups = [
            *(self._groups(found, "function", lambda c: [c["function_id"]])
              if function_id is None else []),
            *self._groups(found, "tag", lambda c: c["tags"]),
            *self._groups(
                found, "type", lambda c: [CASE_TYPES.get(c["type"], c["type"])] if c["type"] else []
            ),
            *self._groups(
                found, "expected output", lambda c: [c["expected"]] if c["expected"] else []
            ),
        ]  # fmt: skip
        return {
            "runs": len(reports),
            "cases": len(found),
            "failed_cases": sum(case["failed"] for case in found),
            "diagnoses": self._diagnoses(found),
            "groups": groups,
            "concentrations": [
                f"{group['failed']} of {group['cases']} cases with the {group['dimension']} "
                f"{_quote(group['value'])} fail. Elsewhere it is {group['other_failed']} of "
                f"{group['other_cases']}."
                for group in groups
                if group["concentrated"]
            ],
        }

    @staticmethod
    def label(kind: str) -> str:
        """What people call a kind of failure."""
        return DIAGNOSES[kind]

    @staticmethod
    def cases(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Every case of the ``reports`` (newest first) with the ``kinds`` of its failures.

        A case that ran several times counts once, as failed if it failed at least every second
        time. So ten runs of the same case do not look like ten pieces of evidence.
        """
        cases: dict[tuple, dict[str, Any]] = {}
        for report in reports:  # Newest first, so the newest answer is the example.
            diagnoses = {d["test_name"]: d for d in diagnose_run(report)}
            for result in _baseline(report):
                key = (report["function_id"], result["test_name"], repr(result["input"]))
                metadata = result.get("metadata") or {}
                case = cases.setdefault(
                    key,
                    {
                        "function_id": report["function_id"],
                        "test_name": result["test_name"],
                        "tags": metadata.get("tags") or [],
                        "type": metadata.get("type"),
                        "expected": _label(result["expected_output"]),
                        "ran": 0,
                        "kinds": Counter(),
                    },
                )
                case["ran"] += 1
                if result["test_name"] in diagnoses:
                    case["kinds"][diagnoses[result["test_name"]]["kind"]] += 1

        for case in cases.values():
            case["failed"] = 2 * sum(case["kinds"].values()) >= case["ran"]
        return list(cases.values())

    @staticmethod
    def _diagnoses(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_kind = defaultdict(list)
        for case in cases:
            if case["failed"]:
                by_kind[case["kinds"].most_common(1)[0][0]].append(case)
        return [
            {
                "kind": kind,
                "label": DIAGNOSES[kind],
                "cases": len(members),
                "examples": [case["test_name"] for case in members[:5]],
            }
            for kind, members in sorted(by_kind.items(), key=lambda item: -len(item[1]))
        ]

    @staticmethod
    def _groups(cases: list[dict[str, Any]], dimension: str, values) -> list[dict[str, Any]]:
        members = defaultdict(list)
        for case in cases:
            for value in dict.fromkeys(values(case)):
                members[value].append(case)
        # The more groups are looked at, the easier one of them stands out by chance.
        limit = UNLIKELY / max(1, len(members))
        failed_overall = sum(case["failed"] for case in cases)
        groups = []
        for value, inside in members.items():
            failed = sum(case["failed"] for case in inside)
            others = len(cases) - len(inside)
            other_failed = failed_overall - failed
            groups.append(
                {
                    "dimension": dimension,
                    "value": value,
                    "cases": len(inside),
                    "failed": failed,
                    "other_cases": others,
                    "other_failed": other_failed,
                    "concentrated": min(len(inside), others) >= MIN_GROUP
                    and chance_of_share(failed, len(inside), other_failed, others) <= limit,
                    "examples": [case["test_name"] for case in inside if case["failed"]][:5],
                }
            )
        groups = [group for group in groups if group["failed"]]
        return sorted(groups, key=lambda g: (-g["failed"] / g["cases"], -g["failed"]))
