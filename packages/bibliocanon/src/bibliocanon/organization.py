"""The organization kind: institutions, companies, and funders."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel

from .model import Canonical, EntityKind, Facts
from .rules import (
    ANY_TRUE,
    authority,
    compare_equal,
    compare_labels,
    compare_urls,
    union,
)
from .vocab import text_key


class OrgType(StrEnum):
    """Organization types, following the ROR vocabulary."""

    EDUCATION = "education"
    FUNDER = "funder"
    HEALTHCARE = "healthcare"
    COMPANY = "company"
    ARCHIVE = "archive"
    NONPROFIT = "nonprofit"
    GOVERNMENT = "government"
    FACILITY = "facility"
    OTHER = "other"


class OrgStatus(StrEnum):
    """Whether the organization still exists, as ROR records it."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    """The organization closed or merged into another; its record stays."""
    WITHDRAWN = "withdrawn"
    """The registry entry was a mistake or a duplicate."""


class OrgMetrics(BaseModel):
    """Counts that differ by source definition and are never combined."""

    works_count: int | None = None
    cited_by_count: int | None = None
    grants_count: int | None = None


class OrganizationCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    name: Annotated[str | None, authority(compare_labels)] = None
    other_names: Annotated[list[str] | None, union(text_key)] = None
    """Labels in other languages and former or alternative names."""
    acronyms: Annotated[list[str] | None, union(text_key)] = None
    types: Annotated[list[OrgType] | None, union()] = None
    funder: Annotated[bool | None, ANY_TRUE] = None
    """Whether any source lists the organization as a research funder."""
    country: Annotated[str | None, authority(compare_equal)] = None
    """ISO 3166-1 alpha-2 code (``NO``)."""
    city: Annotated[str | None, authority(compare_labels)] = None
    website: Annotated[str | None, authority(compare_urls)] = None
    established: Annotated[int | None, authority(compare_equal)] = None
    """The year the organization was founded."""
    status: Annotated[OrgStatus | None, authority(compare_equal)] = None


class OrganizationFacts(OrganizationCore, Facts):
    """What one source record says about an organization."""

    KIND: ClassVar[EntityKind] = EntityKind.ORGANIZATION
    kind: Literal[EntityKind.ORGANIZATION] = EntityKind.ORGANIZATION
    metrics: OrgMetrics | None = None


class Organization(OrganizationCore, Canonical):
    """A canonical organization fused from one or more source records.

    The ROR id is the key: two records with different ROR ids never join. A
    funder's Crossref Funder Registry DOI (``doi:10.13039/...``) is one of its
    identifiers; several Funder DOIs may name one ROR organization. Parents and
    children are ``part`` links, predecessors and successors ``version`` links.
    """

    KIND: ClassVar[EntityKind] = EntityKind.ORGANIZATION
    SCHEMES: ClassVar[tuple[str, ...]] = (
        "ror",
        "doi",
        "isni",
        "grid",
        "wikidata",
        "lei",
        "openalex",
        "openaire",
    )
    UNIQUE: ClassVar[frozenset[str]] = frozenset({"ror"})
    kind: Literal[EntityKind.ORGANIZATION] = EntityKind.ORGANIZATION
    metrics: dict[str, OrgMetrics] = {}
    """Per-source counts, keyed by source."""

    @property
    def fundref(self) -> list[str]:
        """The organization's Funder Registry DOIs."""
        return [p.value for p in self.identifiers if p.is_fundref]


__all__ = [
    "OrgMetrics",
    "OrgStatus",
    "OrgType",
    "Organization",
    "OrganizationCore",
    "OrganizationFacts",
]
