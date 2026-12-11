"""Adapter tests for OpenAlex institution and funder records, against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.openalex.models import Funder as OpenAlexFunder, Institution

from bibliocanon.adapters.organization import openalex
from bibliocanon.model import LinkKind, Pid
from bibliocanon.organization import OrganizationFacts, OrgStatus, OrgType
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def institution_of(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "openalex" / name).read_text())
    return openalex.institution_to_record(
        Institution.model_validate(body), fetched_at=FETCHED_AT
    )


def funder_of(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "openalex" / name).read_text())
    return openalex.funder_to_record(
        OpenAlexFunder.model_validate(body), fetched_at=FETCHED_AT
    )


def facts_of(record: SourceRecord) -> OrganizationFacts:
    facts = record.facts
    assert isinstance(facts, OrganizationFacts)
    return facts


def same_of(record: SourceRecord, text: str) -> None:
    scheme, _, value = text.partition(":")
    pid = Pid.of(scheme, value)
    assert pid is not None, text
    assert pid in record.same_pids(), f"{text} is not a same pid of {record.key}"


def not_same(record: SourceRecord, text: str) -> None:
    scheme, _, value = text.partition(":")
    assert Pid(scheme=scheme, value=value) not in record.same_pids()


def relations_of(record: SourceRecord, kind: LinkKind) -> set[tuple[str, str]]:
    """``(relation, scheme:value)`` of every link of ``kind``."""
    return {
        (link.relation or "", str(link.pid))
        for link in record.links
        if link.kind is kind
    }


def test_institution_record() -> None:
    record = institution_of("006hf6230.json")
    facts = facts_of(record)

    assert record.source == "openalex"
    assert record.record_id == "I94624287"
    same_of(record, "openalex:I94624287")
    # An OpenAlex institution is one ROR record, so the ROR id is a same link.
    same_of(record, "ror:006hf6230")
    same_of(record, "grid:grid.6214.1")
    same_of(record, "wikidata:Q1547084")

    assert facts.name == "University of Twente"
    assert facts.types is not None and OrgType.EDUCATION in facts.types
    assert facts.country == "NL"
    assert facts.metrics is not None and facts.metrics.works_count is not None

    assert ("child", "ror:02n9d1732") in relations_of(record, LinkKind.PART)
    assert ("related", "ror:03rsncr94") in relations_of(record, LinkKind.RELATED)


def test_inactive_institution_links_its_successor() -> None:
    record = institution_of("038v7xb98.json")
    facts = facts_of(record)

    same_of(record, "ror:038v7xb98")
    not_same(record, "ror:006hf6230")
    assert ("successor", "ror:006hf6230") in relations_of(record, LinkKind.VERSION)
    assert facts.acronyms == ["ITC"]


def test_funder_record_keeps_ror_off_the_same_links() -> None:
    record = funder_of("501100003246.json")
    facts = facts_of(record)

    assert record.record_id == "F4320321800"
    same_of(record, "openalex:F4320321800")
    same_of(record, "doi:10.13039/501100003246")
    same_of(record, "wikidata:Q129724")
    # OpenAlex splits one agency into programme funders that share ids.ror,
    # so the ROR id must never join them.
    not_same(record, "ror:04jsz6e67")
    assert ("ror", "ror:04jsz6e67") in relations_of(record, LinkKind.RELATED)

    assert facts.name == "Nederlandse Organisatie voor Wetenschappelijk Onderzoek"
    assert facts.other_names is not None
    assert "Dutch Research Council" in facts.other_names
    assert facts.types == [OrgType.FUNDER]
    assert facts.country == "NL"
    assert facts.website == "https://www.nwo.nl"
    assert facts.metrics is not None and facts.metrics.cited_by_count is not None


def test_programme_funder_carries_only_its_own_fundref_doi() -> None:
    record = funder_of("100010269.json")

    same_of(record, "doi:10.13039/100010269")
    not_same(record, "doi:10.13039/100004440")


def test_institution_geo_status_topics_and_metrics() -> None:
    record = institution_of("006hf6230.json")
    facts = facts_of(record)

    assert facts.city == "Enschede"
    assert facts.region == "Overijssel"
    assert facts.latitude is not None and abs(facts.latitude - 52.21833) < 1e-5
    assert facts.longitude is not None and abs(facts.longitude - 6.89583) < 1e-5
    assert facts.status is OrgStatus.ACTIVE
    assert facts.topics is not None
    assert {t.scheme for t in facts.topics} == {
        "openalex-topic",
        "openalex-subfield",
        "openalex-field",
        "openalex-domain",
    }
    assert ("openalex-topic", "Formal Methods in Verification") in {
        (t.scheme, t.name) for t in facts.topics
    }
    assert facts.metrics is not None and facts.metrics.h_index == 547


def test_funder_awards_count_and_metrics() -> None:
    record = funder_of("501100003246.json")
    facts = facts_of(record)

    assert facts.metrics is not None
    assert facts.metrics.grants_count == 46860
    assert facts.metrics.h_index == 1011
