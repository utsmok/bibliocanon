"""Unit tests for work reference verification (BC-70)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.doi import DoiClient, DoiSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings
from bibliofabric.references import FieldDiscrepancy, ReferenceCheck, SourceMatch

from bibliocanon import (
    Canon,
    ConflictLevel,
    Pid,
    Work,
    WorkRef,
    check_work_references,
)


def _work_with_refs(*refs: WorkRef) -> Work:
    return Work(
        canonical_id="urn:biblio:work:doi:10.1000/host",
        identifiers=[Pid(scheme="doi", value="10.1000/host")],
        references=list(refs),
    )


async def test_check_work_references_maps_statuses_and_skips_uncheckable() -> None:
    refs = [
        WorkRef(doi="10.1000/ok", title="Good paper"),
        WorkRef(doi="10.1000/minor", title="Almost right"),
        WorkRef(doi="10.1000/major", title="Wrong title"),
        WorkRef(doi="10.1000/missing"),
        WorkRef(doi="10.1000/boom"),
        WorkRef(raw="Smith, J. (2020). Parsed Title. Journal of Tests."),
        WorkRef(raw="..."),
        WorkRef(),
    ]
    work = _work_with_refs(*refs)

    async def fake_check_references(inputs, **_kwargs):
        assert len(inputs) == 6
        return [
            ReferenceCheck(
                reference=inputs[0],
                status="verified",
                label=None,
                sources=(SourceMatch(source="crossref", matched=True),),
            ),
            ReferenceCheck(
                reference=inputs[1],
                status="mismatch",
                label="minor",
                sources=(SourceMatch(source="openalex", matched=True),),
                discrepancies=(
                    FieldDiscrepancy(
                        field="year",
                        expected="2020",
                        found="2021",
                        severity="minor",
                        source="openalex",
                    ),
                ),
            ),
            ReferenceCheck(
                reference=inputs[2],
                status="mismatch",
                label="major",
                sources=(SourceMatch(source="crossref", matched=True),),
                discrepancies=(
                    FieldDiscrepancy(
                        field="title",
                        expected="Wrong title",
                        found="Actual title",
                        severity="major",
                        source="crossref",
                    ),
                ),
            ),
            ReferenceCheck(
                reference=inputs[3],
                status="not_found",
                label="major",
            ),
            ReferenceCheck(
                reference=inputs[4],
                status="error",
                label=None,
                error=RuntimeError("429 Too Many Requests"),
            ),
            ReferenceCheck(
                reference=inputs[5],
                status="verified",
                label=None,
                sources=(SourceMatch(source="crossref", matched=True),),
            ),
        ]

    with patch(
        "bibliocanon.references.check_references",
        new=AsyncMock(side_effect=fake_check_references),
    ):
        results = await check_work_references(work)

    assert len(results) == 8

    assert results[0].status == "verified"
    assert results[0].level is ConflictLevel.NONE
    assert results[0].matched_sources == ("crossref",)

    assert results[1].status == "mismatch"
    assert results[1].level is ConflictLevel.MINOR
    assert results[1].issues[0].level is ConflictLevel.MINOR

    assert results[2].status == "mismatch"
    assert results[2].level is ConflictLevel.CONFLICT
    assert results[2].issues[0].level is ConflictLevel.CONFLICT

    assert results[3].status == "not_found"
    assert results[3].level is ConflictLevel.CONFLICT

    assert results[4].status == "error"
    assert results[4].level is None
    assert results[4].error == "429 Too Many Requests"

    assert results[5].status == "verified"
    assert results[5].parsed is True

    # Uncheckable raw string fails parse_citation without raising.
    assert results[6].status == "skipped"
    assert results[6].level is None
    assert results[6].parsed is True

    # Completely empty WorkRef is skipped.
    assert results[7].status == "skipped"
    assert results[7].level is None
    assert results[7].parsed is False


async def test_check_work_references_empty_work() -> None:
    work = _work_with_refs()
    assert await check_work_references(work) == []


async def test_canon_check_references_forwards_clients() -> None:
    work = _work_with_refs(WorkRef(doi="10.1000/ok", title="Good"))
    http_cr = httpx.AsyncClient()
    http_oa = httpx.AsyncClient()
    http_doi = httpx.AsyncClient()
    crossref = CrossrefClient(
        settings=CrossrefSettings(_env_file=None, mailto="a@b.c"),
        http_client=http_cr,
    )
    openalex = OpenAlexClient(
        settings=OpenAlexSettings(_env_file=None, api_key=None, mailto="a@b.c"),
        http_client=http_oa,
    )
    doi = DoiClient(settings=DoiSettings(_env_file=None), http_client=http_doi)
    captured: dict = {}

    async def fake_check_references(inputs, **kwargs):
        captured.update(kwargs)
        return [
            ReferenceCheck(
                reference=inputs[0],
                status="verified",
                label=None,
            )
        ]

    try:
        with patch(
            "bibliocanon.references.check_references",
            new=AsyncMock(side_effect=fake_check_references),
        ):
            async with Canon(
                clients={
                    "crossref": crossref,
                    "openalex": openalex,
                    "doi.org": doi,
                }
            ) as canon:
                results = await canon.check_references(work, concurrency=2)
        assert captured["crossref"] is crossref
        assert captured["openalex"] is openalex
        assert captured["doi"] is doi
        assert captured["concurrency"] == 2
        assert len(results) == 1
        assert results[0].status == "verified"
        assert not http_cr.is_closed
        assert not http_oa.is_closed
        assert not http_doi.is_closed
    finally:
        await crossref.aclose()
        await openalex.aclose()
        await doi.aclose()
        await http_cr.aclose()
        await http_oa.aclose()
        await http_doi.aclose()
