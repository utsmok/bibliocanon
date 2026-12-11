"""Fusion tests: one EC grant across OpenAIRE and OpenAlex, and the
same award code under two funders that must never merge."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.openaire.models.project import Project as OpenAireProject
from bibliofabric.openalex.models.award import Award

from bibliocanon.adapters.project import openaire, openalex
from bibliocanon.fusion import fuse_cluster
from bibliocanon.identity import cluster
from bibliocanon.model import ConflictLevel
from bibliocanon.project import Project
from bibliocanon.record import SourceRecord

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "project"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def fixture(source: str, name: str) -> dict:
    return json.loads((FIXTURES / source / f"{name}.json").read_text())


def openaire_record() -> SourceRecord:
    body = fixture("openaire", "search-ec-856619")
    return openaire.to_record(
        OpenAireProject.model_validate(body["results"][0]), fetched_at=FETCHED_AT
    )


def openalex_records(name: str) -> list[SourceRecord]:
    body = fixture("openalex", name)
    return [
        openalex.to_record(Award.model_validate(entry), fetched_at=FETCHED_AT)
        for entry in body["results"]
    ]


def project_of(record: SourceRecord) -> Project:
    entity = fuse_cluster(cluster([record])[0])
    assert isinstance(entity, Project)
    return entity


def test_openaire_and_openalex_fuse_into_one_ec_grant() -> None:
    records = [openaire_record(), *openalex_records("search-ec-856619")]

    groups = cluster(records)
    assert len(groups) == 1
    group = groups[0]
    assert {record.source for record in group.records} == {"openaire", "openalex"}
    assert group.canonical_id == "urn:biblio:project:award:EC/856619"
    assert not group.identity_conflicts

    entity = fuse_cluster(group)
    assert isinstance(entity, Project)
    assert entity.canonical_id == "urn:biblio:project:award:EC/856619"
    assert entity.pid("award") == "EC/856619"
    assert entity.pid("doi") == "10.3030/856619"
    assert entity.pid("openaire") == "corda__h2020::1add62463db5aee52bebe5ab93044024"
    assert entity.pid("openalex") == "G7931441141"

    assert entity.title == "Solar Twinning to Create Solar Research Twins"
    assert entity.acronym == "SolarTwins"
    # Amounts are per-source facts: the two sums differ by 25 cents, which
    # is rounding, so fusion keeps each source's value and marks it minor.
    assert entity.provenance["amount"].values == {
        "openaire": {"value": 799446.0, "currency": "EUR"},
        "openalex": {"value": 799446.25, "currency": "EUR"},
    }
    assert entity.provenance["amount"].conflict is ConflictLevel.MINOR
    assert "amount" not in entity.conflicts()
    conflicting = entity.conflicts(include_minor=True)
    assert "amount" in conflicting
    assert "title" not in conflicting


def test_same_code_under_two_funders_does_not_merge() -> None:
    records = openalex_records("search-13681-two-funders")
    assert len(records) == 2

    groups = cluster(records)
    assert len(groups) == 2
    ids = {group.canonical_id for group in groups}
    assert ids == {
        "urn:biblio:project:award:NWO/13681",
        "urn:biblio:project:award:SSHRC/13681",
    }
    assert all(not group.identity_conflicts for group in groups)

    entities = [project_of(record) for record in records]
    award_ids = [
        entity.pid("award") for entity in entities if entity.pid("award") is not None
    ]
    assert set(award_ids) == {"NWO/13681", "SSHRC/13681"}
