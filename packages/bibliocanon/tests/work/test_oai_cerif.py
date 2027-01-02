"""Adapter and harvest tests for ``oai_cerif_openaire`` records, against
captured UT Pure payloads (https://ris.utwente.nl/ws/oai, 2026-12-11)."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric import BaseApiClient, BaseApiSettings, OaiPmhResource
from pytest_httpx import HTTPXMock

from bibliocanon.adapters.work import oai_cerif_record
from bibliocanon.adapters.work.oai import SOURCE
from bibliocanon.article_kind import ArticleKind
from bibliocanon.harvest import get_records, harvest
from bibliocanon.organization import OrganizationFacts
from bibliocanon.person import PersonFacts
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord
from bibliocanon.work import WorkFacts, WorkType

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
ENDPOINT = "https://ris.utwente.nl/ws/oai"
FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "oai"

IDENTIFY_XML = (FIXTURES / "hal-identify.xml").read_text()
JOURNAL_XML = (FIXTURES / "oai_cerif_publications_journal.xml").read_text()
PRODUCTS_XML = (FIXTURES / "oai_cerif_products.xml").read_text()
PERSONS_XML = (FIXTURES / "oai_cerif_persons.xml").read_text()
ORGUNITS_XML = (FIXTURES / "oai_cerif_orgunits.xml").read_text()
PAGE1_XML = (FIXTURES / "oai_cerif_publications_page1.xml").read_text()

_RECORD_BLOCKS = re.compile(r"<record>.*?</record>", re.DOTALL)


def fixture_records(name: str) -> list[str]:
    """The ``<record>`` blocks of one fixture ListRecords page."""
    return _RECORD_BLOCKS.findall((FIXTURES / f"{name}.xml").read_text())


def envelope(verb: str, records: str) -> str:
    """One fixture record inside an OAI-PMH answer of ``verb``."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
        "<responseDate>2026-12-11T10:00:00Z</responseDate>"
        f'<request verb="{verb}" metadataPrefix="oai_cerif_openaire">{ENDPOINT}</request>'
        f"<{verb}>{records}</{verb}></OAI-PMH>"
    )


async def record_of(
    index: int, httpx_mock: HTTPXMock, name: str = "oai_cerif_publications_journal"
) -> SourceRecord:
    """Parse one fixture record the way the client does, then map it."""
    records = fixture_records(name)
    httpx_mock.add_response(text=envelope("ListRecords", records[index]))
    async with BaseApiClient(base_url=ENDPOINT, settings=BaseApiSettings()) as client:
        resource = OaiPmhResource(client, endpoint=ENDPOINT)
        page = await resource.list_records("oai_cerif_openaire")
    assert len(page.records) == 1
    return oai_cerif_record(page.records[0], fetched_at=FETCHED_AT)


def work_of(record: SourceRecord) -> WorkFacts:
    facts = record.facts
    assert isinstance(facts, WorkFacts)
    return facts


async def test_journal_article_full_mapping(httpx_mock: HTTPXMock) -> None:
    record = await record_of(0, httpx_mock)
    facts = work_of(record)

    assert record.source == SOURCE
    assert record.record_id == (
        "oai:ris.utwente.nl:publications/ab47c73e-9350-4de5-8b8d-56de0e8b6a9b"
    )
    assert [str(link.pid) for link in record.links] == [
        "doi:10.1080/13603124.2020.1790668"
    ]

    assert facts.title == "More than mundane matters"
    assert facts.subtitle == (
        "an exploration of how schools organize professional learning teams"
    )
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "http://purl.org/coar/resource_type/c_6501"
    assert str(facts.issued) == "2024-01-02"
    assert facts.venue is not None
    assert facts.venue.name == "International journal of leadership in education"
    assert facts.venue.issns == ["1360-3124", "1464-5092"]
    assert (facts.volume, facts.issue, facts.pages) == ("27", "1", "1-20")
    assert facts.publisher == "Routledge"
    assert facts.language == "en"
    assert facts.abstract is not None
    assert facts.abstract.startswith("Organizational tasks and processes")
    assert "<" not in facts.abstract

    authors = facts.authors
    assert authors is not None
    assert (authors[0].given, authors[0].family) == ("Fenna", "Wolthuis")
    assert len(authors[0].affiliations) == 1
    assert authors[0].affiliations[0].name == "University of Groningen"
    assert (authors[2].given, authors[2].family) == ("Siebrich", "de Vries")
    assert authors[2].affiliations == []

    assert facts.licenses is not None
    assert [(item.raw, item.spdx, item.family) for item in facts.licenses] == [
        ("cc_by_nc_nd", None, "cc-by-nc-nd")
    ]
    assert facts.is_oa is True
    assert facts.metrics is not None
    assert facts.metrics.access_right == "open access"
    assert facts.metrics.oa_status is None
    # The "did not receive any specific grant" stream carries no name or id,
    # so it is not funding.
    assert facts.funding is None


