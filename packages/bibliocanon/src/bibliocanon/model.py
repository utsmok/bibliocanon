"""Shared typed values: identifiers, links, references, provenance, and the base
classes of every entity kind's facts and canonical record."""

from __future__ import annotations

import re
from collections.abc import Callable
from enum import StrEnum
from typing import Any, ClassVar

from bibliofabric.ids import (
    is_doi,
    normalize_arxiv,
    normalize_doi,
    normalize_gnd,
    normalize_isbn,
    normalize_isni,
    normalize_issn,
    normalize_lei,
    normalize_orcid,
    normalize_pmcid,
    normalize_pmid,
    normalize_raid,
    normalize_ror,
    normalize_viaf,
    normalize_wikidata_qid,
)
from pydantic import BaseModel, ConfigDict, Field

_ORCID_SHAPE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
_ISSN_SHAPE = re.compile(r"^\d{4}-\d{3}[\dX]$")
_DIGITS = re.compile(r"^\d+$")

_ISSN_X_DIGIT = 10
"""The ISSN check digit 10 prints as ``X``."""


def _issn_checksum(value: str) -> bool:
    """The mod-11 ISSN check digit validates the value; ``X`` is the digit 10."""
    core = value.replace("-", "")
    if not re.fullmatch(r"\d{7}[\dX]", core):
        return False
    total = sum(int(digit) * (8 - index) for index, digit in enumerate(core[:7]))
    check = (11 - total % 11) % 11
    return core[7] == ("X" if check == _ISSN_X_DIGIT else str(check))


_PMCID_SHAPE = re.compile(r"^PMC\d+$")
_ROR_SHAPE = re.compile(r"^0[a-z0-9]{6}\d{2}$")
_FUNDREF_PREFIX = "10.13039/"


def _openalex_key(value: str) -> str:
    return value.strip().rsplit("/", 1)[-1].upper()


_QID_SHAPE = re.compile(r"^Q\d+$")
_ISNI_SHAPE = re.compile(r"^\d{15}[\dX]$")
_RESEARCHERID_SHAPE = re.compile(r"^[A-Z]{1,5}-\d{4}-\d{4}$")
_GND_SHAPE = re.compile(
    r"^(?:1[0123]?\d{7}[\dX]|[47]\d{6}-\d|[1-9]\d{0,7}-[\dX]|3\d{7}[\dX])$"
)


def _compact_isni(value: str) -> str:
    """ISNIs compare as 16 characters; ``normalize_isni`` groups them by four."""
    return normalize_isni(value).replace(" ", "")


def _upper(value: str) -> str:
    return value.strip().upper()


def _issn_shape_ok(value: str) -> bool:
    """The ISSN shape plus the check digit; a wrong digit is no ISSN."""
    return _ISSN_SHAPE.match(value) is not None and _issn_checksum(value)


_NORMALIZERS: dict[
    str, tuple[Callable[[str], str], re.Pattern[str] | Callable[[str], bool] | None]
] = {
    "doi": (normalize_doi, None),
    "pmid": (normalize_pmid, _DIGITS),
    "pmcid": (normalize_pmcid, _PMCID_SHAPE),
    "arxiv": (normalize_arxiv, None),
    "orcid": (lambda v: normalize_orcid(v).upper(), _ORCID_SHAPE),
    "ror": (normalize_ror, _ROR_SHAPE),
    "issn": (normalize_issn, _issn_shape_ok),
    "issnl": (normalize_issn, _issn_shape_ok),
    "isbn": (normalize_isbn, None),
    "isni": (_compact_isni, _ISNI_SHAPE),
    "researcherid": (_upper, _RESEARCHERID_SHAPE),
    "wikidata": (normalize_wikidata_qid, _QID_SHAPE),
    "gnd": (normalize_gnd, _GND_SHAPE),
    "viaf": (normalize_viaf, _DIGITS),
    "lei": (normalize_lei, None),
    "raid": (normalize_raid, None),
    "grid": (str.strip, None),
    "openalex": (_openalex_key, None),
    "mag": (str.strip, _DIGITS),
    "scopus": (str.strip, _DIGITS),
}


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
        like ``0000-0002-1825-0097``, an ISSN must carry a valid mod-11 check
        digit). Other schemes keep the trimmed value.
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
        if shape is not None and not (
            shape.match(value) if isinstance(shape, re.Pattern) else shape(value)
        ):
            return None
        return cls(scheme=scheme, value=value)

    @property
    def is_fundref(self) -> bool:
        """Whether this is a Crossref Funder Registry DOI (``10.13039/...``)."""
        return self.scheme == "doi" and self.value.startswith(_FUNDREF_PREFIX)

    def __str__(self) -> str:
        return f"{self.scheme}:{self.value}"


