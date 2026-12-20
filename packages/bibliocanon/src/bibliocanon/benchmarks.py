"""Offline matching benchmark harness with explicit license checks (BC-77).

Verified dataset licenses (checked 2026-12-20):

- **AffRoDB** (``arxiv:2505.07577``): ``CC0-1.0`` (public domain) on Zenodo.
- **S2AND** (``allenai/S2AND``): ``ODC-BY`` (released datasets), ``CC-BY-4.0``
  (repository root), ``MIT`` (Python package).

This module never downloads external datasets automatically; callers pass a
local JSONL file or in-memory pairs so CI and offline runs stay deterministic.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .person_match import PersonCandidate, PersonMatchPolicy, score_person_pair


class BenchmarkLicense(BaseModel):
    """Recorded license check for an external benchmark dataset."""

    model_config = ConfigDict(frozen=True)

    name: str
    spdx_or_id: str
    source_url: str
    commercial_ok: bool
    notes: str = ""


BENCHMARK_LICENSES: dict[str, BenchmarkLicense] = {
    "affrodb": BenchmarkLicense(
        name="AffRoDB",
        spdx_or_id="CC0-1.0",
        source_url="https://arxiv.org/abs/2505.07577",
        commercial_ok=True,
        notes="Zenodo dataset released under CC0 1.0; paper under CC BY 4.0.",
    ),
    "s2and": BenchmarkLicense(
        name="S2AND",
        spdx_or_id="ODC-BY",
        source_url="https://github.com/allenai/S2AND",
        commercial_ok=True,
        notes="Datasets under ODC-BY; repo root CC-BY-4.0; Python package MIT.",
    ),
}


class BenchmarkPair(BaseModel):
    """One labelled entity-matching pair."""

    model_config = ConfigDict(frozen=True)

    left: str
    right: str
    is_match: bool
    left_id: str | None = None
    right_id: str | None = None


class BenchmarkScore(BaseModel):
    """Confusion matrix and precision/recall/F1 for one benchmark run."""

    model_config = ConfigDict(frozen=True)

    name: str
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float
    recall: float
    f1: float

    @property
    def total(self) -> int:
        return self.tp + self.fp + self.fn + self.tn


def _score_counts(name: str, tp: int, fp: int, fn: int, tn: int) -> BenchmarkScore:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (
        (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    )
    return BenchmarkScore(
        name=name,
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
    )


def load_jsonl_pairs(path: Path) -> list[BenchmarkPair]:
    """Load labelled benchmark pairs from a JSONL file."""
    pairs: list[BenchmarkPair] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        pairs.append(BenchmarkPair.model_validate(json.loads(raw)))
    return pairs


def score_person_benchmark(
    name: str,
    pairs: Iterable[BenchmarkPair],
    *,
    policy: PersonMatchPolicy | None = None,
    include_review: bool = True,
) -> BenchmarkScore:
    """Evaluate :func:`score_person_pair` on labelled person-name pairs."""
    tp = fp = fn = tn = 0
    for pair in pairs:
        match = score_person_pair(
            PersonCandidate(id=pair.left_id, name=pair.left),
            PersonCandidate(id=pair.right_id, name=pair.right),
            policy=policy,
        )
        predicted = match is not None and (include_review or match.decision == "auto")
        if predicted and pair.is_match:
            tp += 1
        elif predicted and not pair.is_match:
            fp += 1
        elif not predicted and pair.is_match:
            fn += 1
        else:
            tn += 1
    return _score_counts(name, tp, fp, fn, tn)


def score_affiliation_benchmark(
    name: str,
    pairs: Iterable[BenchmarkPair],
    matcher: Callable[[str, str], bool],
) -> BenchmarkScore:
    """Evaluate an affiliation-matching predicate on labelled pairs."""
    tp = fp = fn = tn = 0
    for pair in pairs:
        predicted = bool(matcher(pair.left, pair.right))
        if predicted and pair.is_match:
            tp += 1
        elif predicted and not pair.is_match:
            fp += 1
        elif not predicted and pair.is_match:
            fn += 1
        else:
            tn += 1
    return _score_counts(name, tp, fp, fn, tn)


__all__ = [
    "BENCHMARK_LICENSES",
    "BenchmarkLicense",
    "BenchmarkPair",
    "BenchmarkScore",
    "load_jsonl_pairs",
    "score_affiliation_benchmark",
    "score_person_benchmark",
]
