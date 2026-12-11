"""End-to-end organization resolution: ROR, OpenAlex, Wikidata, and Crossref."""

import json
import re
from pathlib import Path

from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind
from bibliocanon.organization import Organization, OrgType

FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _sparql_row(name: str) -> dict:
    """The captured SPARQL row as a full answer, with one binding per column.

    The fixture stores repeated values (``fundref``) as a list; the real
    answer carries one row per value, and the first is enough here.
    """
    row = _fixture(f"wikidata/{name}.json")
    bindings = {
        key: {
            "type": "literal",
            "value": value[0] if isinstance(value, list) else value,
        }
        for key, value in row.items()
        if value is not None
    }
    return {"head": {"vars": list(bindings)}, "results": {"bindings": [bindings]}}


async def test_organization_merges_ror_openalex_and_wikidata(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.ror\.org/v2/organizations/006hf6230"),
        json=_fixture("ror/006hf6230.json"),
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/institutions\?.*"),
        json={"results": [_fixture("openalex/006hf6230.json")]},
    )
    httpx_mock.add_response(
        url=re.compile(r"https://query\.wikidata\.org/sparql\?.*"),
        json=_sparql_row("006hf6230"),
    )
    canon = Canon(
        sources={EntityKind.ORGANIZATION: ["ror", "openalex", "wikidata"]}, rounds=1
    )
    [result] = await canon.organizations(["ror:006hf6230"])
    entity = result.entity
    assert isinstance(entity, Organization)
    assert entity.canonical_id == "urn:biblio:organization:ror:006hf6230"
    assert {ask.source for ask in result.asks} >= {"ror", "openalex", "wikidata"}
    assert result.failures == []
    assert entity.records == {
        "ror": ["006hf6230"],
        "openalex": ["I94624287"],
        "wikidata": ["Q1547084"],
    }

    identifiers = {str(pid) for pid in entity.identifiers}
    assert "ror:006hf6230" in identifiers
    assert "wikidata:Q1547084" in identifiers
    assert "openalex:I94624287" in identifiers
    assert "grid:grid.6214.1" in identifiers
    assert "isni:0000000403998953" in identifiers
    # The Funder Registry DOIs of the ROR record and of the Wikidata item
    # (P3153) are one fundref set.
    assert "doi:10.13039/501100001834" in identifiers
    assert entity.fundref == [
        "10.13039/501100001834",
        "10.13039/501100007661",
        "10.13039/501100009404",
        "10.13039/501100015450",
    ]

    assert entity.name == "University of Twente"
    assert entity.provenance["name"].chosen == ["ror"]
    # Wikidata carries a Funder Registry id for Twente (P3153), so the
    # merged organization is a funder as well as an education institution.
    assert entity.types == [OrgType.EDUCATION, OrgType.FUNDER]
    assert entity.funder is True
    assert entity.country == "NL"
    assert entity.city == "Enschede"
    assert entity.website == "https://www.utwente.nl"
    assert entity.established == 1961


async def test_organization_coordinates_tolerate_rounding(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.ror\.org/v2/organizations/006hf6230"),
        json=_fixture("ror/006hf6230.json"),
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/institutions\?.*"),
        json={"results": [_fixture("openalex/006hf6230.json")]},
    )
    httpx_mock.add_response(
        url=re.compile(r"https://query\.wikidata\.org/sparql\?.*"),
        json=_sparql_row("006hf6230"),
    )
    canon = Canon(
        sources={EntityKind.ORGANIZATION: ["ror", "openalex", "wikidata"]}, rounds=1
    )
    [result] = await canon.organizations(["ror:006hf6230"])
    entity = result.entity
    assert isinstance(entity, Organization)

    # ROR rounds to the municipality center (52.21833, 6.89583) and Wikidata
    # points at the campus (52.2425, 6.8525); the gap stays below the 0.05
    # degree tolerance, so no conflict is recorded.
    assert entity.latitude == 52.21833
    assert entity.longitude == 6.89583
    latitude = entity.provenance["latitude"]
    assert latitude.chosen == ["ror"]
    assert latitude.values == {
        "ror": 52.21833,
        "openalex": 52.21833,
        "wikidata": 52.2425,
    }
    assert latitude.conflict.value == "none"
    assert latitude.dissent == []


async def test_fundref_doi_resolves_the_ror_organization_and_the_funder(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.crossref\.org/v1/funders/"),
        json={"status": "ok", "message": _fixture("crossref/501100003246.json")},
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.ror\.org/v2/organizations\?.*"),
        json={
            "items": [_fixture("ror/04jsz6e67.json")],
            "number_of_results": 1,
            "meta": {"types": [], "countries": [], "continents": [], "statuses": []},
        },
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/funders/"),
        json=_fixture("openalex/501100003246.json"),
    )
    canon = Canon(
        sources={EntityKind.ORGANIZATION: ["crossref", "ror", "openalex"]}, rounds=1
    )
    [result] = await canon.organizations(["doi:10.13039/501100003246"])
    entity = result.entity
    assert isinstance(entity, Organization)
    assert entity.canonical_id == "urn:biblio:organization:ror:04jsz6e67"
    assert {ask.source for ask in result.asks} >= {"crossref", "ror", "openalex"}

    # The Crossref Funder Registry ranks first for the name field, ahead of
    # ROR's display name.
    name = entity.provenance["name"]
    assert name.chosen == ["crossref"]
    assert name.conflict.value == "minor"
    assert "ror" in name.dissent
    assert "10.13039/501100003246" in entity.fundref
    assert entity.funder is True
    assert OrgType.FUNDER in (entity.types or [])
    assert "ror:04jsz6e67" in {str(pid) for pid in entity.identifiers}
    assert "openalex:F4320321800" in {str(pid) for pid in entity.identifiers}
    assert "wikidata:Q129724" in {str(pid) for pid in entity.identifiers}
