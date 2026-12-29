"""Cases from public datasets for improvement.py.

The files are not part of this repository. They are downloaded once to benchmarks/data, always in
the same version, and checked. Which cases are taken is fixed too, so everybody measures the same.
"""

import csv
import hashlib
import io
import json
import os
import random
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from rapidfuzz import fuzz

DATA = Path(__file__).resolve().parent / "data"
SEED = 7
# Two inputs that are more alike than this (0 to 100) count as the same question.
ALIKE = 80

Rows = list[tuple[str, str]]


def _transfers(text: str) -> Rows:
    """The questions about transfers: ten of the 77 intents, and easily mixed up."""
    rows = csv.DictReader(io.StringIO(text, newline=""))
    return [(row["text"], row["category"]) for row in rows if "transfer" in row["category"]]


def _big_bench(text: str) -> Rows:
    return [(row["input"], row["target"]) for row in json.loads(text)["examples"]]


@dataclass(frozen=True)
class Dataset:
    url: str
    sha256: str
    read: Callable[[str], Rows]
    # Cases for each answer. All answers are equally frequent, so guessing gains nothing.
    search: int
    check: int


_BIG_BENCH = (
    "https://raw.githubusercontent.com/suzgunmirac/BIG-Bench-Hard/"
    "9ee07bd481feebf959a6b59d61ea57bdcf30964d/bbh/"
)
DATASETS = {
    "banking": Dataset(
        "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/"
        "9d081458ff52e53cf7e848f414e6e9344e4e6696/banking_data/test.csv",
        "d12d6e3bc4c3103966ae786dc435913c0c563dfa328f5a3646d0e62cfeeb474d",
        _transfers, search=3, check=10,
    ),
    "snarks": Dataset(
        _BIG_BENCH + "snarks.json",
        "54a0661fe2de06167645a4965e6bcf963c4ba307e76262a7c750998b0e3d0d0e",
        _big_bench, search=15, check=50,
    ),
    "causality": Dataset(
        _BIG_BENCH + "causal_judgement.json",
        "6e8bca44dd402008ed41c07a3d0a1d5e7b03db7001a7e002fcdf4c60985ea081",
        _big_bench, search=10, check=20,
    ),
}  # fmt: skip


def download(name: str) -> str:
    """The text of a dataset. Only the first call needs the network."""
    dataset = DATASETS[name]
    file = DATA / f"{name}{Path(dataset.url).suffix}"
    if file.is_file():
        content = file.read_bytes()
    else:
        with urllib.request.urlopen(dataset.url, timeout=60) as reply:
            content = reply.read()
    if hashlib.sha256(content).hexdigest() != dataset.sha256:
        raise ValueError(f"{file if file.is_file() else dataset.url} is not the expected version")
    if not file.is_file():
        DATA.mkdir(exist_ok=True)
        part = file.with_suffix(f".{os.getpid()}.part")
        part.write_bytes(content)
        part.replace(file)
    return content.decode("utf-8")


def split(rows: Rows, search: int, check: int) -> tuple[Rows, Rows]:
    """Choose cases to search with and others to check with, ``search`` and ``check`` per answer.

    Some datasets ask about the same story several times with small changes. Of those only one is
    taken: otherwise the search would know the stories of the check, and 40 answers would say less
    than 40 independent ones.
    """
    rows = list(rows)
    random.Random(SEED).shuffle(rows)
    parts: tuple[Rows, Rows] = ([], [])
    taken: Counter = Counter()
    chosen: list[str] = []
    for text, answer in rows:
        if taken[answer] == search + check:
            continue
        if any(fuzz.ratio(text, other) >= ALIKE for other in chosen):
            continue
        parts[taken[answer] >= search].append((text, answer))
        chosen.append(text)
        taken[answer] += 1
    short = [answer for _, answer in rows if taken[answer] < search + check]
    if short:
        raise ValueError(f"There are not enough different cases with the answer {short[0]}")
    return parts


def load(name: str) -> tuple[Rows, Rows]:
    dataset = DATASETS[name]
    return split(dataset.read(download(name)), dataset.search, dataset.check)
