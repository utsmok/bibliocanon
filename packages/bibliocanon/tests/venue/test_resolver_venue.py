"""End-to-end venue resolution: ISSN Portal, DOAJ, and OpenAlex."""

import json
import re
from pathlib import Path

from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind
from bibliocanon.venue import Venue

FIXTURES = Path(__file__).parent.parent / "fixtures" / "venue"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _mock_issn(httpx_mock: HTTPXMock, issn: str) -> None:
    payload = _fixture(f"issn/{issn}.json")
    httpx_mock.add_response(
        url=re.compile(rf"https://portal\.issn\.org/resource/ISSN/{issn}"),
        json=payload["record"],
    )
    httpx_mock.add_response(
        url=re.compile(rf"https://portal\.issn\.org/resource/ISSN-L/{issn}"),
        json=payload["issn_l"],
    )


def _mock_doaj(httpx_mock: HTTPXMock, issn: str) -> None:
    httpx_mock.add_response(
        url=re.compile(rf"https://doaj\.org/api/v4/search/journals/issn%3A{issn}\?.*"),
        json={"results": [_fixture(f"doaj/{issn}.json")]},
    )


def _mock_openalex(httpx_mock: HTTPXMock, issn: str, root: dict | None) -> None:
    payload = _fixture(f"openalex/{issn}.json")
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/sources\?.*"),
        json={"results": [payload["source"]]},
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/publishers\?.*"),
        json={"results": [payload["host"]]},
    )
    if root is not None:
        httpx_mock.add_response(
            url=re.compile(r"https://api\.openalex\.org/publishers\?.*"),
            json={"results": [root]},
        )


_SPRINGER_NATURE_ROOT = {
    "id": "https://openalex.org/P4310319965",
    "display_name": "Springer Nature",
    "ids": {
        "openalex": "https://openalex.org/P4310319965",
        "ror": "https://ror.org/0117jxy09",
    },
    "lineage": ["https://openalex.org/P4310319965"],
}


async def _resolve(httpx_mock: HTTPXMock, issn: str, sources: list[str]) -> Venue:
    canon = Canon(sources={EntityKind.VENUE: sources}, rounds=1)
    [result] = await canon.venues([f"issn:{issn}"])
    entity = result.entity
    assert isinstance(entity, Venue)
    return entity


async def test_gold_journal_with_a_doaj_apc(httpx_mock: HTTPXMock) -> None:
    _mock_issn(httpx_mock, "2041-1723")
    _mock_doaj(httpx_mock, "2041-1723")
    _mock_openalex(httpx_mock, "2041-1723", _SPRINGER_NATURE_ROOT)
    entity = await _resolve(httpx_mock, "2041-1723", ["issn", "doaj", "openalex"])

    assert entity.canonical_id == "urn:biblio:venue:issnl:2041-1723"
    identifiers = {str(pid) for pid in entity.identifiers}
    assert "issnl:2041-1723" in identifiers
    assert "issn:2041-1723" in identifiers
    assert "openalex:S64187185" in identifiers
    assert "wikidata:Q573880" in identifiers

    # The Portal holds the key title; DOAJ and OpenAlex agree the journal is
    # fully open access.
    assert entity.name == "Nature communications"
    assert entity.provenance["name"].chosen == ["issn"]
    assert entity.open_access is True

    # DOAJ states the charge, so the journal is gold OA, and DOAJ wins the
    # apc field ahead of OpenAlex's USD conversion.
    assert entity.has_apc is True
    apc = entity.provenance["apc"]
    assert apc.chosen == ["doaj"]
    assert apc.values == {
        "doaj": {"value": 6150.0, "currency": "EUR"},
        "openalex": {"value": 7350.0, "currency": "USD"},
    }
    assert apc.conflict.value == "minor"
    assert apc.dissent == ["openalex"]
    assert entity.oa_model == "gold"

    # Every listed APC price survives in its own currency.
    prices = {(price.currency, price.value) for price in entity.apc_prices or []}
    assert ("EUR", 6150.0) in prices
    assert ("USD", 7350.0) in prices
    assert ("GBP", 5490.0) in prices

    # The publisher is the lineage root of the host organization.
    assert entity.publisher_org is not None
    assert entity.publisher_org.ror == "0117jxy09"
    assert entity.metrics["openalex"].works_count is not None


async def test_doaj_has_apc_false_makes_a_diamond_journal(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_issn(httpx_mock, "1368-1613")
    _mock_doaj(httpx_mock, "1368-1613")
    _mock_openalex(httpx_mock, "1368-1613", None)
    entity = await _resolve(httpx_mock, "1368-1613", ["issn", "doaj", "openalex"])

    assert entity.canonical_id == "urn:biblio:venue:issnl:1368-1613"
    assert entity.open_access is True
    # DOAJ says the journal charges nothing; no source lists a price.
    assert entity.has_apc is False
    assert entity.apc is None
    assert entity.oa_model == "diamond"


async def test_unknown_apc_leaves_the_model_open_not_gold(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_issn(httpx_mock, "1368-1613")
    _mock_openalex(httpx_mock, "1368-1613", None)
    entity = await _resolve(httpx_mock, "1368-1613", ["issn", "openalex"])

    # OpenAlex says the journal is OA but no source states whether it charges
    # anything, so the model stays "open" instead of guessing gold.
    assert entity.open_access is True
    assert entity.has_apc is None
    assert entity.apc is None
    assert entity.oa_model == "open"
