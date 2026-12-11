"""Adapter tests for project sources, against captured live payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliocanon.adapters.project import (
    crossref,
    nihreporter,
    nsfawards,
    openaire,
    openalex,
    ukrigtr,
)
from bibliocanon.model import LinkKind, PartialDate, Pid
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord
from bibliofabric.crossref.models import Work
from bibliofabric.nihreporter.models import Project as NihProject
from bibliofabric.nsfawards.models import Award as NsfAward
from bibliofabric.openaire.models.project import Project as OpenAireProject
from bibliofabric.openalex.models.award import Award
from bibliofabric.ukrigtr.models.records import (
    Fund,
    Organisation,
    Person,
    Project as GtrProjectModel,
)
from bibliofabric.ukrigtr.unwrapper import GtrUnwrapper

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


def test_ukrigtr_project_with_sub_routes() -> None:
    projects = GtrUnwrapper().results(fixture("ukrigtr", "search-mr-r00160x-1"))
    assert len(projects) == 1
    wrapper = ukrigtr.GtrProject(
        project=GtrProjectModel.model_validate(projects[0]),
        funds=[
            Fund.model_validate(entry)
            for entry in GtrUnwrapper().results(fixture("ukrigtr", "funds"))
        ],
        persons=[
            Person.model_validate(entry)
            for entry in GtrUnwrapper().results(fixture("ukrigtr", "persons"))
        ],
        organisations=[
            Organisation.model_validate(entry)
            for entry in GtrUnwrapper().results(fixture("ukrigtr", "organisations"))
        ],
    )
    record = ukrigtr.to_record(wrapper, fetched_at=FETCHED_AT)

    assert record.source == "ukrigtr"
    assert record.record_id == "B32E79AA-FA7C-4BD9-8155-28B8DF4166FC"
    assert same(record) == {
        ("award", "UKRI/MR/R00160X/1"),
        ("gtr", "B32E79AA-FA7C-4BD9-8155-28B8DF4166FC"),
    }

    facts = facts_of(record)
    assert facts.title is not None
    assert facts.title.startswith("Understanding excess child")
    assert facts.code == "MR/R00160X/1"
    assert facts.funder is not None
    assert facts.funder.name == "MRC"
    assert facts.programme == "Fellowship"
    # The project record has no dates; they come from the fund record (UK local midnight).
    assert facts.start == date(2017, 8, 31)
    assert facts.end == date(2023, 1, 5)
    assert facts.amount is not None
    assert facts.amount.value == 287437.0
    assert facts.amount.currency == "GBP"
    assert facts.participants is not None
    assert facts.participants[0].name == "UNIVERSITY COLLEGE LONDON"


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
    assert facts.start == date(2021, 11, 1)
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
    assert same(record) == {("doi", "10.3030/856619")}

    facts = facts_of(record)
    assert facts.title is None  # the EC deposits no title on grant works
    assert facts.start == date(2020, 1, 1)
    assert facts.url == "https://cordis.europa.eu/project/id/856619"


def test_same_pids_read_the_award_identifier() -> None:
    record = openaire_record()
    pid = Pid.of("award", "EC/856619")
    assert pid is not None
    assert pid in record.same_pids()
