"""Clustering and fusion of venue records from different sources."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bibliofabric.crossref.models import Journal
from bibliofabric.issn.models import IssnLRecord, IssnRecord
from bibliofabric.openalex.models import Source
from bibliofabric.sparql import SparqlBindingValue

from bibliocanon.adapters.venue import (
    HostOrg,
    OpenAlexSource,
    PortalRecord,
    crossref_venue,
    issn_venue,
    openalex_venue,
    wikidata_venue,
)
from bibliocanon.discrepancies import (
    APC_CROSS_FIELD,
    correction_payload,
    discrepancies,
)
from bibliocanon.fusion import fuse_cluster
from bibliocanon.identity import cluster
from bibliocanon.model import Amount, ConflictLevel, EntityKind, Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import Venue, VenueFacts

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "venue"


def load(kind: str, name: str) -> Any:
    return json.loads((FIXTURES / kind / f"{name}.json").read_text())


def venue_of(records):
    groups = cluster(records)
    assert len(groups) == 1, [sorted(p.value for p in g.identifiers) for g in groups]
    entity = fuse_cluster(groups[0])
    assert isinstance(entity, Venue)
    return entity


def _record(
    source: str, record_id: str, issn_l: str, facts: VenueFacts
) -> SourceRecord:
    pid = Pid.of("issnl", issn_l)
    assert pid is not None
    return SourceRecord(
        source=source,
        record_id=record_id,
        fetched_at=FETCHED_AT,
        links=[Link(kind=LinkKind.SAME, pid=pid)],
        facts=facts,
    )


def test_false_has_apc_beside_a_price_is_a_cross_field_discrepancy() -> None:
    """DOAJ's diamond flag next to OpenAlex's listed price is one disagreement."""
    venue = venue_of(
        [
            _record("doaj", "1433-8351", "1433-8351", VenueFacts(has_apc=False)),
            _record(
                "openalex",
                "S1433-8351",
                "1433-8351",
                VenueFacts(apc_prices=[Amount(value=2250, currency="EUR")]),
            ),
        ]
    )

    found = discrepancies([venue])

    assert [item.field for item in found] == [APC_CROSS_FIELD]
    (item,) = found
    assert item.level is ConflictLevel.CONFLICT
    assert item.chosen == ["doaj"]
    assert item.chosen_value is False
    assert item.values == {
        "doaj": False,
        "openalex": [{"value": 2250.0, "currency": "EUR"}],
    }
    assert item.dissent == ["openalex"]
    assert item.fix_at["openalex"].url is not None
    assert discrepancies([venue], fields=["has_apc"]) == []
    draft = correction_payload(item, venue)["openalex"]
    assert draft.startswith(
        "What is wrong: sources disagree on whether the journal charges an APC. "
        "OpenAlex says 2,250 EUR; DOAJ says no.\n"
    )


def test_consistent_apc_data_has_no_cross_field_discrepancy() -> None:
    venue = venue_of(
        [
            _record("doaj", "1867-4828", "1867-4828", VenueFacts(has_apc=False)),
            _record("openalex", "S1867-4828", "1867-4828", VenueFacts()),
        ]
    )

    assert discrepancies([venue]) == []
    # OpenAlex lists "no APC" as a 0.0 price, which agrees with DOAJ.
    zero = venue_of(
        [
            _record("doaj", "1867-4828", "1867-4828", VenueFacts(has_apc=False)),
            _record(
                "openalex",
                "S1867-4828",
                "1867-4828",
                VenueFacts(apc_prices=[Amount(value=0.0, currency="USD")]),
            ),
        ]
    )
    assert discrepancies([zero]) == []


def test_print_and_e_issn_from_different_sources_cluster() -> None:
    """The print ISSN (Crossref) and the e-ISSN (OpenAlex) join over the ISSN-L."""
    crossref = crossref_venue(
        Journal.model_validate(load("crossref", "0028-0836")), fetched_at=FETCHED_AT
    )
    payload = load("openalex", "1476-4687")
    host = payload["host"]
    ror = Pid.of("ror", host["ids"]["ror"])
    openalex = openalex_venue(
        OpenAlexSource(
            source=Source.model_validate(payload["source"]),
            host=HostOrg(name=host["display_name"], ror=ror.value if ror else None),
        ),
        fetched_at=FETCHED_AT,
    )
    entity = venue_of([crossref, openalex])
    assert entity.canonical_id == "urn:biblio:venue:issnl:0028-0836"
    values = {(pid.scheme, pid.value) for pid in entity.identifiers}
    assert ("issnl", "0028-0836") in values
    assert ("issn", "0028-0836") in values
    assert ("issn", "1476-4687") in values
    assert entity.name == "Nature"
    assert entity.publisher_org is not None and entity.publisher_org.ror == "03dsk4d59"
    assert entity.metrics["openalex"].works_count is not None
    assert entity.metrics["crossref"].works_count is not None


def test_title_discrepancy_across_sources() -> None:
    """The Portal's current title wins; Wikidata's older name dissents at minor level."""
    payload = load("issn", "0003-9276")
    portal = issn_venue(
        PortalRecord(
            record=IssnRecord.model_validate(payload["record"]),
            cluster=IssnLRecord.model_validate(payload["issn_l"]),
        ),
        fetched_at=FETCHED_AT,
    )
    crossref = crossref_venue(
        Journal.model_validate(load("crossref", "0003-9276")), fetched_at=FETCHED_AT
    )
    wikidata = [
        wikidata_venue(
            {
                name: SparqlBindingValue.model_validate(bound)
                for name, bound in row.items()
            },
            fetched_at=FETCHED_AT,
        )
        for row in load("wikidata", "0003-9276") + load("wikidata", "0302-8933")
    ]
    entity = venue_of([portal, crossref, *wikidata])
    assert entity.canonical_id == "urn:biblio:venue:issnl:0003-9276"
    provenance = entity.provenance["name"]
    assert provenance.chosen == ["issn"]
    assert entity.name == "Archiv für Mikrobiologie."
    assert provenance.conflict is ConflictLevel.MINOR
    assert "wikidata" in provenance.dissent
    assert provenance.values["wikidata"] == "Archives of Microbiology"


def test_venue_facts_type_roundtrip() -> None:
    facts = VenueFacts(name="x", issns=["2041-1723"])
    assert facts.KIND.value == "venue"


def test_venue_oa_model_follows_open_access_and_apc() -> None:
    assert (
        Venue(
            canonical_id="urn:biblio:venue:issnl:0000-0000",
            identifiers=[],
            kind=EntityKind.VENUE,
            open_access=True,
            apc=None,
        ).oa_model
        == "open"
    )
    assert (
        Venue(
            canonical_id="urn:biblio:venue:issnl:0000-0000",
            identifiers=[],
            kind=EntityKind.VENUE,
            open_access=True,
            has_apc=False,
        ).oa_model
        == "diamond"
    )
    assert Venue(
        canonical_id="urn:biblio:venue:issnl:0000-0000",
        identifiers=[],
        kind=EntityKind.VENUE,
        open_access=True,
        apc={"value": 0, "currency": "USD"},
    ).oa_model == ("diamond")
    assert Venue(
        canonical_id="urn:biblio:venue:issnl:0000-0000",
        identifiers=[],
        kind=EntityKind.VENUE,
        open_access=True,
        apc={"value": 2500, "currency": "EUR"},
    ).oa_model == ("gold")
    assert Venue(
        canonical_id="urn:biblio:venue:issnl:0000-0000",
        identifiers=[],
        kind=EntityKind.VENUE,
        open_access=False,
        apc={"value": 0, "currency": "USD"},
    ).oa_model is (None)
    assert (
        Venue(
            canonical_id="urn:biblio:venue:issnl:0000-0000",
            identifiers=[],
            kind=EntityKind.VENUE,
        ).oa_model
        is None
    )
