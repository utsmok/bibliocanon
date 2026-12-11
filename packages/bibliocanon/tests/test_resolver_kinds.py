"""End-to-end resolver tests for the organization, venue, and project kinds."""

import json
import re
from pathlib import Path

from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind

FIXTURES = Path(__file__).parent / "fixtures"

RAID = {
    "identifier": {
        "id": "https://raid.org/10.26259/488751",
        "schemeURI": "https://raid.org",
        "value": "10.26259/488751",
    },
    "title": [
        {
            "text": "A research project",
            "type": {
                "id": "https://vocabulary.raid.org/title.type.schema/299",
                "scheme": "raid",
            },
        },
    ],
    "description": [
        {
            "text": "Doing research.",
            "type": {
                "id": "https://vocabulary.raid.org/description.type.schema/318",
                "scheme": "raid",
            },
        },
    ],
    "date": {"start_date": "2022-01-01", "end_date": "2024-12-31"},
    "subject": [{"keyword": [{"text": "machine learning"}]}],
    "organisation": [{"id": "https://ror.org/05f450277", "role": []}],
    "contributor": [],
    "alternate_url": [],
}

WIKIDATA_SPARQL = {
    "head": {"vars": ["ror", "item", "itemLabel"]},
    "results": {
        "bindings": [
            {
                "ror": {"type": "literal", "value": "05f450277"},
                "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q55"},
                "itemLabel": {"type": "literal", "value": "Nederland"},
            }
        ]
    },
}

VENUE = json.loads((FIXTURES / "venue" / "issn" / "0028-0836.json").read_text())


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


async def test_canon_resolves_an_organization_qid(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://query\.wikidata\.org/.*"), json=WIKIDATA_SPARQL
    )
    canon = Canon(sources={EntityKind.ORGANIZATION: ["wikidata"]}, rounds=1)
    [result] = await canon.organizations(["wikidata:Q55"])
    assert result.entity is not None
    identifiers = {str(pid) for pid in result.entity.identifiers}
    assert "wikidata:Q55" in identifiers
    assert "ror:05f450277" in identifiers
    assert any(ask.source == "wikidata" for ask in result.asks)


async def test_canon_resolves_a_venue_through_the_issn_portal(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(json=VENUE["record"])
    httpx_mock.add_response(json=VENUE["issn_l"])
    canon = Canon(sources={EntityKind.VENUE: ["issn"]}, rounds=1)
    [result] = await canon.venues(["issn:0028-0836"])
    assert result.entity is not None
    assert any(ask.source == "issn" for ask in result.asks)


async def test_canon_resolves_a_project_raid(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.raid\.org/.*"),
        json={"raids": [RAID], "meta": {}},
    )
    canon = Canon(sources={EntityKind.PROJECT: ["raid"]}, rounds=1)
    [result] = await canon.projects(["raid:10.26259/488751"])
    assert result.entity is not None
    assert getattr(result.entity, "title", None) == "A research project"
    assert any(ask.source == "raid" for ask in result.asks)


async def test_canon_resolves_a_project_award_over_openalex(
    httpx_mock: HTTPXMock,
) -> None:
    payload = json.loads(
        (FIXTURES / "project" / "openalex" / "search-ec-856619.json").read_text()
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/.*"), json=payload
    )
    canon = Canon(sources={EntityKind.PROJECT: ["openalex"]}, rounds=1)
    [result] = await canon.projects(["award:EC/856619"])
    assert result.entity is not None
    assert any(ask.source == "openalex" for ask in result.asks)
