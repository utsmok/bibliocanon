"""Fetch-layer tests for the wired Decision-2 work sources."""

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from bibliofabric import APIError, NotFoundError, ValidationError, WithheldError
from bibliofabric.arxiv import ArxivClient, ArxivSettings
from bibliofabric.europepmc import EuropePmcClient, EuropePmcSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings
from bibliofabric.opencitations import OpenCitationsClient, OpenCitationsSettings
from bibliofabric.opencitations.models import MetadataRecord

from bibliocanon.model import Pid
from bibliocanon.sources.base import Fetched
from bibliocanon.sources.work import (
    EUROPEPMC_CHUNK,
    EUROPEPMC_PAGE_SIZE,
    _fetch_arxiv,
    _fetch_europepmc,
    _fetch_europepmc_fulltext,
    _fetch_openalex,
    _fetch_opencitations,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
TIMEOUT = 5.0


def load(kind: str, name: str) -> Any:
    return json.loads((FIXTURES / kind / f"{name}.json").read_text())


def settings(cls, **extra):
    base = {
        "_env_file": None,
        "user_agent": None,
        "max_requests_per_second": None,
        "rate_limits": {},
        "max_concurrency": 8,
        "max_retries": 0,
    }
    return cls(**{**base, **extra})


def pid(text: str) -> Pid:
    built = Pid.of(*text.split(":", 1))
    assert built is not None
    return built


WORK = {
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


async def test_openalex_fetch_answers_external_ids(httpx_mock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*"),
        json={"results": [WORK]},
        is_reusable=True,
    )
    async with OpenAlexClient(
        settings=settings(OpenAlexSettings, api_key=None)
    ) as client:
        for asked in (
            "doi:10.1002/adma.201806590",
            "pmid:12345678",
            "pmcid:PMC6549058",
            "openalex:W2100837269",
        ):
            fetched = await _fetch_openalex(client, [pid(asked)], TIMEOUT)
            assert fetched.errors == {}
            assert len(fetched.found) == 1
            [(answer_pid, models)] = fetched.found.items()
            assert answer_pid == pid(asked)
            assert models[0].id == "https://openalex.org/W2100837269"


FEED = """<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>https://arxiv.org/api/query</id>
  <updated>2019-02-17T00:00:00Z</updated>
  <entry>
    <id>http://arxiv.org/abs/1902.06646v2</id>
    <title>A mixed-precision deep learning paper</title>
    <updated>2019-03-01T00:00:00Z</updated>
    <link href="https://arxiv.org/abs/1902.06646v2" rel="alternate" type="text/html"/>
    <link href="https://arxiv.org/pdf/1902.06646v2" rel="related" type="application/pdf" title="pdf"/>
    <summary>Mixed precision trains fast.</summary>
    <category term="cs.LG" scheme="http://arxiv.org/schemas/atom"/>
    <published>2019-02-17T18:00:00Z</published>
    <author><name>Author One</name></author>
  </entry>
</feed>
"""


async def test_arxiv_fetch_answers_the_preprint(httpx_mock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https?://export\.arxiv\.org/api/query.*"), text=FEED
    )
    async with ArxivClient(settings=settings(ArxivSettings)) as client:
        fetched = await _fetch_arxiv(client, [pid("arxiv:1902.06646")], TIMEOUT)
    assert fetched.errors == {}
    [(answer, models)] = fetched.found.items()
    assert answer == pid("arxiv:1902.06646")
    assert models[0].title == "A mixed-precision deep learning paper"


async def test_opencitations_keeps_meta_when_index_fails(httpx_mock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.opencitations\.net/meta/.*"),
        json=[load("work/opencitations", "adma.201806590")],
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.opencitations\.net/index/.*"),
        status_code=500,
        is_reusable=True,
    )
    async with OpenCitationsClient(settings=settings(OpenCitationsSettings)) as client:
        fetched = await _fetch_opencitations(
            client, [pid("doi:10.1002/adma.201806590")], TIMEOUT
        )
    assert fetched.errors == {}
    [(answer, models)] = fetched.found.items()
    assert answer == pid("doi:10.1002/adma.201806590")
    assert models[0].meta is not None
    assert models[0].citations == []
    assert models[0].references == []
    # The broken Index is a non-fatal note, one per failed route.
    [notes] = fetched.warnings.values()
    assert len(notes) == 2
    assert all(isinstance(note, APIError) for note in notes)


async def test_opencitations_notes_only_the_failed_index_side(httpx_mock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.opencitations\.net/meta/.*"),
        json=[load("work/opencitations", "adma.201806590")],
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.opencitations\.net/index/.*/citations/.*"),
        status_code=500,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.opencitations\.net/index/.*/references/.*"),
        json=load("work/opencitations", "adma-index-references"),
    )
    async with OpenCitationsClient(settings=settings(OpenCitationsSettings)) as client:
        fetched = await _fetch_opencitations(
            client, [pid("doi:10.1002/adma.201806590")], TIMEOUT
        )
    assert fetched.errors == {}
    [(answer, models)] = fetched.found.items()
    assert answer == pid("doi:10.1002/adma.201806590")
    assert models[0].citations == []
    assert models[0].references  # the answering side is kept
    [note] = fetched.warnings[answer]
    assert isinstance(note, APIError)


async def test_opencitations_withheld_meta_is_a_failure() -> None:
    async def withheld(value: str) -> Any:
        raise WithheldError("OpenCitations withholds the row.")

    client: Any = SimpleNamespace(
        meta=SimpleNamespace(metadata=withheld),
        index=SimpleNamespace(citations=withheld, references=withheld),
    )
    fetched = await _fetch_opencitations(
        client, [pid("doi:10.1002/adma.201806590")], TIMEOUT
    )
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, WithheldError)


async def test_opencitations_withheld_index_side_is_a_note() -> None:
    row = MetadataRecord.model_validate(load("work/opencitations", "adma.201806590"))

    async def meta(value: str) -> list[Any]:
        return [row]

    async def withheld(value: str) -> Any:
        raise WithheldError("OpenCitations withholds the index route.")

    async def references(value: str) -> list[Any]:
        return []

    client: Any = SimpleNamespace(
        meta=SimpleNamespace(metadata=meta),
        index=SimpleNamespace(citations=withheld, references=references),
    )
    fetched = await _fetch_opencitations(
        client, [pid("doi:10.1002/adma.201806590")], TIMEOUT
    )
    assert fetched.errors == {}
    [answer] = fetched.found
    assert fetched.found[answer][0].meta is row
    [note] = fetched.warnings[answer]
    assert isinstance(note, WithheldError)


SEARCH_URL = re.compile(
    r"https://www\.ebi\.ac\.uk/europepmc/webservices/rest/search\?.*"
)


async def test_europepmc_fetch_batches_dois_into_or_queries(httpx_mock) -> None:
    hit = load("work/europepmc", "s41467-019-10468-7")
    hit["doi"] = hit["doi"].upper()
    stranger = dict(hit, id="10932956", pmid="10932956", doi="10.5281/zenodo.10932956")
    asked = [
        pid("doi:10.1038/s41467-019-10468-7"),
        *(pid(f"doi:10.1234/batch-{i:02d}") for i in range(EUROPEPMC_CHUNK - 1)),
        pid("doi:10.1234/batch-last"),
    ]
    # Each answer pins to its chunk's query, so the concurrent chunks pair
    # deterministically: the first chunk carries the s41467 DOI.
    httpx_mock.add_response(
        url=re.compile(r"https://www\.ebi\.ac\.uk/.*10\.1038%2Fs41467-019-10468-7"),
        json={"hitCount": 1, "resultList": {"result": [hit]}},
    )
    httpx_mock.add_response(
        url=re.compile(r"https://www\.ebi\.ac\.uk/.*batch-last"),
        json={"hitCount": 1, "resultList": {"result": [stranger]}},
    )

    async with EuropePmcClient(settings=settings(EuropePmcSettings)) as client:
        fetched = await _fetch_europepmc(client, asked, TIMEOUT)

    assert fetched.errors == {}
    [(answer, models)] = fetched.found.items()
    assert answer == asked[0]
    assert models[0].doi == "10.1038/S41467-019-10468-7"
    requests = httpx_mock.get_requests()
    assert len(requests) == 2
    first, second = sorted(request.url.params["query"] for request in requests)
    assert first.count(" OR ") == EUROPEPMC_CHUNK - 1
    assert "10.1038/s41467-019-10468-7" in first
    assert second == 'DOI:"10.1234/batch-last"'
    # A page smaller than a chunk would cut hits off.
    assert EUROPEPMC_PAGE_SIZE >= EUROPEPMC_CHUNK
    assert all(
        request.url.params["pageSize"] == str(EUROPEPMC_PAGE_SIZE)
        for request in requests
    )


async def test_europepmc_chunk_failure_fails_only_its_own_ids(httpx_mock) -> None:
    asked = [
        pid("doi:10.1038/s41467-019-10468-7"),
        *(pid(f"doi:10.1234/broken-{i:02d}") for i in range(EUROPEPMC_CHUNK - 1)),
        pid("doi:10.1234/broken-last"),
    ]
    # The 503 pins to the first chunk's query; the second chunk, one id
    # only, keeps its answer.
    httpx_mock.add_response(
        url=re.compile(r"https://www\.ebi\.ac\.uk/.*broken-00"),
        status_code=503,
        text="busy",
    )
    httpx_mock.add_response(
        url=re.compile(r"https://www\.ebi\.ac\.uk/.*broken-last"),
        json={"hitCount": 0, "resultList": {"result": []}},
    )

    async with EuropePmcClient(settings=settings(EuropePmcSettings)) as client:
        fetched = await _fetch_europepmc(client, asked, TIMEOUT)

    assert fetched.found == {}
    assert set(fetched.errors) == set(asked[:EUROPEPMC_CHUNK])
    assert all(isinstance(error, APIError) for error in fetched.errors.values())


async def test_europepmc_empty_chunk_is_no_answer_not_an_error(httpx_mock) -> None:
    httpx_mock.add_response(
        url=SEARCH_URL, json={"hitCount": 0, "resultList": {"result": []}}
    )
    async with EuropePmcClient(settings=settings(EuropePmcSettings)) as client:
        fetched = await _fetch_europepmc(client, [pid("doi:10.1234/gone")], TIMEOUT)
    assert fetched.found == {}
    assert fetched.errors == {}


async def test_europepmc_withheld_search_is_a_failure() -> None:
    async def withheld(**query: Any) -> Any:
        raise WithheldError("Europe PMC withholds the article.")

    client: Any = SimpleNamespace(articles=SimpleNamespace(search=withheld))
    fetched = await _fetch_europepmc(
        client, [pid("doi:10.1038/s41467-019-10468-7")], TIMEOUT
    )
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, WithheldError)


