"""The venue kind: journals, series, conferences, and repositories."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, computed_field

from .model import Amount, Canonical, EntityKind, Facts, License, OrgRef, Topic
from .rules import (
    ANY_TRUE,
    authority,
    compare_amounts,
    compare_equal,
    compare_labels,
    compare_orgs,
    compare_urls,
    topic_key,
    union,
)
from .vocab import country_code_problem, homepage_problem, text_key


class VenueType(StrEnum):
    """Venue types, following the OpenAlex source types."""

    JOURNAL = "journal"
    BOOK_SERIES = "book-series"
    CONFERENCE = "conference"
    REPOSITORY = "repository"
    PLATFORM = "platform"
    """An ebook or content platform that hosts many titles."""
    OTHER = "other"


def _license_key(license: License) -> str:
    return license.key


class VenueMetrics(BaseModel):
    """Counts that differ by source definition and are never combined."""

    works_count: int | None = None
    cited_by_count: int | None = None
    h_index: int | None = None
    i10_index: int | None = None


class VenueCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    name: Annotated[str | None, authority(compare_labels)] = None
    abbreviated_name: Annotated[str | None, authority(compare_labels)] = None
    other_names: Annotated[list[str] | None, union(text_key)] = None
    type: Annotated[VenueType | None, authority(compare_equal)] = None
    issn_l: Annotated[str | None, authority(compare_equal)] = None
    issns: Annotated[list[str] | None, union()] = None
    publisher: Annotated[str | None, authority(compare_labels)] = None
    publisher_org: Annotated[OrgRef | None, authority(compare_orgs)] = None
    """The publisher as an organization, with a ROR id where a source gives one."""
    country: Annotated[str | None, authority(compare_equal, country_code_problem)] = (
        None
    )
    """ISO 3166-1 alpha-2 code of the publisher or the registering ISSN centre."""
    homepage: Annotated[str | None, authority(compare_urls, homepage_problem)] = None
    languages: Annotated[list[str] | None, union()] = None
    """ISO 639-1 codes."""
    open_access: Annotated[bool | None, authority(compare_equal)] = None
    """Whether every article is open access on publication."""
    in_doaj: Annotated[bool | None, ANY_TRUE] = None
    seal: Annotated[bool | None, ANY_TRUE] = None
    """A quality seal a source grants, such as the DOAJ Seal."""
    apc: Annotated[Amount | None, authority(compare_amounts)] = None
    """The article processing charge; zero for a journal without charges."""
    has_apc: Annotated[bool | None, authority(compare_equal)] = None
    """Whether the venue charges an APC: ``False`` is a diamond journal, and
    ``None`` leaves the model unknown (DOAJ states it, other sources do not).
    A false value beside a listed :attr:`apc_prices` entry is reported as the
    ``has_apc.apc_prices`` discrepancy."""
    apc_prices: Annotated[list[Amount] | None, union()] = None
    """Every listed APC price in its own currency."""
    licenses: Annotated[list[License] | None, union(_license_key)] = None
    start_year: Annotated[int | None, authority(compare_equal)] = None
    end_year: Annotated[int | None, authority(compare_equal)] = None
    """The year the venue ceased, when it did."""
    oa_start: Annotated[int | None, authority(compare_equal)] = None
    """The year from which every new content is open access, when the source
    tracks it (DOAJ ``oa_start``)."""
    keywords: Annotated[list[str] | None, union(text_key)] = None
    topics: Annotated[list[Topic] | None, union(topic_key)] = None
    preservation: Annotated[list[str] | None, union()] = None
    """The digital preservation services that archive the venue, such as ``CLOCKSS``."""
    review_process: Annotated[list[str] | None, union()] = None
    """The peer review descriptions a source publishes."""
    status: Annotated[str | None, authority(compare_equal)] = None
    """The ISSN status, such as ``register`` or ``cancelled``, when the source tracks it."""


class VenueFacts(VenueCore, Facts):
    """What one source record says about a venue."""

    KIND: ClassVar[EntityKind] = EntityKind.VENUE
    kind: Literal[EntityKind.VENUE] = EntityKind.VENUE
    metrics: VenueMetrics | None = None


class Venue(VenueCore, Canonical):
    """A canonical venue fused from one or more source records.

    The ISSN-L is the key (scheme ``issnl``): records of one journal with
    different ISSN-Ls never join. Each ISSN is a ``same`` identifier too, so a
    source that knows only the print ISSN still joins. Former and later
    titles are ``version`` links.
    """

    KIND: ClassVar[EntityKind] = EntityKind.VENUE
    SCHEMES: ClassVar[tuple[str, ...]] = (
        "issnl",
        "issn",
        "isbn",
        "wikidata",
        "openalex",
        "doaj",
        "opendoar",
        "re3data",
        "openaire",
        "oai",
    )
    UNIQUE: ClassVar[frozenset[str]] = frozenset({"issnl"})
    kind: Literal[EntityKind.VENUE] = EntityKind.VENUE
    metrics: dict[str, VenueMetrics] = {}
    """Per-source counts, keyed by source."""

    @computed_field
    @property
    def oa_model(self) -> str | None:
        """The open access model: ``diamond`` without charges, ``gold`` with
        them, ``open`` when a source says OA but no source states charges."""
        if self.open_access is not True:
            return None
        if self.has_apc is False or (self.apc is not None and self.apc.value == 0):
            return "diamond"
        if self.has_apc is True or self.apc is not None:
            return "gold"
        return "open"


__all__ = ["Venue", "VenueCore", "VenueFacts", "VenueMetrics", "VenueType"]