class EntityKind(StrEnum):
    """The kinds of entity bibliocanon fuses."""

    WORK = "work"
    PERSON = "person"
    ORGANIZATION = "organization"
    """Institutions, companies, and funders; a funder is an organization with the ``funder`` type."""
    VENUE = "venue"
    """Journals, book series, conference series, and repositories that publish works."""
    PROJECT = "project"
    """Grants and projects, named by funder and award code."""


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
    country: str | None = None
    """ISO 3166-1 alpha-2 code (``NO``), when the source gives one."""


class PersonRef(BaseModel):
    """One author of a work."""

    name: str
    """The display name, in "Given Family" order."""
    given: str | None = None
    family: str | None = None
    orcid: str | None = None
    orcid_pending: bool = False
    """``True`` when the source marks the ORCID as not yet confirmed (OpenAIRE ``orcid_pending``)."""
    corresponding: bool | None = None
    """``True`` when the source marks the author as corresponding; ``None`` when the source says nothing. The address is never kept."""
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


class Affiliation(BaseModel):
    """A person's tie to an organization, as a person record states it."""

    org: OrgRef
    role: str | None = None
    """The job title or degree, as the source gives it."""
    relation: str = "employment"
    """``employment``, ``education``, ``membership``, or ``affiliation`` when the source does not say."""
    start: PartialDate | None = None
    end: PartialDate | None = None
    sources: list[str] = []
    """Sources that assert this affiliation; filled by fusion."""


class Topic(BaseModel):
    """A subject term from a controlled scheme: a topic, field, MeSH heading, or SDG.

    Free keywords that belong to no scheme are plain strings in a ``keywords``
    field instead.
    """

    name: str
    scheme: str | None = None
    """The vocabulary, lower case: ``openalex-topic``, ``openalex-subfield``,
    ``openalex-field``, ``openalex-domain``, ``mesh``, ``sdg``, ``fos``,
    ``ddc``, ``asjc``, or the source's own scheme name."""
    id: str | None = None
    """The term's id within :attr:`scheme`, such as a MeSH descriptor id."""
    score: float | None = None
    """The source's confidence, between 0 and 1, when it gives one."""
    sources: list[str] = []
    """Sources that assert this topic; filled by fusion."""


class Amount(BaseModel):
    """A sum of money in one currency."""

    model_config = ConfigDict(frozen=True)

    value: float
    currency: str
    """ISO 4217 code (``EUR``)."""


class Claim(BaseModel):
    """One field value asserted by one source record."""

    field: str
    value: Any
    source: str
    record_id: str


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


class Rejected(BaseModel):
    """A source value that fails the field's check, such as a country code
    that is not in ISO 3166-1."""

    value: Any
    reason: str


class FieldProvenance(BaseModel):
    """Where a fused field's value came from and what the other sources said."""

    strategy: Strategy
    chosen: list[str]
    """Sources whose value was used (one for ``authority``, all contributors for ``union``)."""
    values: dict[str, Any]
    """Each source's own value, JSON-serialized."""
    conflict: ConflictLevel = ConflictLevel.NONE
    dissent: list[str] = []
    """Sources whose value differs from the chosen one, at minor or conflict level."""
    pinned: bool = False
    """``True`` when a curator's pin set this field; :attr:`chosen` names the
    pinned source, or ``["curator"]`` for an explicit pinned value."""
    rejected: dict[str, Rejected] = {}
    """Source values that failed the field's check. They never become the
    canonical value and do not count in :attr:`conflict`."""


class ClusterLink(BaseModel):
    """A typed link from a fused work to an identifier outside its cluster."""

    kind: LinkKind
    pid: Pid
    relations: list[str] = []
    sources: list[str] = []


