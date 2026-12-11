"""Typed records: identifiers, links, per-source facts, and the fused work."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from bibliofabric.ids import (
    is_doi,
    normalize_arxiv,
    normalize_doi,
    normalize_isbn,
    normalize_issn,
    normalize_orcid,
    normalize_pmcid,
    normalize_pmid,
    normalize_ror,
)

_ORCID_SHAPE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
_ISSN_SHAPE = re.compile(r"^\d{4}-\d{3}[\dX]$")
_DIGITS = re.compile(r"^\d+$")
_PMCID_SHAPE = re.compile(r"^PMC\d+$")
_ROR_SHAPE = re.compile(r"^0[a-z0-9]{6}\d{2}$")
_FUNDREF_PREFIX = "10.13039/"


def _openalex_key(value: str) -> str:
    return value.strip().rsplit("/", 1)[-1].upper()


_NORMALIZERS: dict[str, tuple[Callable[[str], str], re.Pattern[str] | None]] = {
    "doi": (normalize_doi, None),
    "pmid": (normalize_pmid, _DIGITS),
    "pmcid": (normalize_pmcid, _PMCID_SHAPE),
    "arxiv": (normalize_arxiv, None),
    "orcid": (lambda v: normalize_orcid(v).upper(), _ORCID_SHAPE),
    "ror": (normalize_ror, _ROR_SHAPE),
    "issn": (normalize_issn, _ISSN_SHAPE),
    "isbn": (normalize_isbn, None),
    "openalex": (_openalex_key, None),
    "mag": (str.strip, _DIGITS),
}

SCHEME_RANK: tuple[str, ...] = (
    "doi",
    "pmid",
    "pmcid",
    "arxiv",
    "isbn",
    "handle",
    "openalex",
    "openaire",
    "omid",
    "s2",
    "mag",
)
"""Order in which a cluster's identifiers name it in ``canonical_id``."""


class Pid(BaseModel):
    """A normalized persistent identifier: a scheme and a value."""

    model_config = ConfigDict(frozen=True)

    scheme: str
    value: str

    @classmethod
    def of(cls, scheme: str, raw: str | None) -> Pid | None:
        """Normalize ``raw`` for ``scheme``; ``None`` when it is empty or malformed.

        Schemes with a normalizer in :mod:`bibliofabric.ids` are normalized and
        shape-checked (a DOI must look like ``10.<prefix>/<suffix>``, an ORCID
        like ``0000-0002-1825-0097``). Other schemes keep the trimmed value.
        """
        if raw is None or not raw.strip():
            return None
        scheme = scheme.lower()
        if scheme == "doi":
            value = normalize_doi(raw)
            return cls(scheme="doi", value=value) if is_doi(value) else None
        normalizer = _NORMALIZERS.get(scheme)
        if normalizer is None:
            return cls(scheme=scheme, value=raw.strip())
        function, shape = normalizer
        value = function(raw)
        if shape is not None and not shape.match(value):
            return None
        return cls(scheme=scheme, value=value)

    @property
    def is_fundref(self) -> bool:
        """Whether this is a Crossref Funder Registry DOI (``10.13039/...``)."""
        return self.scheme == "doi" and self.value.startswith(_FUNDREF_PREFIX)

    def __str__(self) -> str:
        return f"{self.scheme}:{self.value}"


class LinkKind(StrEnum):
    """What an identifier link asserts about the record that carries it."""

    SAME = "same"
    """Both identifiers name this record."""
    VERSION = "version"
    """The identifier names another version of the same work."""
    PART = "part"
    """The identifier names a part of this record, or its container."""
    SUPPLEMENT = "supplement"
    """The identifier names supplementary material, or the work it supplements."""
    RELATED = "related"
    """Any other typed relation, such as a review or a comment."""


class Link(BaseModel):
    """A typed link from a source record to an identifier."""

    model_config = ConfigDict(frozen=True)

    kind: LinkKind
    pid: Pid
    relation: str | None = None
    """The source's own name for the relation, such as ``has-preprint``."""


