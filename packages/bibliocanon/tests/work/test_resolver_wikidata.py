"""End-to-end work resolution from a Wikidata QID.

The seed lookup answers round 1 with the ids Wikidata holds for the item
(DOI P356, PMID P698, PMCID P932, arXiv P818, OpenAlex P10283); the work
sources resolve them in round 2.
"""

import json
import re
from pathlib import Path

from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind
from bibliocanon.work import Work

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _binding(value: str, typ: str = "literal") -> dict:
    return {"type": typ, "value": value, "xml_lang": None, "datatype": None}


def _sparql_answer() -> dict:
    """The QID query answer for the PeerJ work: the binding shape of the
    captured SPARQL rows, with the ids of the work's OpenAlex record."""
    row = {
        "item": _binding("http://www.wikidata.org/entity/Q24663683", "uri"),
        "itemLabel": _binding(
            "The state of OA: a large-scale analysis of the prevalence "
            "and impact of Open Access articles"
        ),
        "dois": _binding("10.7717/peerj.4375"),
        "pmids": _binding("29456894"),
        "pmcids": _binding("PMC5815332"),
        "arxivs": _binding(""),
        "openalexs": _binding("W2741809807"),
    }
    return {"head": {"vars": list(row)}, "results": {"bindings": [row]}}


async def test_work_from_wikidata_qid_expands_through_openalex(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        # The work corpus lives on the scholarly endpoint since the
        # 2025-05-09 WDQS graph split.
        url=re.compile(r"https://query-scholarly\.wikidata\.org/sparql\?.*"),
        json=_sparql_answer(),
    )
    work = _fixture("work/openalex/peerj.4375.json")
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*"),
        json={"results": [work]},
        is_reusable=True,
    )

    canon = Canon(sources={EntityKind.WORK: ["wikidata", "openalex"]})
    [result] = await canon.works(["wikidata:Q24663683"])
    entity = result.entity

    # The QID query went to the scholarly WDQS endpoint.
    sparql_requests = [
        request
        for request in httpx_mock.get_requests()
        if request.url.path.endswith("/sparql")
    ]
    assert sparql_requests
    assert all(
        request.url.host == "query-scholarly.wikidata.org"
        for request in sparql_requests
    )

    assert isinstance(entity, Work)
    assert result.failures == []
    rounds = {(ask.round, ask.source) for ask in result.asks}
    assert (1, "wikidata") in rounds
    assert (2, "openalex") in rounds
    # Round 2 asked OpenAlex about every id scheme the item carries.
    asked = {
        pid.scheme
        for ask in result.asks
        if (ask.round, ask.source) == (2, "openalex")
        for pid in ask.pids
    }
    assert asked == {"doi", "pmid", "pmcid", "openalex"}
    # Every one of those lookups was sent, not only planned.
    openalex_urls = [
        str(request.url)
        for request in httpx_mock.get_requests()
        if request.url.host == "api.openalex.org"
    ]
    assert {"doi", "pmid", "pmcid"} == {
        scheme
        for scheme in ("doi", "pmid", "pmcid")
        if any(scheme in url for url in openalex_urls)
    }

    # Every id the item carries fused into one work.
    identifiers = {str(pid) for pid in entity.identifiers}
    assert {
        "wikidata:Q24663683",
        "doi:10.7717/peerj.4375",
        "pmid:29456894",
        "pmcid:PMC5815332",
        "openalex:W2741809807",
    } <= identifiers
    assert (
        entity.title == "The state of OA: a large-scale analysis of the "
        "prevalence and impact of Open Access articles"
    )