class IdentityConflict(BaseModel):
    """Records name two values of a scheme that names one entity only once.

    Two ORCIDs for one person, or two ROR ids for one organization, mean that
    a source joined records about different entities, or that one entity has
    a duplicate identifier upstream. Clustering refuses such a merge and
    reports it on every cluster involved.
    """

    scheme: str
    values: list[str]
    """The values that met, this cluster's own value first."""
    records: list[str]
    """The records (``source:record_id``) whose identifiers would have joined them."""


class DuplicateCandidate(BaseModel):
    """Another cluster that may name the same entity, found without a shared identifier."""

    canonical_id: str
    rule: str
    """The match rule that fired, such as ``title+year+first_author``."""
    probability: float | None = Field(default=None, ge=0.0, le=1.0)
    """Optional match probability (for example from offline Splink scoring)."""


class CardinalityWarning(BaseModel):
    """One source gave several records for one entity.

    Two or three records merge: their values and metrics combine. More than
    three do not, because a split that large usually means the source lists
    several entities under one identifier; only the first record of the
    source donates values. Every record id is listed either way, so a
    comparison panel can expand them.
    """

    source: str
    count: int
    """How many records ``source`` contributed to the cluster."""
    record_ids: list[str]
    """Every record id of ``source``, in cluster order."""
    merged: bool
    """``False`` when ``count`` exceeds three and only the first record donates values."""


class Facts(BaseModel):
    """What one source record says about one entity.

    Subclasses set :attr:`KIND` and a ``kind`` literal field, and declare each
    fused field with a :class:`~bibliocanon.rules.Rule` in ``Annotated``
    metadata. A ``metrics`` field is never fused: the canonical entity keeps
    it per source.
    """

    KIND: ClassVar[EntityKind]

    def claims(self, source: str, record_id: str) -> list[Claim]:
        """Return one :class:`Claim` per field this record sets."""
        dumped = self.model_dump(mode="json", exclude_none=True, exclude={"kind"})
        return [
            Claim(field=name, value=value, source=source, record_id=record_id)
            for name, value in dumped.items()
        ]


class Canonical(BaseModel):
    """The parts every fused entity has, whatever its kind."""

    KIND: ClassVar[EntityKind]
    SCHEMES: ClassVar[tuple[str, ...]]
    """Order in which the cluster's identifiers name it in ``canonical_id``."""
    UNIQUE: ClassVar[frozenset[str]]
    """Schemes with one value per entity; clustering never joins two values."""

    canonical_id: str
    """``urn:biblio:<kind>:<scheme>:<value>`` from the best identifier of the cluster."""
    identifiers: list[Pid]
    """Every identifier that names this entity (its ``same`` cluster)."""
    links: list[ClusterLink] = []
    """Typed links to identifiers outside the cluster: versions, parents, members."""
    records: dict[str, list[str]] = {}
    """The record ids each source contributed, keyed by source."""
    provenance: dict[str, FieldProvenance] = {}
    warnings: list[CardinalityWarning] = []
    """One entry per source that gave several records for this entity."""
    identity_conflicts: list[IdentityConflict] = []
    possible_duplicates: list[DuplicateCandidate] = []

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
        """Return the first identifier value of ``scheme``, if the entity has one."""
        return next((p.value for p in self.identifiers if p.scheme == scheme), None)

    def pids(self, scheme: str) -> list[str]:
        """Return every identifier value of ``scheme``."""
        return [p.value for p in self.identifiers if p.scheme == scheme]


def dump(value: Any) -> Any:
    """Return ``value`` as JSON-ready data, without empty defaults."""
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    if isinstance(value, list):
        return [dump(item) for item in value]
    if isinstance(value, PartialDate):
        return str(value)
    return value


__all__ = [
    "Affiliation",
    "Amount",
    "CardinalityWarning",
    "Canonical",
    "Claim",
    "ClusterLink",
    "ConflictLevel",
    "DuplicateCandidate",
    "EntityKind",
    "Facts",
    "FieldProvenance",
    "Funding",
    "IdentityConflict",
    "License",
    "Link",
    "LinkKind",
    "OrgRef",
    "PartialDate",
    "PersonRef",
    "Pid",
    "Strategy",
    "Topic",
    "VenueRef",
    "dump",
]
