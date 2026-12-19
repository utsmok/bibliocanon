"""Verify a work's references using ``bibliofabric.references``."""

from __future__ import annotations

from typing import Literal

from bibliofabric.crossref import CrossrefClient
from bibliofabric.doi import DoiClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.references import (
    FieldDiscrepancy,
    ReferenceCheck,
    ReferenceInput,
    check_references,
    parse_citation,
)
from pydantic import BaseModel, ConfigDict

from .model import ConflictLevel
from .work import Work, WorkRef

ReferenceCheckStatus = Literal["verified", "mismatch", "not_found", "error", "skipped"]


class ReferenceCheckIssue(BaseModel):
    """One field disagreement reported by reference verification."""

    model_config = ConfigDict(frozen=True)

    field: str
    expected: str | None = None
    found: str | None = None
    level: ConflictLevel
    source: str


class CheckedReference(BaseModel):
    """The outcome of checking one :class:`~bibliocanon.work.WorkRef`."""

    model_config = ConfigDict(frozen=True)

    index: int
    reference: WorkRef
    status: ReferenceCheckStatus
    level: ConflictLevel | None = None
    issues: tuple[ReferenceCheckIssue, ...] = ()
    matched_sources: tuple[str, ...] = ()
    error: str | None = None
    parsed: bool = False


def _map_severity(severity: Literal["major", "minor"]) -> ConflictLevel:
    return ConflictLevel.CONFLICT if severity == "major" else ConflictLevel.MINOR


def _map_issue(issue: FieldDiscrepancy) -> ReferenceCheckIssue:
    return ReferenceCheckIssue(
        field=issue.field,
        expected=issue.expected,
        found=issue.found,
        level=_map_severity(issue.severity),
        source=issue.source,
    )


def _to_reference_input(ref: WorkRef) -> tuple[ReferenceInput | None, bool]:
    """Convert ``ref`` to ``ReferenceInput`` and flag whether ``parse_citation`` ran."""
    if ref.doi is None and ref.title is None:
        if ref.raw is None or not ref.raw.strip():
            return None, False
        try:
            return parse_citation(ref.raw), True
        except ValueError:
            return None, True
    try:
        return (
            ReferenceInput(
                doi=ref.doi,
                title=ref.title,
                authors=(ref.first_author,) if ref.first_author else (),
                year=ref.year,
                venue=ref.venue,
                raw=ref.raw,
            ),
            False,
        )
    except ValueError:
        return None, False


def _map_result(
    index: int, ref: WorkRef, result: ReferenceCheck, *, parsed: bool
) -> CheckedReference:
    issues = tuple(_map_issue(item) for item in result.discrepancies)
    matched_sources = tuple(match.source for match in result.sources if match.matched)
    if result.status == "error":
        return CheckedReference(
            index=index,
            reference=ref,
            status="error",
            level=None,
            issues=issues,
            matched_sources=matched_sources,
            error=str(result.error) if result.error is not None else "unknown error",
            parsed=parsed,
        )
    if result.status == "not_found":
        return CheckedReference(
            index=index,
            reference=ref,
            status="not_found",
            level=ConflictLevel.CONFLICT,
            issues=issues,
            matched_sources=matched_sources,
            parsed=parsed,
        )
    if result.status == "verified":
        return CheckedReference(
            index=index,
            reference=ref,
            status="verified",
            level=ConflictLevel.NONE,
            issues=issues,
            matched_sources=matched_sources,
            parsed=parsed,
        )
    level = (
        ConflictLevel.CONFLICT
        if any(item.level is ConflictLevel.CONFLICT for item in issues)
        else ConflictLevel.MINOR
    )
    return CheckedReference(
        index=index,
        reference=ref,
        status="mismatch",
        level=level,
        issues=issues,
        matched_sources=matched_sources,
        parsed=parsed,
    )


async def check_work_references(
    work: Work,
    *,
    crossref: CrossrefClient | None = None,
    openalex: OpenAlexClient | None = None,
    doi: DoiClient | None = None,
    concurrency: int = 4,
) -> list[CheckedReference]:
    """Verify every checkable reference on ``work`` against Crossref, OpenAlex, and doi.org.

    References without a DOI, title, or parseable raw citation string are
    returned with ``status="skipped"`` instead of raising. Transport and API
    errors are kept as ``status="error"`` so they are never confused with
    ``status="not_found"``.
    """
    references = work.references or []
    if not references:
        return []

    checkable: list[tuple[int, WorkRef, ReferenceInput, bool]] = []
    outcomes: dict[int, CheckedReference] = {}

    for index, ref in enumerate(references):
        ref_input, parsed = _to_reference_input(ref)
        if ref_input is None:
            outcomes[index] = CheckedReference(
                index=index,
                reference=ref,
                status="skipped",
                level=None,
                parsed=parsed,
            )
        else:
            checkable.append((index, ref, ref_input, parsed))

    if checkable:
        results = await check_references(
            [item[2] for item in checkable],
            crossref=crossref,
            openalex=openalex,
            doi=doi,
            concurrency=concurrency,
        )
        for (index, ref, _ref_input, parsed), result in zip(
            checkable, results, strict=True
        ):
            outcomes[index] = _map_result(index, ref, result, parsed=parsed)

    return [outcomes[index] for index in range(len(references))]


__all__ = [
    "CheckedReference",
    "ReferenceCheckIssue",
    "ReferenceCheckStatus",
    "check_work_references",
]
