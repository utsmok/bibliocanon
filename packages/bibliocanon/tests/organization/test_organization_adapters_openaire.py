"""Adapter tests for OpenAIRE organization records, against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.openaire.models import Organization as OpenAireOrganization

from bibliocanon.adapters.organization import openaire
from bibliocanon.model import Pid
from bibliocanon.organization import OrganizationFacts
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def record_of(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "openaire" / name).read_text())
    return openaire.to_record(
        OpenAireOrganization.model_validate(body), fetched_at=FETCHED_AT
    )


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


def test_deduplicated_openorgs_record_carries_every_original_pid() -> None:
    record = record_of("006hf6230-604881198363.json")
    facts = facts_of(record)

    assert record.source == "openaire"
    assert record.record_id == "openorgs____::604881198363fedbb5d5478f465305f2"
    same_of(record, "openaire:openorgs____::604881198363fedbb5d5478f465305f2")
    same_of(record, "ror:006hf6230")
    same_of(record, "wikidata:Q1547084")
    same_of(record, "isni:0000000403998953")
    same_of(record, "grid:grid.6214.1")
    # Every FundRef id of the folded records becomes a Funder Registry DOI pid.
    same_of(record, "doi:10.13039/501100001834")
    same_of(record, "doi:10.13039/501100015450")
    # PIC, OrgReg, orgref, and mag_id name registries bibliocanon does not
    # model, so they become no link.
    assert not any("999900833" in link.pid.value for link in record.links)

    assert facts.name == "University of Twente"
    assert facts.other_names is not None
    assert "Universiteit Twente" in facts.other_names
    assert facts.country == "NL"
    assert facts.website == "http://www.utwente.nl/en/"
    assert facts.urls == ["http://www.utwente.nl/en/"]


def test_legal_short_name_that_spells_the_name_is_no_acronym() -> None:
    record = record_of("006hf6230-604881198363.json")
    facts = facts_of(record)

    # OpenAIRE's legalShortName repeats the legal name, so it is a label,
    # not an acronym; the label belongs with the other names.
    assert facts.acronyms is None
    assert facts.other_names is not None
    assert "University of Twente" in facts.other_names


def test_legal_short_name_repeating_a_name_is_no_acronym() -> None:
    record = record_of("04jsz6e67-5bb14809570e.json")
    facts = facts_of(record)

    # "NWO" is one of OpenAIRE's own alternative names, so the value stays
    # a name; fusion still gets the acronym from sources that type it as one.
    assert facts.acronyms is None
    assert facts.other_names is not None
    assert "NWO" in facts.other_names
    assert facts.name == "Netherlands Organization for Scientific Research"


def test_legal_short_name_that_is_no_name_stays_an_acronym() -> None:
    body = json.loads(
        (FIXTURES / "openaire" / "04jsz6e67-c1a1811a6795.json").read_text()
    )
    body["alternativeNames"] = [
        name for name in body["alternativeNames"] if name != body["legalShortName"]
    ]
    record = openaire.to_record(
        OpenAireOrganization.model_validate(body), fetched_at=FETCHED_AT
    )
    facts = facts_of(record)

    assert facts.acronyms == ["NWO"]
    assert facts.other_names is not None
    assert "NWO" not in facts.other_names
