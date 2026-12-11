"""Resolver against mocked HTTP: agency routing, failure isolation, raw capture."""

import json
import re
from pathlib import Path

import pytest
from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind, Store, Work

FIXTURES = Path(__file__).parent / "fixtures" / "work"
CROSSREF_DOI = "10.1002/adma.201806590"
DATACITE_DOI = "10.5281/zenodo.10932956"


def _fixture(path: str) -> dict:
    return json.loads((FIXTURES / path).read_text())


async def test_routes_by_agency_isolates_a_failing_source_and_keeps_bodies(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"),
        json=[
            {"DOI": CROSSREF_DOI, "RA": "Crossref"},
            {"DOI": DATACITE_DOI, "RA": "DataCite"},
        ],
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/.*"),
        status_code=403,
        json={"error": "Forbidden"},
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.crossref\.org/.*"),
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.datacite\.org/dois/.*"),
        json=_fixture("datacite/zenodo-funding-cc-by-nc.json"),
        is_reusable=True,
    )

    with Store() as store:
        canon = Canon(
            store=store,
            sources={EntityKind.WORK: ["openalex", "crossref", "datacite"]},
            rounds=1,
        )
        results = await canon.works([CROSSREF_DOI.upper(), DATACITE_DOI])
        hosts_asked_for_dataset = {
            request.url.host
            for request in httpx_mock.get_requests()
            if DATACITE_DOI in str(request.url)
        }
        assert "api.crossref.org" not in hosts_asked_for_dataset
        assert not any(
            CROSSREF_DOI in str(request.url) and request.url.host == "api.datacite.org"
            for request in httpx_mock.get_requests()
        )

        by_doi = {result.query.value: result for result in results}
        assert list(by_doi) == [CROSSREF_DOI, DATACITE_DOI]

        article = by_doi[CROSSREF_DOI]
        assert isinstance(article.entity, Work)
        assert article.entity.title is not None
        assert article.sources_answered == ["crossref"]
        assert [(f.source, f.retryable) for f in article.failures] == [
            ("openalex", False)
        ]

        dataset = by_doi[DATACITE_DOI]
        assert isinstance(dataset.entity, Work)
        assert dataset.sources_answered == ["datacite"]
        assert [f.source for f in dataset.failures] == ["openalex"]

        records = store.records()
        assert {record.source for record in records} == {"crossref", "datacite"}
        for record in records:
            assert record.response_id is not None
            body = store.response_body(record.response_id)
            assert body is not None
            assert record.record_id.lower().encode() in body.lower()

        assert [work.canonical_id for work in store.fuse()] == [
            article.entity.canonical_id,
            dataset.entity.canonical_id,
        ]


async def test_malformed_identifier_raises_before_any_request() -> None:
    with pytest.raises(ValueError, match="not a doi"):
        await Canon().works(["not a doi"])
