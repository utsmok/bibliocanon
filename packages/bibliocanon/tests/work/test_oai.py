"""Adapter, classifier, and harvest tests for OAI-PMH records, against
captured lab payloads (Zenodo, HAL, arXiv, 2026-12-11)."""

import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from bibliofabric import BaseApiClient, BaseApiSettings, OaiPmhResource
from bibliofabric.oai import OaiIdentify, OaiIdentifyResponse, OaiRecord
from pytest_httpx import HTTPXMock

from bibliocanon.adapters.venue.oai import oai_venue
from bibliocanon.adapters.work import oai_work
from bibliocanon.adapters.work.oai import SOURCE, classify_identifier
from bibliocanon.article_kind import ArticleKind
from bibliocanon.harvest import get_records, harvest
from bibliocanon.model import LinkKind, PartialDate, Pid, VenueRef
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts, VenueType
from bibliocanon.work import Location, LocationKind, WorkFacts, WorkType

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
ENDPOINT = "https://example.org/oai"
FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "oai"

IDENTIFY_XML = (FIXTURES / "hal-identify.xml").read_text()


def facts_of(record: SourceRecord) -> WorkFacts:
    """The work facts of ``record``; every fixture here describes a work."""
    facts = record.facts
    assert isinstance(facts, WorkFacts)
    return facts


async def records_of(name: str, httpx_mock: HTTPXMock) -> list[OaiRecord]:
    """Parse one fixture ListRecords page the way the client does."""
    httpx_mock.add_response(text=(FIXTURES / f"{name}.xml").read_text())
    settings = BaseApiSettings(follow_redirects=True)
    async with BaseApiClient(base_url=ENDPOINT, settings=settings) as client:
        resource = OaiPmhResource(client, endpoint=ENDPOINT)
        page = await resource.list_records("oai_dc")
    return page.records


async def record_of(name: str, httpx_mock: HTTPXMock, **kwargs: Any) -> SourceRecord:
    records = await records_of(name, httpx_mock)
    assert len(records) == 1
    return oai_work(records[0], fetched_at=FETCHED_AT, **kwargs)


def pid_of(record: SourceRecord, scheme: str, value: str) -> Pid:
    """Assert that ``scheme:value`` is a ``same`` pid of ``record``."""
    pid = Pid.of(scheme, value)
    assert pid is not None
    assert pid in record.same_pids()
    return pid


@pytest.mark.parametrize(
    ("raw", "scheme", "value"),
    [
        ("10.5281/zenodo.11187634", "doi", "10.5281/zenodo.11187634"),
        (
            "DOI: 10.1080/02626667.2019.1620507",
            "doi",
            "DOI: 10.1080/02626667.2019.1620507",
        ),
        ("doi:10.1016/j.biomaterials.2019.01.013", "doi", None),
        ("info:doi/10.1126/science.aaw1572", "doi", "10.1126/science.aaw1572"),
        (
            "https://doi.org/10.5281/zenodo.10473109",
            "doi",
            "https://doi.org/10.5281/zenodo.10473109",
        ),
        ("https://hdl.handle.net/10012/12345", "handle", "10012/12345"),
        ("info:hdl/10012/12345", "handle", "10012/12345"),
        ("arXiv:1903.05794", "arxiv", "1903.05794"),
        (
            "https://arxiv.org/abs/1903.05794",
            "arxiv",
            "https://arxiv.org/abs/1903.05794",
        ),
        ("PMID: 32134484", "pmid", "32134484"),
        ("https://pubmed.ncbi.nlm.nih.gov/32134484/", "pmid", None),
        ("PMC4136787", "pmcid", "PMC4136787"),
        (
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC4136787/",
            "pmcid",
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC4136787/",
        ),
        ("urn:nbn:nl:ui:20-1234", "urn", "urn:nbn:nl:ui:20-1234"),
        ("hal-02280747", "hal", "hal-02280747"),
        ("inria-00312248v2", "hal", "inria-00312248v2"),
        ("WOS: 000474098900001", "wos", "000474098900001"),
        (
            "https://institut-agro-rennes-angers.hal.science/hal-02280747",
            "url",
            "https://institut-agro-rennes-angers.hal.science/hal-02280747",
        ),
        (
            "https://institut-agro-rennes-angers.hal.science/hal-02280747v1/document",
            "pdf",
            "https://institut-agro-rennes-angers.hal.science/hal-02280747v1/document",
        ),
        (
            "https://zenodo.org/records/10465264/files/paper.pdf",
            "pdf",
            "https://zenodo.org/records/10465264/files/paper.pdf",
        ),
        (
            "info:eu-repo/semantics/altIdentifier/doi/10.1080/02626667.2019.1620507",
            "doi",
            "10.1080/02626667.2019.1620507",
        ),
        # Citation punctuation on a DOI is not part of the DOI.
        ("10.5281/zenodo.11187634.", "doi", "10.5281/zenodo.11187634"),
        ("DOI: 10.5281/zenodo.11187634,", "doi", "DOI: 10.5281/zenodo.11187634"),
        ("https://doi.org/10.5281/zenodo.11187634.", "doi", None),
    ],
)
def test_classify_identifier(raw: str, scheme: str, value: str | None) -> None:
    classified = classify_identifier(raw)
    assert classified is not None
    assert classified[0] == scheme
    # A ``None`` value only asserts the scheme; Pid.of normalizes the value.
    if value is not None:
        assert classified[1] == value


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "IRD: fdi:010076178",
        "IRSTEA: PUB00061902",
        "oai:zenodo.org:11187634",
        "info:eu-repo/semantics/article",
        "International audience",
    ],
)
def test_classify_identifier_rejects_unknown(raw: str) -> None:
    assert classify_identifier(raw) is None


