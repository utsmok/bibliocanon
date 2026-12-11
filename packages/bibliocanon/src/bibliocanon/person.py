"""The person kind: what person records say, and the canonical person."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel

from .model import Affiliation, Canonical, EntityKind, Facts
from .rules import (
    authority,
    compare_equal,
    compare_labels,
    compare_never,
    org_key,
    union,
    url_key,
)
from .vocab import text_key


def affiliation_key(affiliation: Affiliation) -> tuple[object, ...]:
    """One tie per organization, relation, and start year."""
    start = affiliation.start.year if affiliation.start else None
    return (org_key(affiliation.org), affiliation.relation, start)


class PersonMetrics(BaseModel):
    """Counts that differ by source definition and are never combined."""

    works_count: int | None = None
    cited_by_count: int | None = None


class PersonCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    name: Annotated[str | None, authority(compare_labels)] = None
    """The display name, in "Given Family" order."""
    given: Annotated[str | None, authority(compare_labels)] = None
    family: Annotated[str | None, authority(compare_labels)] = None
    other_names: Annotated[list[str] | None, union(text_key)] = None
    """Name variants, transliterations, and earlier names."""
    affiliations: Annotated[list[Affiliation] | None, union(affiliation_key)] = None
    observed_orcids: Annotated[list[str] | None, union()] = None
    """Other ORCID iDs the source sees on this person besides the linked one.

    OpenAlex reports them when a profile carries several ORCIDs, which is an
    upstream split or merge problem; they never become ``same`` links, so two
    records only cluster through ORCIDs their sources themselves carry.
    """
    country: Annotated[str | None, authority(compare_equal)] = None
    """ISO 3166-1 alpha-2 code (``NO``)."""
    urls: Annotated[list[str] | None, union(url_key)] = None
    keywords: Annotated[list[str] | None, union(text_key)] = None
    biography: Annotated[str | None, authority(compare_never)] = None


class PersonFacts(PersonCore, Facts):
    """What one source record says about a person."""

    KIND: ClassVar[EntityKind] = EntityKind.PERSON
    kind: Literal[EntityKind.PERSON] = EntityKind.PERSON
    metrics: PersonMetrics | None = None


class Person(PersonCore, Canonical):
    """A canonical person fused from one or more source records.

    The ORCID iD is the person's key: two records with different ORCIDs never
    join, and a source that links them is reported in
    :attr:`~bibliocanon.model.Canonical.identity_conflicts`.
    """

    KIND: ClassVar[EntityKind] = EntityKind.PERSON
    SCHEMES: ClassVar[tuple[str, ...]] = (
        "orcid",
        "isni",
        "viaf",
        "gnd",
        "wikidata",
        "scopus",
        "openalex",
        "openaire",
        "dblp",
    )
    UNIQUE: ClassVar[frozenset[str]] = frozenset({"orcid"})
    kind: Literal[EntityKind.PERSON] = EntityKind.PERSON
    metrics: dict[str, PersonMetrics] = {}
    """Per-source counts, keyed by source."""

    @property
    def current_affiliations(self) -> list[Affiliation]:
        """Affiliations without an end date."""
        return [a for a in self.affiliations or [] if a.end is None]


__all__ = ["Person", "PersonCore", "PersonFacts", "PersonMetrics", "affiliation_key"]
