"""The organization kind: institutions, companies, and funders."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel

from .model import Canonical, EntityKind, Facts, Topic
from .rules import (
    ANY_TRUE,
    authority,
    compare_coords,
    compare_equal,
    compare_labels,
    compare_urls,
    topic_key,
    union,
    url_key,
)
from .vocab import country_code_problem, text_key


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
    h_index: int | None = None


_SHORT_ACRONYM = 10
"""A short value reads as an acronym even when it carries spaces (``U PENN``)."""


def _looks_like_acronym(value: str) -> bool:
    if len(value) > _SHORT_ACRONYM:
        return False
    letters = [char for char in value if char.isalpha()]
    if not letters:
        return False
    upper = sum(1 for char in letters if char.isupper())
    return upper * 2 > len(letters)


def _domain_key(domain: str) -> str:
    return domain.strip().lower().rstrip(".")


def split_acronyms(
    candidates: Sequence[str], *, names: Sequence[str | None]
) -> tuple[list[str], list[str]]:
    """Split candidate short names into acronyms and extra names.

    A value is an acronym when it does not repeat one of ``names`` (compared
    casefolded) and looks like one: at most :data:`_SHORT_ACRONYM` characters
    and mostly uppercase. Everything else is a label in its own right and
    belongs with the other names; OpenAIRE's ``legalShortName`` is often the
    full legal name, and Wikidata's P1813 sometimes spells the institution out.
    """
    known = {name.strip().casefold() for name in names if name}
    acronyms: list[str] = []
    extra_names: list[str] = []
    for value in dict.fromkeys(candidate.strip() for candidate in candidates):
        if not value:
            continue
        if value.casefold() in known or not _looks_like_acronym(value):
            extra_names.append(value)
        else:
            acronyms.append(value)
    return acronyms, extra_names


class OrganizationCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    name: Annotated[str | None, authority(compare_labels)] = None
    other_names: Annotated[list[str] | None, union(text_key)] = None
    """Labels in other languages and former or alternative names."""
    acronyms: Annotated[list[str] | None, union(text_key)] = None
    types: Annotated[list[OrgType] | None, union()] = None
    funder: Annotated[bool | None, ANY_TRUE] = None
    """Whether any source lists the organization as a research funder."""
    country: Annotated[str | None, authority(compare_equal, country_code_problem)] = (
        None
    )
    """ISO 3166-1 alpha-2 code (``NO``)."""
    city: Annotated[str | None, authority(compare_labels)] = None
    region: Annotated[str | None, authority(compare_labels)] = None
    """The state or province, as the source spells it (``Overijssel``)."""
    latitude: Annotated[float | None, authority(compare_coords)] = None
    longitude: Annotated[float | None, authority(compare_coords)] = None
    domains: Annotated[list[str] | None, union(_domain_key)] = None
    """The internet domains of the organization's own web addresses (``utwente.nl``)."""
    topics: Annotated[list[Topic] | None, union(topic_key)] = None
    """Terms from controlled schemes: OpenAlex topics and their fields."""
    website: Annotated[str | None, authority(compare_urls)] = None
    urls: Annotated[list[str] | None, union(url_key)] = None
    """Every web address the sources carry, of any type; :attr:`website`
    stays the one homepage."""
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
    "split_acronyms",
]