async def test_hal_identifiers_creators_and_journal_source(httpx_mock) -> None:
    record = await record_of("hal-record", httpx_mock)

    assert record.source == SOURCE
    assert record.record_id == "oai:HAL:hal-02280747v1"
    # The "DOI: ..." identifier and the dc:relation altIdentifier are one
    # same link; WOS, HAL id, landing URL, and PDF URL stay unlinked.
    pid_of(record, "doi", "10.1080/02626667.2019.1620507")
    assert [(link.kind, link.pid.scheme) for link in record.links] == [
        (LinkKind.SAME, "doi")
    ]

    facts = facts_of(record)
    authors = facts.authors
    assert authors is not None
    assert (authors[0].family, authors[0].given, authors[0].name) == (
        "Blöschl",
        "Günter",
        "Günter Blöschl",
    )
    bierkens = next(person for person in authors if person.family == "Bierkens")
    assert (bierkens.given, bierkens.name) == ("Marc F P", "Marc F P Bierkens")
    ent = next(person for person in authors if person.family == "van der Ent")
    assert (ent.given, ent.name) == ("Ruud J.", "Ruud J. van der Ent")

    assert facts.venue == VenueRef(
        name="Hydrological Sciences Journal", issns=["0262-6667", "2150-3435"]
    )
    assert facts.publisher == "Taylor & Francis"


async def test_hal_type_rights_dates_and_abstract(httpx_mock) -> None:
    facts = facts_of(await record_of("hal-record", httpx_mock))

    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "info:eu-repo/semantics/article"
    assert facts.issued == PartialDate(year=2019)
    assert facts.language == "en"
    assert facts.metrics is not None
    assert facts.metrics.oa_status == "openaccess"
    assert facts.licenses is not None
    assert [
        (license.raw, license.spdx, license.family) for license in facts.licenses
    ] == [
        (
            "https://creativecommons.org/licenses/by-nc-nd/4.0/",
            "CC-BY-NC-ND-4.0",
            "cc-by-nc-nd",
        )
    ]
    assert facts.abstract is not None
    assert facts.abstract.startswith(
        "This paper is the outcome of a community initiative"
    )


