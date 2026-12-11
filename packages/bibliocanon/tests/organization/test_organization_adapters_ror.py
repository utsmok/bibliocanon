"""Adapter tests for ROR organization records, against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.ror.models import Organization as RorOrganization

from bibliocanon.adapters.organization import ror
from bibliocanon.model import LinkKind, Pid
from bibliocanon.organization import OrganizationFacts, OrgStatus, OrgType
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def record_of(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "ror" / name).read_text())
    return ror.to_record(RorOrganization.model_validate(body), fetched_at=FETCHED_AT)


def facts_of(record: SourceRecord) -> OrganizationFacts:
    facts = record.facts
    assert isinstance(facts, OrganizationFacts)
    return facts


def pid_from(text: str) -> Pid:
    scheme, _, value = text.partition(":")
    pid = Pid.of(scheme, value)
    assert pid is not None, text
    return pid


def same_of(record: SourceRecord, text: str) -> None:
    assert pid_from(text) in record.same_pids(), (
        f"{text} is not a same pid of {record.key}"
    )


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


def test_nwo_funder_record() -> None:
    record = record_of("04jsz6e67.json")
    facts = facts_of(record)

    assert record.source == "ror"
    assert record.record_id == "04jsz6e67"

    same_of(record, "ror:04jsz6e67")
    # All five FundRef ids of the record become Funder Registry DOI pids.
    for fundref in (
        "10.13039/501100003246",
        "10.13039/501100001345",
        "10.13039/501100013956",
        "10.13039/501100024871",
        "10.13039/501100024872",
    ):
        same_of(record, f"doi:{fundref}")
    same_of(record, "isni:0000000110927772")
    same_of(record, "wikidata:Q129724")
    same_of(record, "grid:grid.420488.2")

    assert facts.name == "Dutch Research Council"
    assert facts.other_names is not None
    assert "Dutch Foundation for Scientific Research" in facts.other_names
    assert facts.acronyms == ["NWO", "ZWO"]
    assert facts.types is not None and OrgType.FUNDER in facts.types
    assert facts.funder is True
    assert facts.status is OrgStatus.ACTIVE

    assert ("child", "ror:008pnp284") in relations_of(record, LinkKind.PART)
    assert ("related", "ror:01bfm7b69") in relations_of(record, LinkKind.RELATED)


def test_location_domains_and_links() -> None:
    record = record_of("04jsz6e67.json")
    facts = facts_of(record)

    assert facts.region == "South Holland"
    assert facts.latitude is not None and abs(facts.latitude - 52.07667) < 1e-5
    assert facts.longitude is not None and abs(facts.longitude - 4.29861) < 1e-5
    assert facts.domains == ["nwo.nl"]
    # every ROR link lands in urls, of any type; website stays the homepage
    assert facts.urls == [
        "https://www.nwo.nl",
        "https://en.wikipedia.org/wiki/Netherlands_Organisation_for_Scientific_Research",
    ]
    assert facts.website == "https://www.nwo.nl"


def test_university_record_carries_names_location_and_relationships() -> None:
    record = record_of("006hf6230.json")
    facts = facts_of(record)

    same_of(record, "ror:006hf6230")
    same_of(record, "doi:10.13039/501100001834")
    same_of(record, "doi:10.13039/501100007661")
    same_of(record, "isni:0000000403998953")
    same_of(record, "wikidata:Q1547084")
    same_of(record, "grid:grid.6214.1")

    assert facts.name == "University of Twente"
    assert facts.other_names is not None
    assert "Universiteit Twente" in facts.other_names
    assert facts.country == "NL"
    assert facts.city == "Enschede"
    assert facts.website == "https://www.utwente.nl"
    assert facts.established == 1961
    assert facts.funder is True

    assert ("child", "ror:02n9d1732") in relations_of(record, LinkKind.PART)
    assert ("related", "ror:03rsncr94") in relations_of(record, LinkKind.RELATED)


def test_inactive_record_links_its_successor_without_merging() -> None:
    record = record_of("038v7xb98.json")
    facts = facts_of(record)

    assert facts.status is OrgStatus.INACTIVE
    same_of(record, "ror:038v7xb98")
    not_same(record, "ror:006hf6230")
    assert ("successor", "ror:006hf6230") in relations_of(record, LinkKind.VERSION)
    assert facts.acronyms == ["ITC"]


def test_withdrawn_record_points_at_its_successor() -> None:
    record = record_of("withdrawn.json")
    facts = facts_of(record)

    assert facts.status is OrgStatus.WITHDRAWN
    same_of(record, "ror:040ss6920")
    not_same(record, "ror:03artm726")
    assert ("successor", "ror:03artm726") in relations_of(record, LinkKind.VERSION)
    assert ("child", "ror:00t64mp36") in relations_of(record, LinkKind.PART)
    assert ("parent", "ror:05g2hd893") in relations_of(record, LinkKind.PART)
