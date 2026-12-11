"""End-to-end venue resolution from an OpenAlex source id or a Wikidata QID.

Both seed lookups answer in round 1 and carry the identifiers the other
venue sources resolve in round 2: an OpenAlex record's ISSNs and ISSN-L
feed the Portal and the OpenAlex ISSN filters, and a Wikidata item's
member ISSNs (P236), ISSN-L (P7363), and OpenAlex id (P10283) feed the
Portal and OpenAlex.
"""

import json
import re
from pathlib import Path

from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind
from bibliocanon.venue import Venue

FIXTURES = Path(__file__).parent.parent / "fixtures" / "venue"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


_SPRINGER_NATURE_ROOT = {
    "id": "https://openalex.org/P4310319965",
    "display_name": "Springer Nature",
    "ids": {
        "openalex": "https://openalex.org/P4310319965",
        "ror": "https://ror.org/0117jxy09",
    },
    "lineage": ["https://openalex.org/P4310319965"],
}


def _mock_publishers(httpx_mock: HTTPXMock, host: dict, rounds: int) -> None:
    """One host resolution per OpenAlex batch: the host, then its lineage root."""
    for _ in range(rounds):
        httpx_mock.add_response(
            url=re.compile(r"https://api\.openalex\.org/publishers\?.*"),
            json={"results": [host]},
        )
        httpx_mock.add_response(
            url=re.compile(r"https://api\.openalex\.org/publishers\?.*"),
            json={"results": [_SPRINGER_NATURE_ROOT]},
        )


def _mock_issn_record(httpx_mock: HTTPXMock, issn: str) -> None:
    payload = _fixture(f"issn/{issn}.json")
    httpx_mock.add_response(
        url=re.compile(rf"https://portal\.issn\.org/resource/ISSN/{issn}"),
        json=payload["record"],
        is_reusable=True,
    )


def _mock_issn_cluster(httpx_mock: HTTPXMock, issn_l: str) -> None:
    """One reusable ISSN-L node: every member ISSN resolves through it."""
    payload = _fixture(f"issn/{issn_l}.json")
    httpx_mock.add_response(
        url=re.compile(rf"https://portal\.issn\.org/resource/ISSN-L/{issn_l}"),
        json=payload["issn_l"],
        is_reusable=True,
    )


async def test_venue_from_openalex_source_id_expands_through_the_portal(
    httpx_mock: HTTPXMock,
) -> None:
    payload = _fixture("openalex/2041-1723.json")
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/sources\?.*"),
        json={"results": [payload["source"]]},
        is_reusable=True,
    )
    # One host resolution for the round-1 id batch and one per round-2
    # ISSN and ISSN-L batch.
    _mock_publishers(httpx_mock, payload["host"], rounds=3)
    _mock_issn_record(httpx_mock, "2041-1723")
    _mock_issn_cluster(httpx_mock, "2041-1723")

    canon = Canon(sources={EntityKind.VENUE: ["openalex", "issn"]})
    [result] = await canon.venues(["openalex:S64187185"])
    entity = result.entity

    assert isinstance(entity, Venue)
    assert result.failures == []
    rounds = {(ask.round, ask.source) for ask in result.asks}
    assert (1, "openalex") in rounds
    assert (2, "issn") in rounds
    assert not [ask for ask in result.asks if ask.round == 1 and ask.source == "issn"]

    # The Portal record joined the OpenAlex source into one venue.
    assert entity.canonical_id == "urn:biblio:venue:issnl:2041-1723"
    identifiers = {str(pid) for pid in entity.identifiers}
    assert {
        "openalex:S64187185",
        "issn:2041-1723",
        "issnl:2041-1723",
        "wikidata:Q573880",
    } <= identifiers
    assert entity.name == "Nature communications"
    assert entity.publisher_org is not None
    assert entity.publisher_org.ror == "0117jxy09"


def _qid_rows() -> dict:
    """The captured Nature SPARQL row, rebound the way the QID query answers:
    one row per item, with the member ISSNs concatenated and P10283 sampled."""
    row = _fixture("wikidata/0028-0836.json")[0]
    row.pop("issn")
    row["issns"] = {
        "type": "literal",
        "value": "0028-0836 1476-4687",
        "xml_lang": None,
        "datatype": None,
    }
    row["openalexId"] = {
        "type": "uri",
        "value": "https://openalex.org/S137773608",
        "xml_lang": None,
        "datatype": None,
    }
    return {"head": {"vars": list(row)}, "results": {"bindings": [row]}}


async def test_venue_from_wikidata_qid_expands_through_the_other_sources(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://query\.wikidata\.org/sparql\?.*"),
        json=_qid_rows(),
    )
    # Round 2 asks Wikidata again, by the ISSNs the item carries; the
    # captured ISSN answers rebind them to the same items.
    rows = [
        *_fixture("wikidata/0028-0836.json"),
        *_fixture("wikidata/1476-4687.json"),
    ]
    httpx_mock.add_response(
        url=re.compile(r"https://query\.wikidata\.org/sparql\?.*"),
        json={"head": {"vars": ["issn"]}, "results": {"bindings": rows}},
        is_reusable=True,
    )
    payload = _fixture("openalex/0028-0836.json")
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/sources\?.*"),
        json={"results": [payload["source"]]},
        is_reusable=True,
    )
    # One host resolution per round-2 OpenAlex batch: the ISSN filter, the
    # ISSN-L filter, and the id the Wikidata item carries.
    _mock_publishers(httpx_mock, payload["host"], rounds=3)
    _mock_issn_record(httpx_mock, "0028-0836")
    _mock_issn_record(httpx_mock, "1476-4687")
    _mock_issn_cluster(httpx_mock, "0028-0836")

    canon = Canon(sources={EntityKind.VENUE: ["wikidata", "issn", "openalex"]})
    [result] = await canon.venues(["wikidata:Q180445"])
    entity = result.entity

    assert isinstance(entity, Venue)
    assert result.failures == []
    rounds = {(ask.round, ask.source) for ask in result.asks}
    assert (1, "wikidata") in rounds
    assert (2, "issn") in rounds
    assert (2, "openalex") in rounds

    # The Wikidata item, both member ISSNs, the ISSN-L, and the OpenAlex
    # source fused into one venue.
    assert entity.canonical_id == "urn:biblio:venue:issnl:0028-0836"
    identifiers = {str(pid) for pid in entity.identifiers}
    assert {
        "wikidata:Q180445",
        "issn:0028-0836",
        "issn:1476-4687",
        "issnl:0028-0836",
        "openalex:S137773608",
    } <= identifiers
    assert entity.name == "Nature"