async def test_hal_subjects_and_locations(httpx_mock) -> None:
    facts = facts_of(await record_of("hal-record", httpx_mock, repository="HAL"))

    assert facts.keywords == [
        "hydrology",
        "science questions",
        "knowledge gaps",
        "interdisciplinary",
        "research agenda",
        "[SDU.STU.HY]Sciences of the Universe [physics]/Earth Sciences/Hydrology",
        "[SDE.ES]Environmental Sciences/Environment and Society",
        "[SHS.SOCIO]Humanities and Social Sciences/Sociology",
    ]
    base = "https://institut-agro-rennes-angers.hal.science/hal-02280747"
    # HAL states one license and marks the record open access.
    assert facts.is_oa is True
    assert facts.licenses is not None
    assert facts.licenses[0].family == "cc-by-nc-nd"
    license = facts.licenses[0]
    assert facts.locations == [
        Location(
            url=base,
            kind=LocationKind.REPOSITORY,
            host="HAL",
            license=license,
            is_oa=True,
        ),
        Location(
            url=f"{base}v1/document",
            pdf=True,
            kind=LocationKind.REPOSITORY,
            host="HAL",
            license=license,
            is_oa=True,
        ),
        Location(
            url=(
                f"{base}v1/file/Twenty%20three%20unsolved%20problems%20in"
                "%20hydrology%20UPH%20a%20community%20perspective.pdf"
            ),
            pdf=True,
            kind=LocationKind.REPOSITORY,
            host="HAL",
            license=license,
            is_oa=True,
        ),
    ]


def test_driver_version_tag_sets_the_location_version() -> None:
    """A version tag takes no part in the type mapping but marks locations."""
    record = OaiRecord.model_validate(
        {
            "header": {
                "identifier": "oai:HAL:hal-03061461v1",
                "datestamp": "2026-06-01",
            },
            "metadata_prefix": "oai_dc",
            "dublin_core": {
                "identifier": [
                    "https://example.org/hal-03061461",
                    "https://example.org/hal-03061461v1/document",
                ],
                "type": [
                    "info:eu-repo/semantics/acceptedVersion",
                    "info:eu-repo/semantics/article",
                ],
            },
        }
    )
    facts = facts_of(oai_work(record, fetched_at=FETCHED_AT, repository="HAL"))
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "info:eu-repo/semantics/article"
    assert facts.locations == [
        Location(
            url="https://example.org/hal-03061461",
            kind=LocationKind.REPOSITORY,
            host="HAL",
            version="accepted",
        ),
        Location(
            url="https://example.org/hal-03061461v1/document",
            pdf=True,
            kind=LocationKind.REPOSITORY,
            host="HAL",
            version="accepted",
        ),
    ]


async def test_zenodo_html_abstract_and_related_concept_doi(httpx_mock) -> None:
    record = await record_of("zenodo-record", httpx_mock)

    assert record.record_id == "oai:zenodo.org:11187634"
    pid_of(record, "doi", "10.5281/zenodo.11187634")
    related = [link for link in record.links if link.kind is LinkKind.RELATED]
    assert [(link.pid.scheme, link.pid.value) for link in related] == [
        ("doi", "10.5281/zenodo.10473109")
    ]

    facts = facts_of(record)
    abstract = facts.abstract
    assert abstract is not None
    assert abstract.startswith("Urban centres are pivotal")
    assert "<" not in abstract
    assert facts.type is WorkType.OTHER
    assert facts.source_type == "info:eu-repo/semantics/other"
    assert facts.issued == PartialDate(year=2024, month=5, day=15)
    assert facts.language == "en"
    assert facts.publisher == "Zenodo"
    assert facts.metrics is not None
    assert facts.metrics.oa_status == "openaccess"
    assert facts.licenses is not None
    assert [(license.raw, license.spdx) for license in facts.licenses] == [
        ("Creative Commons Attribution 4.0 International", None),
        ("https://creativecommons.org/licenses/by/4.0/legalcode", "CC-BY-4.0"),
    ]


async def test_arxiv_record_derives_the_doi(httpx_mock) -> None:
    record = await record_of("arxiv-record", httpx_mock)

    assert record.record_id == "oai:arXiv.org:1903.05794"
    pid_of(record, "arxiv", "1903.05794")
    pid_of(record, "doi", "10.48550/arXiv.1903.05794")
    assert len(record.same_pids()) == 2

    facts = facts_of(record)
    # Two dc:dates, both 2019, so only the earliest year survives; the
    # 2026-06-04 datestamp never counts.
    assert facts.issued == PartialDate(year=2019)
    assert facts.type is WorkType.OTHER
    assert facts.source_type == "text"
    assert facts.authors is not None
    assert (facts.authors[0].family, facts.authors[0].name) == ("Liu", "Zhenwei Liu")
    assert facts.venue is None
    assert facts.metrics is not None
    assert facts.metrics.oa_status is None