FULLTEXT = FIXTURES / "work" / "europepmc"
FULLTEXT_URL = re.compile(
    r"https://www\.ebi\.ac\.uk/europepmc/webservices/rest/PMC13895754/fullTextXML"
)
FULLTEXT_DOI = "10.7554/elife.113717"
FULLTEXT_DOCUMENT = (FULLTEXT / "pmc13895754-fulltext.xml").read_text()
WITHHELD_WRAPPER = (
    "<fullTextXMLBean><fullTextXML><pmId>13895754</pmId>"
    "<message>Full text is not available</message><isOpenAccess>N</isOpenAccess>"
    "</fullTextXML></fullTextXMLBean>"
)


def fulltext_hit(source: str = "PMC") -> dict[str, Any]:
    return {
        "id": "43227029",
        "source": source,
        "pmid": "43227029",
        "pmcid": "PMC13895754",
        "doi": FULLTEXT_DOI,
    }


def mock_search(httpx_mock, hit: dict[str, Any] | None = None) -> None:
    """Answer the ``lite`` search with one hit."""
    httpx_mock.add_response(
        url=SEARCH_URL,
        json={"hitCount": 1, "resultList": {"result": [hit or fulltext_hit()]}},
    )


def mock_document(
    httpx_mock, *, document: str = FULLTEXT_DOCUMENT, status: int = 200
) -> None:
    """Answer the document route with ``document``."""
    httpx_mock.add_response(url=FULLTEXT_URL, status_code=status, text=document)


