"""Fetch-layer tests for the wired Decision-2 work sources."""

import json
import re
from pathlib import Path
from typing import Any

from bibliofabric.arxiv import ArxivClient, ArxivSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings
from bibliofabric.opencitations import OpenCitationsClient, OpenCitationsSettings

from bibliocanon.model import Pid
from bibliocanon.sources.work import (
    _fetch_arxiv,
    _fetch_openalex,
    _fetch_opencitations,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"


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
            fetched = await _fetch_openalex(client, [pid(asked)])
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
        fetched = await _fetch_arxiv(client, [pid("arxiv:1902.06646")])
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
            client, [pid("doi:10.1002/adma.201806590")]
        )
    assert fetched.errors == {}
    [(answer, models)] = fetched.found.items()
    assert answer == pid("doi:10.1002/adma.201806590")
    assert models[0].meta is not None