class WorkType(StrEnum):
    """Canonical work types; each source type maps to one of these."""

    ARTICLE = "article"
    REVIEW = "review"
    PREPRINT = "preprint"
    BOOK = "book"
    CHAPTER = "chapter"
    PROCEEDINGS = "proceedings"
    PROCEEDINGS_ARTICLE = "proceedings-article"
    DISSERTATION = "dissertation"
    REPORT = "report"
    DATASET = "dataset"
    SOFTWARE = "software"
    PEER_REVIEW = "peer-review"
    EDITORIAL = "editorial"
    LETTER = "letter"
    ERRATUM = "erratum"
    OTHER = "other"


class PartialDate(BaseModel):
    """A date that may lack its month or day, as sources often publish them."""

    model_config = ConfigDict(frozen=True)

    year: int
    month: int | None = None
    day: int | None = None

    @classmethod
    def parse(cls, value: str | None) -> PartialDate | None:
        """Parse ``YYYY``, ``YYYY-MM``, ``YYYY-MM-DD``, or an ISO timestamp."""
        if not value:
            return None
        match = re.match(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", value.strip())
        if match is None:
            return None
        year, month, day = match.groups()
        return cls(
            year=int(year),
            month=int(month) if month else None,
            day=int(day) if day and month else None,
        )

    @classmethod
    def from_parts(cls, parts: list[int | None] | None) -> PartialDate | None:
        """Build from Crossref ``date-parts`` (``[year, month, day]``, each optional)."""
        if not parts:
            return None
        year, month, day, *_ = [*parts, None, None]
        if year is None:
            return None
        return cls(year=year, month=month, day=day if month is not None else None)

    def __str__(self) -> str:
        text = f"{self.year:04d}"
        if self.month is not None:
            text += f"-{self.month:02d}"
            if self.day is not None:
                text += f"-{self.day:02d}"
        return text


class OrgRef(BaseModel):
    """An organization as a work names it: a name and, when known, a ROR id."""

    model_config = ConfigDict(frozen=True)

    name: str | None = None
    ror: str | None = None


class PersonRef(BaseModel):
    """One author of a work."""

    name: str
    """The display name, in "Given Family" order."""
    given: str | None = None
    family: str | None = None
    orcid: str | None = None
    orcid_pending: bool = False
    """``True`` when the source marks the ORCID as not yet confirmed (OpenAIRE ``orcid_pending``)."""
    affiliations: list[OrgRef] = []
    orcid_sources: list[str] = []
    """Sources that assert :attr:`orcid`; filled by fusion."""


class VenueRef(BaseModel):
    """The journal, series, book, or repository a work appeared in."""

    name: str | None = None
    issns: list[str] = []
    issn_l: str | None = None


class License(BaseModel):
    """A license as the source states it, mapped to SPDX where the source allows."""

    model_config = ConfigDict(frozen=True)

    raw: str
    spdx: str | None = None
    """The SPDX id, set only when the source states a version (``CC-BY-4.0``)."""
    family: str | None = None
    """The license without its version (``cc-by-nc-nd``); sources that omit the version still compare."""

    @property
    def key(self) -> str:
        """The value fusion deduplicates on: the family, else the raw text."""
        return self.family or self.raw


class Funding(BaseModel):
    """One funder, with an award code when the source gives one."""

    funder_name: str | None = None
    funder_ids: list[Pid] = []
    """Funder identifiers: ``ror``, and ``doi`` for FundRef ids."""
    award: str | None = None
    sources: list[str] = []
    """Sources that assert this funding; filled by fusion."""


class SourceMetrics(BaseModel):
    """Counts and statuses that differ by source definition and are never combined."""

    cited_by_count: int | None = None
    references_count: int | None = None
    oa_status: str | None = None


class Claim(BaseModel):
    """One field value asserted by one source record."""

    field: str
    value: Any
    source: str
    record_id: str


class WorkCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    title: str | None = None
    subtitle: str | None = None
    type: WorkType | None = None
    source_type: str | None = None
    """The source's own type label, before mapping to :class:`WorkType`."""
    issued: PartialDate | None = None
    published_online: PartialDate | None = None
    published_print: PartialDate | None = None
    venue: VenueRef | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    publisher: str | None = None
    abstract: str | None = None
    language: str | None = None
    """ISO 639-1 code (``en``) when the source gives one that maps."""
    authors: list[PersonRef] | None = None
    licenses: list[License] | None = None
    funding: list[Funding] | None = None
    retracted: bool | None = None

    @property
    def year(self) -> int | None:
        """The year of :attr:`issued`, else of the online date."""
        date = self.issued or self.published_online
        return date.year if date is not None else None


class WorkFacts(WorkCore):
    """What one source record says about a work."""

    metrics: SourceMetrics | None = None

    def claims(self, source: str, record_id: str) -> list[Claim]:
        """Return one :class:`Claim` per field this record sets."""
        dumped = self.model_dump(mode="json", exclude_none=True)
        return [
            Claim(field=name, value=value, source=source, record_id=record_id)
            for name, value in dumped.items()
        ]


class SourceRecord(BaseModel):
    """One record from one source, mapped to facts and typed links."""

    source: str
    record_id: str
    """The source's own id for the record (an OpenAlex W-id, a DOI, ...)."""
    fetched_at: datetime
    links: list[Link]
    """Every identifier the record carries; the ``same`` links name the record itself."""
    facts: WorkFacts
    response_id: int | None = None
    """Row id of the stored HTTP response this record came from, when stored."""

    def same_pids(self) -> list[Pid]:
        """Identifiers that name this record."""
        return [link.pid for link in self.links if link.kind is LinkKind.SAME]


class Strategy(StrEnum):
    """How fusion combines one field across sources."""

    AUTHORITY = "authority"
    UNION = "union"
    PER_SOURCE = "per_source"
    ANY_TRUE = "any_true"


class ConflictLevel(StrEnum):
    """How strongly the sources disagree on one field."""

    NONE = "none"
    MINOR = "minor"
    """The values differ in a known, explained way, such as a print year one after the online year."""
    CONFLICT = "conflict"


class FieldProvenance(BaseModel):
    """Where a fused field's value came from and what the other sources said."""

    strategy: Strategy
    chosen: list[str]
    """Sources whose value was used (one for ``authority``, all contributors for ``union``)."""
    values: dict[str, Any]
    """Each source's own value, JSON-serialized."""
    conflict: ConflictLevel = ConflictLevel.NONE


class ClusterLink(BaseModel):
    """A typed link from a fused work to an identifier outside its cluster."""

    kind: LinkKind
    pid: Pid
    relations: list[str] = []
    sources: list[str] = []


class Work(WorkCore):
    """A canonical work fused from one or more source records."""

    canonical_id: str
    """``urn:biblio:work:<scheme>:<value>`` from the best identifier of the cluster."""
    identifiers: list[Pid]
    """Every identifier that names this work (its ``same`` cluster)."""
    links: list[ClusterLink] = []
    """Versions, parts, supplements, and other related works."""
    metrics: dict[str, SourceMetrics] = {}
    """Per-source counts and statuses, keyed by source."""
    records: dict[str, list[str]] = {}
    """The record ids each source contributed, keyed by source."""
    provenance: dict[str, FieldProvenance] = {}

    def conflicts(self, *, include_minor: bool = False) -> dict[str, FieldProvenance]:
        """Return the fields whose sources disagree."""
        levels = {ConflictLevel.CONFLICT}
        if include_minor:
            levels.add(ConflictLevel.MINOR)
        return {
            name: entry
            for name, entry in self.provenance.items()
            if entry.conflict in levels
        }

    def pid(self, scheme: str) -> str | None:
        """Return the first identifier value of ``scheme``, if the work has one."""
        return next((p.value for p in self.identifiers if p.scheme == scheme), None)


__all__ = [
    "SCHEME_RANK",
    "Claim",
    "ClusterLink",
    "ConflictLevel",
    "FieldProvenance",
    "Funding",
    "License",
    "Link",
    "LinkKind",
    "OrgRef",
    "PartialDate",
    "PersonRef",
    "Pid",
    "SourceMetrics",
    "SourceRecord",
    "Strategy",
    "VenueRef",
    "Work",
    "WorkCore",
    "WorkFacts",
    "WorkType",
]
