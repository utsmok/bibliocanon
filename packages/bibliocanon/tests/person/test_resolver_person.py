"""End-to-end person resolution: ORCID, OpenAlex, and Wikidata for one ORCID iD."""

import json
import re
from pathlib import Path

from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind, PartialDate
from bibliocanon.person import Person

FIXTURES = Path(__file__).parent.parent / "fixtures" / "person"
WANG = "0000-0002-9729-9592"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _sparql_rows(name: str) -> dict:
    """The captured ORCID SPARQL answer, with the ``?key`` binding added
    under the name the current query gives it."""
    answer = _fixture(name)
    for row in answer["results"]["bindings"]:
        if "orcid" in row:
            row["key"] = row["orcid"]
    return answer


def _mock_sources(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(rf"https://pub\.orcid\.org/v3\.0/{WANG}/record"),
        json=_fixture(f"orcid/{WANG}.json"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/authors\?.*"),
        json=_fixture(f"openalex/{WANG}.json"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://query\.wikidata\.org/sparql\?.*"),
        json=_sparql_rows("wikidata/orcids.json"),
        is_reusable=True,
    )


async def test_person_resolves_from_orcid_openalex_and_wikidata(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_sources(httpx_mock)
    canon = Canon(sources={EntityKind.PERSON: ["orcid", "openalex", "wikidata"]})
    [result] = await canon.persons([f"orcid:{WANG}"])
    entity = result.entity
    assert isinstance(entity, Person)
    assert entity.canonical_id == f"urn:biblio:person:orcid:{WANG}"

    # Every source answered, and the ORCID record is the person's own claim.
    assert {ask.source for ask in result.asks} >= {"orcid", "openalex", "wikidata"}
    assert result.failures == []

    # The ORCID iD clusters all three sources: the OpenAlex split keeps nine
    # profiles that all carry the iD, and one Wikidata item joins.
    assert entity.records == {
        "orcid": [WANG],
        "openalex": [
            "A5100779393",
            "A5006478489",
            "A5124449496",
            "A5124870781",
            "A5129487720",
            "A5135462654",
            "A5136546867",
            "A5129740712",
            "A5147532400",
        ],
        "wikidata": ["Q88450523"],
    }
    identifiers = {str(pid) for pid in entity.identifiers}
    assert f"orcid:{WANG}" in identifiers
    assert "wikidata:Q88450523" in identifiers
    # Crosswalk identifiers the Wikidata item carries reach the canonical record.
    assert "scopus:9941461600" in identifiers
    assert "scopus:57204828317" in identifiers
    assert "isni:0000000381667781" in identifiers


async def test_person_name_comes_from_orcid(httpx_mock: HTTPXMock) -> None:
    _mock_sources(httpx_mock)
    canon = Canon(sources={EntityKind.PERSON: ["orcid", "openalex", "wikidata"]})
    [result] = await canon.persons([f"orcid:{WANG}"])
    entity = result.entity
    assert isinstance(entity, Person)
    assert entity.name == "Cheng-Xiang Wang"
    name = entity.provenance["name"]
    assert name.chosen == ["orcid"]
    assert set(name.values) == {"orcid", "openalex", "wikidata"}


async def test_person_employment_and_affiliation_ties_merge_per_org(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_sources(httpx_mock)
    canon = Canon(sources={EntityKind.PERSON: ["orcid", "openalex", "wikidata"]})
    [result] = await canon.persons([f"orcid:{WANG}"])
    entity = result.entity
    assert isinstance(entity, Person)
    affiliations = entity.affiliations or []

    # ORCID lists three Heriot-Watt tenures; they stay distinct entries.
    heriot_watt = [
        item for item in affiliations if item.org.name == "Heriot-Watt University"
    ]
    assert len(heriot_watt) == 3
    assert {item.role for item in heriot_watt} == {
        "Professor",
        "Reader",
        "Lecturer",
    }
    # Wikidata's employer tie (P108, relation "employment") names the same
    # organization with a ROR id; it joins the first tenure, as does
    # OpenAlex's generic "affiliation" at Heriot-Watt. The filled ROR id
    # comes from whichever source carried it first.
    professor = heriot_watt[0]
    assert professor.role == "Professor"
    assert professor.sources == ["orcid", "openalex", "wikidata"]
    assert professor.org.ror == "04mghma93"
    assert professor.start == PartialDate(year=2011, month=8, day=1)
    assert professor.end == PartialDate(year=2018, month=9, day=30)

    # OpenAlex names Southeast University twice: a generic "affiliation"
    # under one institution record and a second under another (OpenAlex
    # carries the organization twice). The first joins the ORCID employment
    # by name and fills ROR id and end date; the other stays a separate
    # entry, because two different ROR ids are not one organization.
    southeast = [
        item for item in affiliations if item.org.name == "Southeast University"
    ]
    assert len(southeast) == 2
    employment, extra = southeast
    assert employment.relation == "employment"
    assert employment.sources == ["orcid", "openalex"]
    assert employment.org.ror == "00cf0ab87"
    assert employment.role == "Professor"
    assert employment.start == PartialDate(year=2018, month=7, day=1)
    assert employment.end == PartialDate(year=2022)
    assert extra.relation == "affiliation"
    assert extra.sources == ["openalex"]
    assert extra.org.ror == "04ct4d772"


async def test_person_warns_about_the_openalex_split(httpx_mock: HTTPXMock) -> None:
    _mock_sources(httpx_mock)
    canon = Canon(sources={EntityKind.PERSON: ["orcid", "openalex", "wikidata"]})
    [result] = await canon.persons([f"orcid:{WANG}"])
    entity = result.entity
    assert isinstance(entity, Person)
    assert len(entity.warnings) == 1
    [warning] = entity.warnings
    assert warning.source == "openalex"
    # Nine profiles of one split pass the merge cap: only the first donates
    # values, and the warning says so.
    assert warning.count == 9
    assert warning.merged is False
    assert warning.record_ids[0] == "A5100779393"
    assert warning.record_ids[-1] == "A5147532400"
    # Metrics of both OpenAlex profiles combine; ORCID stays its own entry.
    assert set(entity.metrics) == {"orcid", "openalex"}


async def test_person_affiliation_views_are_kept_per_source(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_sources(httpx_mock)
    canon = Canon(sources={EntityKind.PERSON: ["orcid", "openalex", "wikidata"]})
    [result] = await canon.persons([f"orcid:{WANG}"])
    entity = result.entity
    assert isinstance(entity, Person)
    entry = entity.provenance["affiliations"]
    assert entry.strategy.value == "union"
    assert set(entry.values) == {"orcid", "openalex", "wikidata"}
    # Union fields record no conflict level: the disagreement lives in the
    # per-source views.
    orcid_view = entry.values["orcid"]
    assert any("Heriot-Watt" in item["org"]["name"] for item in orcid_view)
