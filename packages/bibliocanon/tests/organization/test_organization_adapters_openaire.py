"""Adapter tests for OpenAIRE organization records, against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliocanon.adapters.organization import openaire
from bibliocanon.model import Pid
from bibliocanon.organization import OrganizationFacts
from bibliocanon.record import SourceRecord
from bibliofabric.openaire.models import Organization as OpenAireOrganization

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
    not_same(record, "fundref:999900833")

    assert facts.name == "University of Twente"
    assert facts.other_names is not None
    assert "Universiteit Twente" in facts.other_names
    assert facts.country == "NL"
    assert facts.website == "http://www.utwente.nl/en/"