async def fetch_fulltext(httpx_mock, asked: Pid) -> Fetched:
    async with EuropePmcClient(settings=settings(EuropePmcSettings)) as client:
        return await _fetch_europepmc_fulltext(client, [asked], TIMEOUT)


async def test_fulltext_fetch_routes_a_doi_through_its_pmcid(httpx_mock) -> None:
    mock_search(httpx_mock)
    mock_document(httpx_mock)
    asked = pid(f"doi:{FULLTEXT_DOI}")

    fetched = await fetch_fulltext(httpx_mock, asked)

    assert fetched.errors == {}
    [article] = fetched.found[asked]
    assert article.has_body
    assert article.doi == FULLTEXT_DOI
    assert fetched.routed == {asked: pid("pmcid:PMC13895754")}
    search, document = httpx_mock.get_requests()
    assert search.url.params["query"] == f'DOI:"{FULLTEXT_DOI}"'
    assert search.url.params["resultType"] == "lite"
    assert document.url.path.endswith("/PMC13895754/fullTextXML")


async def test_fulltext_fetch_takes_a_pmcid_straight_to_the_document(
    httpx_mock,
) -> None:
    mock_document(httpx_mock)

    fetched = await fetch_fulltext(httpx_mock, pid("pmcid:13895754"))

    assert fetched.errors == {}
    assert fetched.found[pid("pmcid:PMC13895754")][0].has_body
    assert fetched.routed == {}
    [document] = httpx_mock.get_requests()
    assert document.url.path.endswith("/PMC13895754/fullTextXML")


