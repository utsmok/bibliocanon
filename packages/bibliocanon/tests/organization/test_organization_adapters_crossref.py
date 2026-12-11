"""Adapter tests for Crossref funder records, against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.crossref.models import Funder

from bibliocanon.adapters.organization import crossref
from bibliocanon.model import LinkKind, Pid
from bibliocanon.organization import OrganizationFacts, OrgType
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def record_of(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "crossref" / name).read_text())
    return crossref.to_record(Funder.model_validate(body), fetched_at=FETCHED_AT)


def facts_of(record: SourceRecord) -> OrganizationFacts:
    facts = record.facts
    assert isinstance(facts, OrganizationFacts)
    return facts


def same_of(record: SourceRecord, text: str) -> None:
    scheme, _, value = text.partition(":")
    pid = Pid.of(scheme, value)
    assert pid is not None, text
    assert pid in record.same_pids(), f"{text} is not a same pid of {record.key}"


def relations_of(record: SourceRecord, kind: LinkKind) -> set[tuple[str, str]]:
    """``(relation, scheme:value)`` of every link of ``kind``."""
    return {
        (link.relation or "", str(link.pid))
        for link in record.links
        if link.kind is kind
    }


def test_nwo_funder() -> None:
    record = record_of("501100003246.json")
    facts = facts_of(record)

    assert record.source == "crossref"
    assert record.record_id == "10.13039/501100003246"
    same_of(record, "doi:10.13039/501100003246")

    assert facts.name == "Nederlandse Organisatie voor Wetenschappelijk Onderzoek"
    assert facts.other_names is not None
    assert "Dutch Research Council" in facts.other_names
    assert facts.types == [OrgType.FUNDER]
    assert facts.funder is True
    assert facts.metrics is not None and facts.metrics.works_count == 46990

    part = relations_of(record, LinkKind.PART)
    assert ("child", "doi:10.13039/501100024871") in part
    assert ("child", "doi:10.13039/501100024872") in part


def test_replaced_funder_points_at_its_replacement() -> None:
    record = record_of("100004440.json")
    facts = facts_of(record)

    assert facts.name == "Wellcome"
    same_of(record, "doi:10.13039/100004440")
    assert ("replaced-by", "doi:10.13039/100010269") in relations_of(
        record, LinkKind.VERSION
    )


def test_replacing_funder_points_at_what_it_replaces() -> None:
    record = record_of("100010269.json")

    same_of(record, "doi:10.13039/100010269")
    assert ("replaces", "doi:10.13039/100004440") in relations_of(
        record, LinkKind.VERSION
    )
