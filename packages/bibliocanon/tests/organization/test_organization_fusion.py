"""Fusion tests: funder records of several sources fold into one organization,
and a withdrawn ROR record never merges into its successor."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.crossref.models import Funder
from bibliofabric.openalex.models import Funder as OpenAlexFunder
from bibliofabric.ror.models import Organization as RorOrganization

from bibliocanon.adapters.organization import crossref, openalex, ror
from bibliocanon.fusion import fuse
from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.organization import Organization, OrganizationFacts
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "organization"


def ror_record(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "ror" / name).read_text())
    return ror.to_record(RorOrganization.model_validate(body), fetched_at=FETCHED_AT)


def crossref_record(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "crossref" / name).read_text())
    return crossref.to_record(Funder.model_validate(body), fetched_at=FETCHED_AT)


def openalex_funder_record(name: str) -> SourceRecord:
    body = json.loads((FIXTURES / "openalex" / name).read_text())
    return openalex.funder_to_record(
        OpenAlexFunder.model_validate(body), fetched_at=FETCHED_AT
    )


def test_nwo_funder_records_of_three_sources_fuse_into_one() -> None:
    records = [
        ror_record("04jsz6e67.json"),
        crossref_record("501100003246.json"),
        openalex_funder_record("501100003246.json"),
    ]

    entities = [entity for entity in fuse(records) if isinstance(entity, Organization)]
    assert len(entities) == 1
    entity = entities[0]

    # The ROR id names the entity in the canonical id, and the OpenAlex
    # funder joined through the Funder Registry DOI both sources share.
    assert entity.canonical_id == "urn:biblio:organization:ror:04jsz6e67"
    assert entity.pid("ror") == "04jsz6e67"
    assert "10.13039/501100003246" in entity.fundref
    assert entity.pid("openalex") == "F4320321800"
    assert sorted(entity.records) == ["crossref", "openalex", "ror"]

    assert entity.funder is True
    assert entity.metrics["crossref"].works_count == 46990
    assert entity.metrics["openalex"].cited_by_count is not None
    # The ROR id sits on a related link of the OpenAlex funder record, so it
    # never becomes a link of the fused entity; the records joined on the
    # shared FundRef DOI instead.
    assert all(
        link.pid.scheme != "ror" or link.kind is not LinkKind.SAME
        for link in entity.links
    )


def test_withdrawn_ror_never_merges_into_its_successor() -> None:
    records = [ror_record("withdrawn.json"), ror_record("006hf6230.json")]

    entities = {
        entity.canonical_id: entity
        for entity in fuse(records)
        if isinstance(entity, Organization)
    }
    assert len(entities) == 2
    withdrawn = entities["urn:biblio:organization:ror:040ss6920"]
    successor = entities["urn:biblio:organization:ror:006hf6230"]

    assert withdrawn.canonical_id == "urn:biblio:organization:ror:040ss6920"
    assert successor.canonical_id == "urn:biblio:organization:ror:006hf6230"
    assert withdrawn.identity_conflicts == []
    assert successor.identity_conflicts == []
    # The withdrawn record points at the successor through a version link,
    # which fusion keeps as a link instead of a merge.
    assert [
        (link.kind, link.relations, str(link.pid))
        for link in withdrawn.links
        if link.pid.value == "03artm726"
    ] == [(LinkKind.VERSION, ["successor"], "ror:03artm726")]


def test_rounded_coordinates_merge_into_one_place() -> None:
    links = [Link(kind=LinkKind.SAME, pid=Pid(scheme="ror", value="04jsz6e67"))]
    records = [
        SourceRecord(
            source="ror",
            record_id="04jsz6e67",
            fetched_at=FETCHED_AT,
            links=links,
            facts=OrganizationFacts(
                latitude=52.239278, longitude=6.854492, country="NL"
            ),
        ),
        SourceRecord(
            source="wikidata",
            record_id="Q11739",
            fetched_at=FETCHED_AT,
            links=links,
            facts=OrganizationFacts(latitude=52.24, longitude=6.87, country="NL"),
        ),
    ]
    entities = [entity for entity in fuse(records) if isinstance(entity, Organization)]
    assert len(entities) == 1
    assert entities[0].latitude == 52.239278
    assert entities[0].longitude == 6.854492
    assert entities[0].warnings == []