async def test_fulltext_fetch_skips_preprint_records(httpx_mock) -> None:
    mock_search(httpx_mock, hit=fulltext_hit("PPR"))

    fetched = await fetch_fulltext(httpx_mock, pid(f"doi:{FULLTEXT_DOI}"))

    assert fetched.found == {}
    assert fetched.errors == {}
    assert fetched.routed == {}
    [search] = httpx_mock.get_requests()
    assert "fullTextXML" not in str(search.url)


async def test_fulltext_document_without_a_body_is_a_failure(httpx_mock) -> None:
    mock_search(httpx_mock)
    mock_document(
        httpx_mock, document=(FULLTEXT / "pmc3390974-no-body.xml").read_text()
    )
    asked = pid(f"doi:{FULLTEXT_DOI}")

    fetched = await fetch_fulltext(httpx_mock, asked)

    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, WithheldError)
    # The trace still names the PMCID the source reached.
    assert fetched.routed == {asked: pid("pmcid:PMC13895754")}


@pytest.mark.parametrize(
    ("document", "status", "error_type"),
    [
        ("", 404, NotFoundError),
        (WITHHELD_WRAPPER, 200, WithheldError),
        ("<pmc-articleset><article/></pmc-articleset>", 200, ValidationError),
    ],
)
async def test_fulltext_errors_are_failures_not_absences(
    httpx_mock, document: str, status: int, error_type: type[Exception]
) -> None:
    mock_document(httpx_mock, document=document, status=status)

    fetched = await fetch_fulltext(httpx_mock, pid("pmcid:PMC13895754"))

    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert type(error) is error_type
