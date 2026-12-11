"""Source records of every entity kind, and the registry of kinds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from .model import Canonical, EntityKind, Facts, Link, LinkKind, Pid
from .organization import Organization, OrganizationFacts
from .person import Person, PersonFacts
from .project import Project, ProjectFacts
from .venue import Venue, VenueFacts
from .work import Work, WorkFacts

type AnyFacts = Annotated[
    WorkFacts | PersonFacts | OrganizationFacts | VenueFacts | ProjectFacts,
    Field(discriminator="kind"),
]


class SourceRecord(BaseModel):
    """One record from one source, mapped to facts and typed links."""

    source: str
    record_id: str
    """The source's own id for the record (an OpenAlex W-id, a DOI, an ORCID iD, ...)."""
    fetched_at: datetime
    links: list[Link]
    """Every identifier the record carries; the ``same`` links name the entity itself."""
    facts: AnyFacts
    response_id: int | None = None
    """Row id of the stored HTTP response this record came from, when stored."""

    @property
    def kind(self) -> EntityKind:
        """The kind of entity the record describes."""
        return self.facts.KIND

    @property
    def key(self) -> str:
        """``source:record_id``, unique across sources."""
        return f"{self.source}:{self.record_id}"

    def same_pids(self) -> list[Pid]:
        """Identifiers that name this record's entity."""
        return [link.pid for link in self.links if link.kind is LinkKind.SAME]


@dataclass(frozen=True)
class KindSpec:
    """The facts and canonical model of one entity kind."""

    kind: EntityKind
    facts: type[Facts]
    canonical: type[Canonical]


KINDS: dict[EntityKind, KindSpec] = {
    spec.kind: spec
    for spec in (
        KindSpec(EntityKind.WORK, WorkFacts, Work),
        KindSpec(EntityKind.PERSON, PersonFacts, Person),
        KindSpec(EntityKind.ORGANIZATION, OrganizationFacts, Organization),
        KindSpec(EntityKind.VENUE, VenueFacts, Venue),
        KindSpec(EntityKind.PROJECT, ProjectFacts, Project),
    )
}
"""Every entity kind bibliocanon fuses."""

type AnyEntity = Work | Person | Organization | Venue | Project


__all__ = ["KINDS", "AnyEntity", "AnyFacts", "KindSpec", "SourceRecord"]
