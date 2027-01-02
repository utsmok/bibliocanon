"""Adapter tests for Wikidata organization rows, against captured SPARQL rows."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliocanon.adapters.organization import wikidata
from bibliocanon.model import LinkKind, Pid
from bibliocanon.organization import OrganizationFacts, OrgType
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def record_of(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "wikidata" / name).read_text())
    return wikidata.to_record(wikidata.row_of(body), fetched_at=FETCHED_AT)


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


def relations_of(record: SourceRecord, kind: LinkKind) -> set[str]:
    return {str(link.pid) for link in record.links if link.kind is kind}


def test_nwo_row() -> None:
    record = record_of("04jsz6e67.json")
    facts = facts_of(record)

    assert record.source == "wikidata"
    assert record.record_id == "Q129724"
    same_of(record, "wikidata:Q129724")
    same_of(record, "ror:04jsz6e67")
    same_of(record, "isni:0000000110927772")
    same_of(record, "grid:grid.420488.2")
    same_of(record, "doi:10.13039/501100003246")

    assert facts.name == "Dutch Research Council"
    assert facts.acronyms == ["NWO"]
    assert facts.established == 1950
    assert facts.website == "https://www.nwo.nl"
    assert facts.types is not None and OrgType.FUNDER in facts.types


def test_short_name_that_spells_the_name_is_no_acronym() -> None:
    body = json.loads((FIXTURES / "wikidata" / "006hf6230.json").read_text())
    body["short"] = "University of Twente"
    record = wikidata.to_record(wikidata.row_of(body), fetched_at=FETCHED_AT)
    facts = facts_of(record)

    # P1813 sometimes spells the institution out; a label is not an acronym.
    assert facts.acronyms is None
    assert facts.other_names is not None
    assert "University of Twente" in facts.other_names
    assert facts.funder is True


def test_university_row() -> None:
    record = record_of("006hf6230.json")
    facts = facts_of(record)

    same_of(record, "wikidata:Q1547084")
    same_of(record, "ror:006hf6230")
    same_of(record, "doi:10.13039/501100001834")
    assert facts.name == "Universiteit Twente"
    assert facts.established == 1961
    # No P1813 short name: no acronyms; the P3153 funder id makes the item a funder.
    assert facts.acronyms is None
    assert facts.funder is True
    assert facts.types is not None and OrgType.FUNDER in facts.types


def test_duplicate_fundref_bindings_collapse_to_one_link() -> None:
    body = json.loads((FIXTURES / "wikidata" / "04jsz6e67.json").read_text())
    body["fundref"] = ["501100003246", "501100003246"]
    record = wikidata.to_record(wikidata.row_of(body), fetched_at=FETCHED_AT)

    doi_links = [str(link.pid) for link in record.links if link.pid.scheme == "doi"]
    assert doi_links == ["doi:10.13039/501100003246"]


def test_coordinates_map_when_the_query_binds_them() -> None:
    record = record_of("029s44460.json")
    facts = facts_of(record)

    assert record.record_id == "Q317269"
    same_of(record, "ror:029s44460")
    assert facts.name == "IZA Institute of Labor Economics"
    assert facts.latitude is not None and abs(facts.latitude - 50.7301) < 1e-5
    assert facts.longitude is not None and abs(facts.longitude - 7.109358) < 1e-5
    assert facts.urls == ["http://www.iza.org/"]