async def test_second_journal_record_pages_and_issn(httpx_mock: HTTPXMock) -> None:
    facts = work_of(await record_of(1, httpx_mock))
    assert (
        facts.title
        == "Categorizing Behavioral and Formed Concepts in Sports Marketing Research"
    )
    assert (facts.volume, facts.issue, facts.pages) == ("25", "2", "310-329")
    assert facts.venue is not None
    assert facts.venue.issns == ["1464-6668"]
    assert facts.publisher == "Emerald"
    assert "Behavioral concept" in (facts.keywords or [])


async def test_product_maps_to_a_work(httpx_mock: HTTPXMock) -> None:
    record = await record_of(0, httpx_mock, name="oai_cerif_products")
    facts = work_of(record)

    assert record.record_id == (
        "oai:ris.utwente.nl:openaire_cris_products/abf8a6d1-ddad-4ce5-9fb1-cbb9b66f5c38"
    )
    assert record.links == []  # the URL is a location, not a persistent id
    assert facts.title == "Waarom de politie geen hoger opgeleiden kan vasthouden"
    # A media contribution is COAR "other"; datasets and software map below.
    assert facts.type is WorkType.OTHER
    assert facts.source_type == "http://purl.org/coar/resource_type/c_7ad9"
    assert facts.publisher == "NRC"
    assert facts.authors is not None
    assert facts.authors[0].family == "Meershoek"
    assert facts.authors[0].affiliations[0].name == "Public Administration"
    assert facts.is_oa is True
    assert facts.locations is not None
    assert facts.locations[0].url.startswith("https://research.utwente.nl/")


@pytest.mark.parametrize(
    ("name", "code", "work_type"),
    [
        ("oai_cerif_publications_journal", "c_816b", WorkType.PREPRINT),
        ("oai_cerif_publications_journal", "c_db06", WorkType.DISSERTATION),
        ("oai_cerif_publications_journal", "c_93fc", WorkType.REPORT),
        ("oai_cerif_products", "c_ddb1", WorkType.DATASET),
        ("oai_cerif_products", "c_5ce6", WorkType.SOFTWARE),
        # An unknown COAR code stays OTHER; the raw URI is kept for provenance.
        ("oai_cerif_publications_journal", "c_ffff", WorkType.OTHER),
        # No type element at all.
        ("oai_cerif_publications_journal", None, None),
    ],
)
async def test_coar_code_sets_the_work_type(
    httpx_mock: HTTPXMock, name: str, code: str | None, work_type: WorkType | None
) -> None:
    uri = f"http://purl.org/coar/resource_type/{code}" if code else None
    # The first Type element of a record is its COAR type.
    element = r"<(pubt|prot):Type\b([^>]*)>[^<]*</\1:Type>"
    record, replaced = re.subn(
        element,
        rf"<\1:Type\2>{uri}</\1:Type>" if uri else "",
        fixture_records(name)[0],
        count=1,
    )
    assert replaced == 1
    httpx_mock.add_response(text=envelope("ListRecords", record))
    async with BaseApiClient(base_url=ENDPOINT, settings=BaseApiSettings()) as client:
        resource = OaiPmhResource(client, endpoint=ENDPOINT)
        page = await resource.list_records("oai_cerif_openaire")

    facts = work_of(oai_cerif_record(page.records[0], fetched_at=FETCHED_AT))

    assert (facts.type, facts.source_type) == (work_type, uri)


async def test_person_record(httpx_mock: HTTPXMock) -> None:
    record = await record_of(0, httpx_mock, name="oai_cerif_persons")
    facts = record.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "Laura Garcia Alba"
    assert facts.given == "Laura"
    assert facts.family == "Garcia Alba"


async def test_orgunit_record(httpx_mock: HTTPXMock) -> None:
    record = await record_of(0, httpx_mock, name="oai_cerif_orgunits")
    facts = record.facts
    assert isinstance(facts, OrganizationFacts)
    assert facts.name == "University of Twente"
    assert facts.acronyms == ["University of Twente"]


