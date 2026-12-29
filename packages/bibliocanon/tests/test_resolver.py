"""Resolver against mocked HTTP: agency routing, failure isolation, raw capture."""

import json
import re
from pathlib import Path
from urllib.parse import unquote

import pytest
from bibliofabric.doi import DoiClient, DoiSettings
from pytest_httpx import HTTPXMock

from bibliocanon import (
    Canon,
    EntityKind,
    FailureClass,
    FailureOwner,
    Store,
    Work,
    resolver as resolver_module,
)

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


async def test_bot_challenge_is_a_blocked_failure(httpx_mock: HTTPXMock) -> None:
    """DBLP's bot wall answers a JSON route with HTML; the record is not missing."""
    httpx_mock.add_response(
        url=re.compile(r"https://api\.dblp\.org/.*"),
        text="<html><head><title>Just a moment...</title></head></html>",
        headers={"content-type": "text/html"},
    )
    with Store() as store:
        canon = Canon(store=store, sources={EntityKind.WORK: ["dblp"]})
        [result] = await canon.works([f"doi:{CROSSREF_DOI}"])

        assert result.entity is None
        assert result.sources_answered == []
        [failure] = result.failures
        assert failure.source == "dblp"
        assert failure.error_type == "BlockedError"
        assert failure.failure_class is FailureClass.BLOCKED
        assert failure.owner is FailureOwner.NONE
        assert failure.retryable is False
        # A failure is stored as failed, never as a cached absence.
        stored = store.latest_ask("dblp", "doi", CROSSREF_DOI, entity="work")
        assert stored is not None and stored.outcome == "failed"


async def test_full_text_without_a_body_is_a_failure_not_a_cached_absence(
    httpx_mock: HTTPXMock,
) -> None:
    """NCBI's stub for an article whose publisher withholds the full text
    carries the front matter and no body (10.1021/ml200206z, PMC3390974)."""
    doi = "10.1021/ml200206z"
    httpx_mock.add_response(
        url=re.compile(
            r"https://www\.ebi\.ac\.uk/europepmc/webservices/rest/search\?.*"
        ),
        json={
            "hitCount": 1,
            "resultList": {
                "result": [
                    {
                        "id": "22778800",
                        "source": "MED",
                        "pmid": "22778800",
                        "pmcid": "PMC3390974",
                        "doi": doi,
                    }
                ]
            },
        },
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(
            r"https://www\.ebi\.ac\.uk/europepmc/webservices/rest/PMC3390974/fullTextXML"
        ),
        text=(FIXTURES / "europepmc" / "pmc3390974-no-body.xml").read_text(),
        headers={"content-type": "application/xml"},
        is_reusable=True,
    )
    with Store() as store:
        canon = Canon(
            store=store,
            sources={EntityKind.WORK: ["europepmc_fulltext"]},
            rounds=1,
        )
        for _ in range(2):
            [result] = await canon.works([f"doi:{doi}"])

            assert result.entity is None
            assert result.sources_answered == []
            [failure] = result.failures
            assert failure.source == "europepmc_fulltext"
            assert failure.error_type == "WithheldError"
            assert failure.failure_class is FailureClass.WITHHELD
            assert failure.owner is FailureOwner.NONE
        # The second ask went back to the source: a failure is stored as
        # failed, never as a cached absence.
        stored = store.latest_ask("europepmc_fulltext", "doi", doi, entity="work")
        assert stored is not None and stored.outcome == "failed"
        assert stored.identifier_used == {f"doi:{doi}": "pmcid:PMC3390974"}
        documents = [
            request
            for request in httpx_mock.get_requests()
            if "fullTextXML" in str(request.url)
        ]
        assert len(documents) == 2


async def test_malformed_identifier_raises_before_any_request() -> None:
    with pytest.raises(ValueError, match="not a doi"):
        await Canon().works(["not a doi"])


RA_URL = re.compile(r"https://doi\.org/ra/.*")