async def test_repository_name_is_not_a_venue(httpx_mock) -> None:
    # arXiv is where the copy sits; it is not where the work was published,
    # so the repository name never stands in as the venue.
    record = await record_of("arxiv-record", httpx_mock, repository="arXiv")
    facts = facts_of(record)
    assert facts.venue is None
    assert all(location.host == "arXiv" for location in facts.locations or [])


async def test_venue_record_from_identify(httpx_mock) -> None:
    httpx_mock.add_response(text=IDENTIFY_XML)
    settings = BaseApiSettings(follow_redirects=True)
    async with BaseApiClient(base_url=ENDPOINT, settings=settings) as client:
        identify = await OaiPmhResource(client, endpoint=ENDPOINT).identify()

    record = oai_venue(
        identify,
        endpoint="https://api.archives-ouvertes.fr/oai/hal/",
        fetched_at=FETCHED_AT,
    )
    facts = record.facts
    assert isinstance(facts, VenueFacts)
    assert record.source == SOURCE
    assert record.record_id == "https://api.archives-ouvertes.fr/oai/hal"
    assert facts.name == "HAL"
    assert facts.type is VenueType.REPOSITORY
    assert facts.homepage == "https://api.archives-ouvertes.fr/oai/hal"
    assert [str(link.pid) for link in record.links] == [
        "oai:https://api.archives-ouvertes.fr/oai/hal"
    ]
    # The admin email is not stored anywhere.
    assert "admin" not in VenueFacts.model_fields


def test_venue_record_with_directory_ids() -> None:
    identify = OaiIdentifyResponse(
        identify=OaiIdentify.model_validate(
            {
                "repository_name": "Example",
                "description": (
                    "<description>re3data.org: r3d100010216; OpenDOAR 1234</description>"
                ),
            }
        )
    )
    record = oai_venue(identify, endpoint=ENDPOINT, fetched_at=FETCHED_AT)
    assert {(link.pid.scheme, link.pid.value) for link in record.links} == {
        ("re3data", "r3d100010216"),
        ("opendoar", "1234"),
    }


def _work_record_xml(identifier: str, doi: str) -> str:
    return (
        "<record><header>"
        f"<identifier>{identifier}</identifier>"
        "<datestamp>2026-06-01</datestamp>"
        "</header><metadata><oai_dc:dc>"
        "<dc:title>A work</dc:title>"
        f"<dc:identifier>https://doi.org/{doi}</dc:identifier>"
        "</oai_dc:dc></metadata></record>"
    )


def _deleted_record_xml(identifier: str) -> str:
    return (
        f'<record><header status="deleted"><identifier>{identifier}</identifier>'
        "<datestamp>2026-06-01</datestamp></header></record>"
    )


def _bare_record_xml(identifier: str) -> str:
    return (
        f"<record><header><identifier>{identifier}</identifier>"
        "<datestamp>2026-06-01</datestamp></header></record>"
    )


def _list_page(records: str, resumption: str | None = None) -> str:
    token = f"<resumptionToken>{resumption}</resumptionToken>" if resumption else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/">'
        "<responseDate>2026-12-11T10:00:00Z</responseDate>"
        '<request verb="ListRecords" metadataPrefix="oai_dc">https://example.org/oai</request>'
        f"<ListRecords>{records}{token}</ListRecords></OAI-PMH>"
    )


PAGE_1 = _list_page(
    _work_record_xml("oai:example.org:1", "10.1000/work.1")
    + _work_record_xml("oai:example.org:2", "10.1000/work.2")
    + _deleted_record_xml("oai:example.org:dead"),
    resumption="token-2",
)
PAGE_2 = _list_page(
    _work_record_xml("oai:example.org:4", "10.1000/work.4")
    + _bare_record_xml("oai:example.org:broken"),
)
GET_RECORD_ERROR = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
    "<responseDate>2026-12-11T10:00:00Z</responseDate>"
    '<request verb="GetRecord" identifier="oai:example.org:missing">'
    "https://example.org/oai</request>"
    '<error code="idDoesNotExist">No matching record</error></OAI-PMH>'
)