PROJECT_RECORD = (
    "<record><header>"
    "<identifier>oai:ris.utwente.nl:openaire_cris_projects/abc</identifier>"
    "<datestamp>2026-06-01</datestamp>"
    "</header><metadata>"
    '<cerif:Project xmlns:cerif="https://www.openaire.eu/cerif-profile/1.2/">'
    "<cerif:Acronym>TEST</cerif:Acronym>"
    '<cerif:Title xml:lang="en">Open Living Lab</cerif:Title>'
    "<cerif:StartDate>2026-01-01</cerif:StartDate>"
    "<cerif:EndDate>2028-12-31</cerif:EndDate>"
    '<cerif:Abstract xml:lang="en">A CERIF project record.</cerif:Abstract>'
    "<cerif:Keyword>open science</cerif:Keyword>"
    "<cerif:Funded><cerif:By><cerif:Funding>"
    '<cerif:Name xml:lang="en">NWO</cerif:Name>'
    '<cerif:Identifier type="https://w3id.org/cerif/vocab/IdentifierTypes#ROR">'
    "https://ror.org/04jsz6e67</cerif:Identifier>"
    "</cerif:Funding></cerif:By></cerif:Funded>"
    '<cerif:Identifier type="grant">VI.Vidi.202.001</cerif:Identifier>'
    "</cerif:Project></metadata></record>"
)


async def test_project_payload_is_mapped(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(text=envelope("ListRecords", PROJECT_RECORD))
    async with BaseApiClient(base_url=ENDPOINT, settings=BaseApiSettings()) as client:
        resource = OaiPmhResource(client, endpoint=ENDPOINT)
        page = await resource.list_records("oai_cerif_openaire")
    record = oai_cerif_record(page.records[0], fetched_at=FETCHED_AT)
    assert isinstance(record.facts, ProjectFacts)
    assert record.facts.acronym == "TEST"
    assert record.facts.title == "Open Living Lab"
    assert str(record.facts.start) == "2026-01-01"
    assert str(record.facts.end) == "2028-12-31"
    assert record.facts.abstract == "A CERIF project record."
    assert record.facts.keywords == ["open science"]
    assert record.facts.code == "VI.Vidi.202.001"
    assert record.facts.funder is not None
    assert record.facts.funder.name == "NWO"
    assert record.facts.funder.ror == "04jsz6e67"
    assert any(link.pid.scheme == "award" for link in record.links)


async def test_harvest_with_cerif_prefix(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(url=re.compile(r".*verb=Identify.*"), text=IDENTIFY_XML)
    httpx_mock.add_response(
        url=re.compile(r".*metadataPrefix=oai_cerif_openaire.*"),
        text=envelope(
            "ListRecords", fixture_records("oai_cerif_publications_page1")[0]
        ),
    )

    records = await harvest(ENDPOINT, metadata_prefix="oai_cerif_openaire", limit=1)

    assert len(records) == 2  # the venue record and one work
    assert isinstance(records[0].facts, WorkFacts) is False  # venue first
    work = records[1]
    facts = work_of(work)
    assert facts.title == (
        "Reallocating resources to focused factories: a case study in chemotherapy"
    )
    assert facts.title is not None
    first = httpx_mock.get_requests()[1]
    assert "metadataPrefix=oai_cerif_openaire" in str(first.url)


async def test_get_records_with_cerif_prefix(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*verb=GetRecord.*"),
        text=envelope(
            "GetRecord", fixture_records("oai_cerif_publications_journal")[0]
        ),
    )

    records = await get_records(
        ENDPOINT,
        ["oai:ris.utwente.nl:publications/ab47c73e-9350-4de5-8b8d-56de0e8b6a9b"],
        metadata_prefix="oai_cerif_openaire",
    )

    assert len(records) == 1
    facts = work_of(records[0])
    assert facts.title == "More than mundane matters"
    assert facts.venue is not None
    assert facts.venue.name == "International journal of leadership in education"
    request = httpx_mock.get_requests()[0]
    assert "metadataPrefix=oai_cerif_openaire" in str(request.url)
    assert "identifier=oai%3Aris.utwente.nl%3Apublications%2Fab47" in str(
        request.url
    ) or "identifier=oai:ris.utwente.nl:publications/ab47" in str(request.url)


async def test_coar_publication_types_only_imply_a_role(httpx_mock: HTTPXMock) -> None:
    article = work_of(await record_of(0, httpx_mock))
    assert article.source_type == "http://purl.org/coar/resource_type/c_6501"
    assert article.article_kind is ArticleKind.RESEARCH
    assert article.article_kind_approximate is True
    # A book names no role.
    page = work_of(await record_of(0, httpx_mock, name="oai_cerif_publications_page1"))
    assert page.article_kind is None
    assert page.article_kind_approximate is None