def _fast_doi_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero client-internal retries, so the resolver's retry loop is the
    only one under test and no attempt waits out a backoff."""

    def build() -> DoiClient:
        return DoiClient(
            settings=DoiSettings(
                _env_file=None,
                user_agent=None,
                max_requests_per_second=None,
                rate_limits={},
                max_concurrency=8,
                max_retries=0,
            )
        )

    monkeypatch.setattr(resolver_module, "DoiClient", build)


def _ra_answer() -> list[dict]:
    return [
        {"DOI": CROSSREF_DOI, "RA": "Crossref"},
        {"DOI": DATACITE_DOI, "RA": "DataCite"},
    ]


def _degraded_canon(store: Store) -> Canon:
    return Canon(
        store=store,
        sources={EntityKind.WORK: ["openalex", "crossref", "datacite"]},
        rounds=1,
    )


async def test_agency_lookup_retries_and_recovers(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fast_doi_client(monkeypatch)
    httpx_mock.add_response(url=RA_URL, status_code=500, json={})
    httpx_mock.add_response(url=RA_URL, status_code=500, json={})
    httpx_mock.add_response(url=RA_URL, json=_ra_answer(), is_reusable=True)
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
        [article, dataset] = await _degraded_canon(store).works(
            [CROSSREF_DOI, DATACITE_DOI]
        )

    agency_calls = [
        request
        for request in httpx_mock.get_requests()
        if request.url.host == "doi.org"
    ]
    assert len(agency_calls) == 3
    assert article.routing == "agency"
    assert article.routing_error is None
    assert dataset.routing == "agency"
    assert dataset.routing_error is None
    # Routing still kept the Crossref DOI away from DataCite.
    assert not any(
        CROSSREF_DOI in str(request.url) and request.url.host == "api.datacite.org"
        for request in httpx_mock.get_requests()
    )


async def test_agency_lookup_failure_is_reported_on_the_resolution(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fast_doi_client(monkeypatch)
    httpx_mock.add_response(url=RA_URL, status_code=500, json={}, is_reusable=True)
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
        [article] = await _degraded_canon(store).works([CROSSREF_DOI])

    assert article.routing == "all-sources"
    assert article.routing_error is not None
    assert "500" in article.routing_error
    # Degraded: the Crossref DOI went to every source, DataCite included.
    # DataCite percent-encodes the DOI in its record path.
    assert any(
        request.url.host == "api.datacite.org"
        and CROSSREF_DOI in unquote(str(request.url))
        for request in httpx_mock.get_requests()
    )
    assert isinstance(article.entity, Work)


async def test_round2_skips_the_source_that_revealed_the_id(
    httpx_mock: HTTPXMock,
) -> None:
    work = {
        "id": "https://openalex.org/W2100837269",
        "doi": "https://doi.org/10.1002/adma.201806590",
        "title": "A title",
        "publication_year": 2019,
        "type": "article",
        "ids": {
            "openalex": "https://openalex.org/W2100837269",
            "doi": "https://doi.org/10.1002/adma.201806590",
            "pmid": "https://pubmed.ncbi.nlm.nih.gov/12345678/",
            "pmcid": "https://www.ncbi.nlm.nih.gov/pmc/PMC6549058/",
        },
    }
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*"),
        json={"results": [work]},
        is_reusable=True,
    )
    asks: list = []
    canon = Canon(sources={EntityKind.WORK: ["openalex"]}, rounds=2, on_ask=asks.append)

    [result] = await canon.works([CROSSREF_DOI])

    # Round 2 asked nothing: the pmid, pmcid, and OpenAlex id all sit on the
    # record OpenAlex itself returned in round 1.
    assert [(ask.round, ask.source) for ask in asks] == [(1, "openalex")]
    assert len(httpx_mock.get_requests()) == 1
    assert result.entity is not None
    assert "pmid:12345678" in {str(pid) for pid in result.entity.identifiers}