async def test_harvest_returns_one_venue_and_walks_the_chain(
    httpx_mock: HTTPXMock, caplog: pytest.LogCaptureFixture
) -> None:
    httpx_mock.add_response(url=re.compile(r".*verb=Identify.*"), text=IDENTIFY_XML)
    httpx_mock.add_response(url=re.compile(r".*from=2026-06-01.*"), text=PAGE_1)
    httpx_mock.add_response(url=re.compile(r".*resumptionToken=.*"), text=PAGE_2)

    with caplog.at_level(logging.WARNING, logger="bibliocanon.harvest"):
        records = await harvest(ENDPOINT, from_date="2026-06-01", limit=4)

    venues = [record for record in records if isinstance(record.facts, VenueFacts)]
    works = [record for record in records if isinstance(record.facts, WorkFacts)]
    assert len(venues) == 1
    assert records[0] is venues[0]
    assert [record.record_id for record in works] == [
        "oai:example.org:1",
        "oai:example.org:2",
        "oai:example.org:4",
    ]
    assert all(record.source == SOURCE for record in records)
    # The deleted record is skipped silently; the record without an oai_dc
    # payload is skipped with a log line.
    assert "oai:example.org:broken" in caplog.text

    first, second = httpx_mock.get_requests()[1:]
    assert "metadataPrefix=oai_dc" in str(first.url)
    assert "from=2026-06-01" in str(first.url)
    assert "resumptionToken=token-2" in str(second.url)
    assert "metadataPrefix" not in str(second.url)


async def test_get_records_skips_unknown_identifiers(
    httpx_mock: HTTPXMock, caplog: pytest.LogCaptureFixture
) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*verb=GetRecord.*"),
        text=(FIXTURES / "arxiv-getrecord.xml").read_text(),
    )
    httpx_mock.add_response(
        url=re.compile(r".*verb=GetRecord.*"), text=GET_RECORD_ERROR
    )

    with caplog.at_level(logging.WARNING, logger="bibliocanon.harvest"):
        records = await get_records(
            ENDPOINT, ["oai:arXiv.org:1903.05794", "oai:example.org:missing"]
        )

    assert [record.record_id for record in records] == ["oai:arXiv.org:1903.05794"]
    assert facts_of(records[0]).title is not None
    assert "idDoesNotExist" in caplog.text


async def test_zenodo_rights_mark_the_record_open_with_one_license(httpx_mock) -> None:
    facts = facts_of(await record_of("zenodo-record", httpx_mock))
    assert facts.is_oa is True
    assert facts.metrics is not None
    assert facts.metrics.oa_status == "openaccess"
    assert facts.licenses is not None
    license = next(item for item in facts.licenses if item.family == "cc-by")
    assert license.raw == "https://creativecommons.org/licenses/by/4.0/legalcode"
    for location in facts.locations or []:
        assert location.license == license


def test_leading_year_citation_names_the_venue() -> None:
    record = OaiRecord.model_validate(
        {
            "header": {
                "identifier": "oai:example:2019abc",
                "datestamp": "2026-06-01",
            },
            "metadata_prefix": "oai_dc",
            "dublin_core": {
                "source": ["2019 Hydrological Sciences Journal"],
                "type": ["info:eu-repo/semantics/article"],
            },
        }
    )
    facts = facts_of(oai_work(record, fetched_at=FETCHED_AT))
    assert facts.venue == VenueRef(name="Hydrological Sciences Journal")


def test_semicolon_joined_dc_subjects_split() -> None:
    record = OaiRecord.model_validate(
        {
            "header": {
                "identifier": "oai:example:split",
                "datestamp": "2026-06-01",
            },
            "metadata_prefix": "oai_dc",
            "dublin_core": {
                "subject": ["Citation;License;; Scholarly communication", "plain"],
            },
        }
    )
    facts = facts_of(oai_work(record, fetched_at=FETCHED_AT))
    assert facts.keywords == [
        "Citation",
        "License",
        "Scholarly communication",
        "plain",
    ]


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("hal-record", ArticleKind.RESEARCH),
        ("zenodo-record", None),
        ("arxiv-record", None),
    ],
)
async def test_dc_type_labels_only_imply_a_role(httpx_mock, name: str, kind) -> None:
    facts = facts_of(await record_of(name, httpx_mock))
    assert facts.article_kind is kind
    assert facts.article_kind_approximate is (True if kind else None)
