"""Adapter tests for project sources, against captured live payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric.crossref.models import Work
from bibliofabric.nihreporter.models import Project as NihProject
from bibliofabric.nsfawards.models import Award as NsfAward
from bibliofabric.openaire.models.project import Project as OpenAireProject
from bibliofabric.openalex.models.award import Award
from bibliofabric.raid import Raid
from bibliofabric.raid.models.raid import (
    AlternateUrl,
    Description,
    Keyword,
    Organisation,
    ProjectDate,
    RaidIdentifier,
    Subject,
    Title,
)
from bibliofabric.ukrigtr.models.v3 import V3Award
from bibliofabric.ukrigtr.v3unwrapper import GtrV3Unwrapper

from bibliocanon.adapters.project import (
    crossref,
    nihreporter,
    nsfawards,
    openaire,
    openalex,
    raid,
    ukrigtr,
)
from bibliocanon.adapters.project._shared import dates
from bibliocanon.model import LinkKind, PartialDate, Pid
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "project"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def fixture(source: str, name: str) -> dict:
    return json.loads((FIXTURES / source / f"{name}.json").read_text())


def same(record: SourceRecord) -> set[tuple[str, str]]:
    return {
        (link.pid.scheme, link.pid.value)
        for link in record.links
        if link.kind is LinkKind.SAME
    }


def facts_of(record: SourceRecord) -> ProjectFacts:
    facts = record.facts
    assert isinstance(facts, ProjectFacts)
    return facts


def openaire_record() -> SourceRecord:
    body = fixture("openaire", "search-ec-856619")
    assert len(body["results"]) == 1
    return openaire.to_record(
        OpenAireProject.model_validate(body["results"][0]), fetched_at=FETCHED_AT
    )


def date(year: int, month: int, day: int) -> PartialDate:
    return PartialDate(year=year, month=month, day=day)


def test_openaire_ec_project() -> None:
    record = openaire_record()

    assert record.source == "openaire"
    assert record.record_id == "corda__h2020::1add62463db5aee52bebe5ab93044024"
    assert same(record) == {
        ("openaire", "corda__h2020::1add62463db5aee52bebe5ab93044024"),
        ("award", "EC/856619"),
    }

    facts = facts_of(record)
    assert facts.title == "Solar Twinning to Create Solar Research Twins"
    assert facts.acronym == "SolarTwins"
    assert facts.code == "856619"
    assert facts.funder is not None
    assert facts.funder.name == "European Commission"
    assert facts.programme == "H2020-WIDESPREAD-2018-03"
    assert facts.start == date(2020, 1, 1)
    assert facts.end == date(2023, 6, 30)
    assert facts.amount is not None
    assert facts.amount.value == 799446.0
    assert facts.amount.currency == "EUR"
    assert facts.abstract is not None
    assert facts.abstract.startswith("Research and Innovation")
    assert facts.keywords == ["Twinning"]


def test_openalex_ec_award() -> None:
    body = fixture("openalex", "search-ec-856619")
    assert len(body["results"]) == 1
    record = openalex.to_record(
        Award.model_validate(body["results"][0]), fetched_at=FETCHED_AT
    )

    assert record.source == "openalex"
    assert record.record_id == "G7931441141"
    assert same(record) == {
        ("openalex", "G7931441141"),
        ("award", "EC/856619"),
        ("doi", "10.3030/856619"),
    }

    facts = facts_of(record)
    assert facts.title == "Solar Twinning to Create Solar Research Twins"
    assert facts.code == "856619"
    assert facts.funder is not None
    assert facts.funder.name == "European Commission"
    assert facts.funder.ror == "00k4n6c32"
    assert facts.programme == "H2020 - CSA"
    assert facts.start == date(2020, 1, 1)
    assert facts.end == date(2023, 6, 30)
    assert facts.amount is not None
    assert facts.amount.value == 799446.25
    assert facts.amount.currency == "EUR"
    assert facts.participants is not None
    assert facts.participants[0].name == "Middle East Technical University"
    assert facts.participants[0].ror == "014weej12"
    assert facts.metrics is not None
    assert facts.metrics.works_count == 41


def test_openalex_award_without_funder_gets_no_award_pid() -> None:
    model = Award.model_validate(fixture("openalex", "search-ec-856619")["results"][0])
    model.funder = None
    record = openalex.to_record(model, fetched_at=FETCHED_AT)
    assert ("award", "EC/856619") not in same(record)
    assert ("openalex", "G7931441141") in same(record)


def test_nihreporter_application() -> None:
    body = fixture("nihreporter", "search-r01ca258298")
    assert len(body["results"]) == 1
    record = nihreporter.to_record(
        NihProject.model_validate(body["results"][0]), fetched_at=FETCHED_AT
    )

    assert record.source == "nihreporter"
    assert record.record_id == "11261056"
    assert same(record) == {("award", "NIH/R01CA258298")}

    facts = facts_of(record)
    assert facts.title is not None
    assert facts.title.startswith("Characterizing, optimizing")
    assert facts.code == "R01CA258298"
    assert facts.funder is not None
    assert facts.funder.name == "National Cancer Institute"
    assert facts.programme == "Non-SBIR/STTR"
    assert facts.start == date(2022, 2, 25)
    assert facts.end == date(2027, 1, 31)
    assert facts.amount is not None
    assert facts.amount.value == 632841.0
    assert facts.amount.currency == "USD"
    assert facts.investigators is not None
    assert facts.investigators[0].name == "Paul E. Kinahan"
    assert facts.participants is not None
    assert facts.participants[0].name == "UNIVERSITY OF WASHINGTON"


def test_ukrigtr_v3_award() -> None:
    award = V3Award.model_validate(
        GtrV3Unwrapper().item(fixture("ukrigtr", "v3-detail-ep-t001569-1"))
    )
    record = ukrigtr.to_record(award, fetched_at=FETCHED_AT)

    assert record.source == "ukrigtr"
    assert record.record_id == "4cd7df40-3630-430b-850f-54eebb88a237"
    assert same(record) == {
        ("award", "UKRI/EP/T001569/1"),
        ("gtr", "4cd7df40-3630-430b-850f-54eebb88a237"),
    }

    facts = facts_of(record)
    assert facts.title == (
        "Strategic Priorities Fund - AI for Science, Engineering, Health and Government"
    )
    assert facts.code == "EP/T001569/1"
    assert facts.funder is not None
    assert facts.funder.name == "Strategic Priorities Fund"
    assert facts.programme == "Research Grant"
    assert facts.start == date(2018, 11, 1)
    assert facts.end == date(2020, 12, 15)
    assert facts.amount is not None
    assert facts.amount.value == 38799999.65
    assert facts.amount.currency == "GBP"
    assert facts.investigators is not None
    assert facts.investigators[0].name == "Alan Wilson"
    assert facts.participants is not None
    assert facts.participants[0].name == "The Alan Turing Institute"
    assert facts.abstract is not None
    assert facts.abstract.startswith("Abstracts are not currently available")


def test_nsfaward() -> None:
    awards = fixture("nsfawards", "get-2138008")["response"]["award"]
    assert len(awards) == 1
    record = nsfawards.to_record(
        NsfAward.model_validate(awards[0]), fetched_at=FETCHED_AT
    )

    assert record.source == "nsfawards"
    assert record.record_id == "2138008"
    assert same(record) == {("award", "NSF/2138008")}

    facts = facts_of(record)
    assert facts.title == (
        "Quantum Mechanics of Interacting Electron Fluid in Berry-curved Materials"
    )
    assert facts.code == "2138008"
    assert facts.funder is not None
    assert facts.funder.name == "National Science Foundation"
    assert facts.programme == "CONDENSED MATTER & MAT THEORY"
    # The award's own start date (2021-12-01), not the amendment date.
    assert facts.start == date(2021, 12, 1)
    assert facts.end == date(2024, 11, 30)
    assert facts.amount is not None
    assert facts.amount.value == 375000.0
    assert facts.amount.currency == "USD"
    assert facts.investigators is not None
    assert facts.investigators[0].name == "Dmytro Pesin"
    assert facts.participants is not None
    assert facts.participants[0].name == "University of Virginia Main Campus"


def test_crossref_grant_doi() -> None:
    body = fixture("crossref", "grant-10.3030-856619")
    record = crossref.to_record(
        Work.model_validate(body["message"]), fetched_at=FETCHED_AT
    )

    assert record.source == "crossref"
    assert record.record_id == "10.3030/856619"
    # The 10.3030 prefix is the European Commission's grant registry, so the
    # DOI itself names the EC award even though no funder is deposited.
    assert same(record) == {("doi", "10.3030/856619"), ("award", "EC/856619")}

    facts = facts_of(record)
    assert facts.title is None  # the EC deposits no title on grant works
    assert facts.start == date(2020, 1, 1)
    assert facts.url == "https://cordis.europa.eu/project/id/856619"


def test_crossref_grant_doi_outside_the_ec_prefix_names_no_award() -> None:
    body = fixture("crossref", "grant-10.3030-856619")
    body["message"]["DOI"] = "10.1234/grant.example"
    record = crossref.to_record(
        Work.model_validate(body["message"]), fetched_at=FETCHED_AT
    )

    assert same(record) == {("doi", "10.1234/grant.example")}


def test_same_pids_read_the_award_identifier() -> None:
    record = openaire_record()
    pid = Pid.of("award", "EC/856619")
    assert pid is not None
    assert pid in record.same_pids()


def test_openaire_participants_come_from_the_links() -> None:
    record = openaire.to_record(
        OpenAireProject.model_validate(fixture("openaire", "get-ec-856619")),
        fetched_at=FETCHED_AT,
    )
    facts = facts_of(record)
    assert facts.participants is not None
    by_name = {participant.name: participant for participant in facts.participants}
    assert (
        "Centro de Investigaciones Energéticas, Medioambientales y Tecnológicas"
        in by_name
    )
    ciemat = by_name[
        "Centro de Investigaciones Energéticas, Medioambientales y Tecnológicas"
    ]
    assert ciemat.ror == "05xx77y52"
    assert ciemat.country == "ES"
    assert by_name["Middle East Technical University"].ror == "014weej12"
    assert by_name["German Aerospace Center"].country == "DE"


def test_ukrigtr_topics_carry_their_schemes() -> None:
    model = V3Award.model_validate(
        GtrV3Unwrapper().item(fixture("ukrigtr", "v3-detail-ep-t001569-1"))
    )
    record = ukrigtr.to_record(model, fetched_at=FETCHED_AT)
    topics = facts_of(record).topics
    assert topics is not None
    names = {(topic.scheme, topic.name) for topic in topics}
    assert ("ukri-topic", "Artificial Intelligence") in names
    assert ("ukri-topic", "Building Ops & Management") in names
    assert ("ukri-subject", "Mathematical sciences") in names
    assert len([topic for topic in topics if topic.scheme == "ukri-topic"]) == 4
    assert len([topic for topic in topics if topic.scheme == "ukri-subject"]) == 3


def test_openalex_award_keeps_the_us_dollar_amount() -> None:
    body = fixture("openalex", "search-ec-856619")
    record = openalex.to_record(
        Award.model_validate(body["results"][0]), fetched_at=FETCHED_AT
    )
    amount_usd = facts_of(record).amount_usd
    assert amount_usd is not None
    assert amount_usd.value == 898097.92
    assert amount_usd.currency == "USD"


def test_an_end_before_its_start_is_dropped() -> None:
    body = fixture("openalex", "search-ec-856619")
    body["results"][0]["end_date"] = "2019-01-01"
    record = openalex.to_record(
        Award.model_validate(body["results"][0]), fetched_at=FETCHED_AT
    )
    facts = facts_of(record)
    assert facts.start == date(2020, 1, 1)
    assert facts.end is None


def test_nsf_program_element_is_a_keyword() -> None:
    awards = fixture("nsfawards", "get-2138008")["response"]["award"]
    record = nsfawards.to_record(
        NsfAward.model_validate(awards[0]), fetched_at=FETCHED_AT
    )
    assert facts_of(record).keywords == [
        "QUANTUM INFORMATION SCIENCE, Optics and Photonics"
    ]


def test_a_partial_end_in_the_start_year_is_kept() -> None:
    start = PartialDate(year=2024, month=3, day=1)
    assert dates(start, PartialDate(year=2024, month=9)) == (
        start,
        PartialDate(year=2024, month=9),
    )
    assert dates(start, PartialDate(year=2023, month=12)) == (start, None)


def test_raid_project_record() -> None:
    model = Raid(
        identifier=RaidIdentifier(id="https://raid.org/10.26259/488751"),
        title=[Title(text="   "), Title(text="  Open Research Graph  ")],
        description=[Description(text="Connecting research projects.")],
        date=ProjectDate(startDate="2023-01-01", endDate="2026-12-31"),
        organisation=[
            Organisation(id="https://ror.org/006hf6230"),
            Organisation(id="not-a-ror"),
        ],
        subject=[
            Subject(
                keyword=[
                    Keyword(text="metadata"),
                    Keyword(text="metadata"),
                    Keyword(text="  "),
                    Keyword(text="graphs"),
                ]
            )
        ],
        alternate_url=[
            AlternateUrl(url="  "),
            AlternateUrl(url="https://example.org/project"),
        ],
    )
    record = raid.to_record(model, fetched_at=FETCHED_AT, response_id=3)

    assert record.source == "raid"
    assert record.record_id == "10.26259/488751"
    assert record.response_id == 3
    assert same(record) == {("raid", "10.26259/488751")}

    facts = facts_of(record)
    assert facts.title == "Open Research Graph"
    assert facts.abstract == "Connecting research projects."
    assert facts.start == date(2023, 1, 1)
    assert facts.end == date(2026, 12, 31)
    assert facts.participants is not None
    assert [org.ror for org in facts.participants] == ["006hf6230"]
    assert facts.keywords == ["graphs", "metadata"]
    assert facts.url == "https://example.org/project"


def test_raid_without_identifier_raises() -> None:
    with pytest.raises(ValueError, match="without an identifier"):
        raid.to_record(Raid(), fetched_at=FETCHED_AT)


def test_pid_for_raid_urls() -> None:
    from bibliocanon.canon import pid_for  # noqa: PLC0415
    from bibliocanon.model import EntityKind  # noqa: PLC0415

    assert pid_for(EntityKind.PROJECT, "https://raid.org/10.26259/488751") == Pid(
        scheme="raid", value="10.26259/488751"
    )
    assert pid_for(EntityKind.PROJECT, "https://raid.org.au/10.26259/488751") == Pid(
        scheme="raid", value="10.26259/488751"
    )
