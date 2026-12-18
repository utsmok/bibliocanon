"""End-to-end project resolution: NSF Award Search, OpenAIRE, and OpenAlex."""

import json
import re
from pathlib import Path

from bibliofabric.crossref import CrossrefClient
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openalex import OpenAlexClient
from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind, PartialDate
from bibliocanon.model import Amount
from bibliocanon.project import Project

FIXTURES = Path(__file__).parent.parent / "fixtures" / "project"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


async def _project(httpx_mock: HTTPXMock, raw: str, sources: list[str]) -> Project:
    canon = Canon(sources={EntityKind.PROJECT: sources}, rounds=1)
    [result] = await canon.projects([raw])
    entity = result.entity
    assert isinstance(entity, Project)
    return entity


async def test_nsf_award_dates_and_amount(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.nsf\.gov/services/v1/awards/2138008\.json"),
        json=_fixture("nsfawards/get-2138008.json"),
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/awards\?.*"),
        json={"results": []},
    )
    entity = await _project(httpx_mock, "award:NSF/2138008", ["nsfawards", "openalex"])

    identifiers = {str(pid) for pid in entity.identifiers}
    assert identifiers == {"award:NSF/2138008"}

    # The funder's own database wins every field it states, including the
    # start and end dates (MM/DD/YYYY on the wire, parsed to partial dates).
    assert entity.title == (
        "Quantum Mechanics of Interacting Electron Fluid in Berry-curved Materials"
    )
    assert entity.code == "2138008"
    assert entity.funder is not None
    assert entity.funder.name == "National Science Foundation"
    assert entity.start == PartialDate(year=2021, month=12, day=1)
    assert entity.end == PartialDate(year=2024, month=11, day=30)
    assert entity.amount == Amount(value=375000.0, currency="USD")
    assert entity.programme == "CONDENSED MATTER & MAT THEORY"
    assert entity.investigators is not None
    assert entity.investigators[0].name == "Dmytro Pesin"
    participants = entity.participants or []
    assert [org.name for org in participants] == ["University of Virginia Main Campus"]


async def test_ec_grant_fuses_crossref_openaire_and_openalex(
    httpx_mock: HTTPXMock,
    crossref_client: CrossrefClient,
    openaire_client: OpenAireClient,
    openalex_client: OpenAlexClient,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.crossref\.org/v1/works/"),
        json=_fixture("crossref/grant-10.3030-856619.json"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openaire\.eu/graph/v4/projects\?.*"),
        json=_fixture("openaire/search-ec-856619.json"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/awards(/\?|/|\?).*$"),
        json=_fixture("openalex/search-ec-856619.json"),
        is_reusable=True,
    )
    # The grant DOI is the only key Crossref answers for; its record carries
    # the award id, and the second round asks the other sources for it.
    # The clients carry no credentials, so OpenAIRE sends no token request
    # when the shell exports the repository's .env.
    canon = Canon(
        sources={EntityKind.PROJECT: ["crossref", "openaire", "openalex"]},
        rounds=2,
        clients={
            "crossref": crossref_client,
            "openaire": openaire_client,
            "openalex": openalex_client,
        },
    )
    [result] = await canon.projects(["doi:10.3030/856619"])
    entity = result.entity
    assert isinstance(entity, Project)

    identifiers = {str(pid) for pid in entity.identifiers}
    assert "award:EC/856619" in identifiers
    # The CORDIS grant DOI and the OpenAIRE project id name the same project.
    assert "doi:10.3030/856619" in identifiers
    assert "openaire:corda__h2020::1add62463db5aee52bebe5ab93044024" in identifiers
    assert "openalex:G7931441141" in identifiers

    # OpenAIRE ranks ahead of OpenAlex, so the CORDIS record wins the fields
    # both aggregators carry; the dates agree, so no conflict is recorded.
    assert entity.title == "Solar Twinning to Create Solar Research Twins"
    assert entity.acronym == "SolarTwins"
    assert entity.code == "856619"
    assert entity.funder is not None
    assert entity.funder.name == "European Commission"
    assert entity.programme == "H2020-WIDESPREAD-2018-03"
    # Crossref ranks ahead of OpenAIRE and wins the start date (the grant
    # registration date); it states no end, so OpenAIRE supplies it.
    start = entity.provenance["start"]
    assert start.chosen == ["crossref"]
    assert start.conflict.value == "none"
    assert "openaire" in start.values
    assert entity.start == PartialDate(year=2020, month=1, day=1)
    end = entity.provenance["end"]
    assert end.chosen == ["openaire"]
    assert entity.end == PartialDate(year=2023, month=6, day=30)
    assert entity.amount == Amount(value=799446.0, currency="EUR")
    assert entity.url == "https://cordis.europa.eu/project/id/856619"


async def test_openalex_award_of_an_unknown_funder_gets_an_award_ror_id(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/awards/G829312312"),
        json=_fixture("openalex/get-dfg-511713970.json"),
    )
    entity = await _project(httpx_mock, "openalex:G829312312", ["openalex"])

    # The DFG is not in the funder table, so the award id keys on the funder's
    # ROR id instead of a short code.
    identifiers = {str(pid) for pid in entity.identifiers}
    assert identifiers == {
        "openalex:G829312312",
        "award:ror:018mejw64/511713970",
    }
    assert entity.title == (
        "SFB 1639: NuMeriQS: Numerische Methoden zur Untersuchung von Dynamik "
        "und Strukturbildung in Quantensystemen"
    )
    assert entity.code == "511713970"
    assert entity.funder is not None
    assert entity.funder.name == "Deutsche Forschungsgemeinschaft"
    assert entity.funder.ror == "018mejw64"
    assert entity.start == PartialDate(year=2024, month=1, day=1)
    assert entity.end is None
    assert entity.metrics["openalex"].works_count == 170
