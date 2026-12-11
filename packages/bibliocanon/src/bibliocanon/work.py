"""The work kind: facts, the canonical work, and the merges a key cannot express."""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Sequence
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, computed_field

from .model import (
    Canonical,
    ConflictLevel,
    EntityKind,
    Facts,
    FieldProvenance,
    Funding,
    License,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    Strategy,
    Topic,
    VenueRef,
    dump,
)
from .rules import (
    ANY_TRUE,
    FusionPolicy,
    authority,
    compare_dates,
    compare_equal,
    compare_labels,
    compare_never,
    compare_text,
    custom,
    follows,
    org_key,
    topic_key,
    union,
    url_key,
)
from .vocab import award_key, text_key

if TYPE_CHECKING:
    from .record import SourceRecord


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


class OaStatus(StrEnum):
    """Open access status of a work, in the Unpaywall vocabulary plus diamond."""

    DIAMOND = "diamond"
    """Free to read in a journal that charges authors nothing."""
    GOLD = "gold"
    """Free to read in a fully open access journal."""
    HYBRID = "hybrid"
    """Free to read under an open license in a subscription journal."""
    BRONZE = "bronze"
    """Free to read at the publisher without an open license."""
    GREEN = "green"
    """Free to read only in a repository."""
    CLOSED = "closed"


class SourceMetrics(BaseModel):
    """Counts and statuses that differ by source definition and are never combined."""

    cited_by_count: int | None = None
    references_count: int | None = None
    oa_status: str | None = None
    """The source's own open access label, before mapping to :class:`OaStatus`."""
    access_right: str | None = None
    """The source's access label for the work, such as OpenAIRE's ``embargo``."""
    fwci: float | None = None
    """Field-weighted citation impact, when the source computes it."""
    citation_percentile: float | None = None
    """The work's citation percentile among works of its field and year, 0 to 1."""
    cited_by_count_by_year: dict[int, int] | None = None
    """Citations received per year, as the source counts them."""


def compare_venues(values: list[VenueRef]) -> ConflictLevel:
    """Disjoint ISSNs are a conflict; different names without ISSNs are minor.

    OpenAlex names the venue of many Springer chapters "Springer eBooks"
    where Crossref gives the book title, so names alone cannot convict.
    """
    with_issns = [set(venue.issns) for venue in values if venue.issns]
    if len(with_issns) > 1:
        first = with_issns[0]
        if any(not first & other for other in with_issns[1:]):
            return ConflictLevel.CONFLICT
        return ConflictLevel.NONE
    names = [venue.name for venue in values if venue.name]
    return compare_labels(names) if len(names) > 1 else ConflictLevel.NONE


_VERSION_TYPES = frozenset({WorkType.ARTICLE, WorkType.PREPRINT, WorkType.REVIEW})


def compare_work_types(values: list[WorkType]) -> ConflictLevel:
    """Article, review, and preprint disagreements are minor.

    Crossref files reviews as ``journal-article``, and OpenAIRE types a
    product that folds a preprint and its version of record by one instance.
    """
    kinds = set(values)
    if len(kinds) == 1:
        return ConflictLevel.NONE
    if WorkType.OTHER in kinds or kinds <= _VERSION_TYPES:
        return ConflictLevel.MINOR
    return ConflictLevel.CONFLICT


def _first_page(pages: str) -> str:
    """The first page without an article-number prefix (``e1806590`` is ``1806590``)."""
    first = pages.replace("\u2013", "-").split("-")[0].strip().lower()
    return first.lstrip("e") if first[1:].isdigit() else first


def compare_pages(values: list[str]) -> ConflictLevel:
    """Pages agree when their first pages agree."""
    firsts = {_first_page(value) for value in values}
    return ConflictLevel.NONE if len(firsts) == 1 else ConflictLevel.CONFLICT


def _facts(record: SourceRecord) -> WorkFacts:
    facts = record.facts
    if not isinstance(facts, WorkFacts):
        raise TypeError(f"{record.source} record {record.record_id} is not a work")
    return facts


def _sorted(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> list[SourceRecord]:
    return sorted(
        records, key=lambda record: policy.rank(EntityKind.WORK, name, record.source)
    )


def _family_key(person: PersonRef) -> str:
    words = text_key(person.family or person.name).split()
    return words[-1] if words else ""


def _initial(person: PersonRef) -> str:
    return text_key(person.given or "")[:1]


def _match_author(
    base: list[PersonRef], person: PersonRef, position: int, used: set[int]
) -> int | None:
    family = _family_key(person)
    if not family:
        return None
    initial = _initial(person)
    candidates = [
        index
        for index, other in enumerate(base)
        if index not in used
        and _family_key(other) == family
        and (not initial or not _initial(other) or _initial(other) == initial)
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda index: abs(index - position))


def _merge_affiliations(target: list[OrgRef], extra: Iterable[OrgRef]) -> list[OrgRef]:
    merged = list(target)
    for org in extra:
        duplicate = any(
            (org.ror is not None and org.ror == known.ror)
            or (
                org.name is not None
                and known.name is not None
                and text_key(org.name) == text_key(known.name)
            )
            for known in merged
        )
        if not duplicate:
            merged.append(org)
    return merged


def _resolve_orcid(
    target: PersonRef, claims: list[tuple[str, str, bool]], policy: FusionPolicy
) -> bool:
    """Set the ORCID of ``target`` from ``(source, orcid, pending)`` claims.

    Confirmed claims beat pending ones; among those, the ``work.author_orcid``
    source order decides. Returns ``True`` when the claims name different ORCIDs.
    """
    if not claims:
        return False
    ranked = sorted(
        claims,
        key=lambda claim: (
            claim[2],
            policy.rank(EntityKind.WORK, "author_orcid", claim[0]),
        ),
    )
    chosen = ranked[0][1]
    agreeing = [claim for claim in ranked if claim[1] == chosen]
    target.orcid = chosen
    target.orcid_pending = all(pending for _, _, pending in agreeing)
    target.orcid_sources = list(dict.fromkeys(source for source, _, _ in agreeing))
    return len({orcid for _, orcid, _ in claims}) > 1


def fuse_authors(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[PersonRef] | None, FieldProvenance | None]:
    """Authors of the best source, with ORCIDs and affiliations from the others.

    Authors of other sources match by family name and initial, nearest
    position first; position alone never matches.
    """
    ordered = [
        record for record in _sorted(records, policy, name) if _facts(record).authors
    ]
    if not ordered:
        return None, None
    base_record = ordered[0]
    base = [
        person.model_copy(deep=True) for person in _facts(base_record).authors or []
    ]
    claims: list[list[tuple[str, str, bool]]] = [
        [(base_record.source, person.orcid, person.orcid_pending)]
        if person.orcid
        else []
        for person in base
    ]
    conflict = ConflictLevel.NONE
    values: dict[str, Any] = {}
    contributors = [base_record.source]
    for record in ordered:
        authors = _facts(record).authors or []
        values.setdefault(
            record.source, [person.orcid or person.name for person in authors]
        )
        if record is base_record:
            continue
        if len(authors) != len(base) and conflict is ConflictLevel.NONE:
            conflict = ConflictLevel.MINOR
        used: set[int] = set()
        for position, person in enumerate(authors):
            index = _match_author(base, person, position, used)
            if index is None:
                continue
            used.add(index)
            if person.orcid is not None:
                claims[index].append(
                    (record.source, person.orcid, person.orcid_pending)
                )
            base[index].affiliations = _merge_affiliations(
                base[index].affiliations, person.affiliations
            )
            if record.source not in contributors:
                contributors.append(record.source)
    for target, author_claims in zip(base, claims, strict=True):
        if _resolve_orcid(target, author_claims, policy):
            conflict = ConflictLevel.CONFLICT
    return base, FieldProvenance(
        strategy=Strategy.UNION, chosen=contributors, values=values, conflict=conflict
    )


def fuse_licenses(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[License] | None, FieldProvenance | None]:
    """One license per family; a versioned SPDX id beats an unversioned one."""
    merged: dict[str, License] = {}
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, name):
        licenses = _facts(record).licenses or []
        if not licenses:
            continue
        values.setdefault(record.source, [license.raw for license in licenses])
        contributors.append(record.source)
        for license in licenses:
            known = merged.get(license.key)
            if known is None or (known.spdx is None and license.spdx is not None):
                merged[license.key] = license
    if not merged:
        return None, None
    return list(merged.values()), FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


def _funder_keys(funding: Funding) -> set[str]:
    keys = {str(pid) for pid in funding.funder_ids}
    if funding.funder_name:
        keys.add(f"name:{text_key(funding.funder_name)}")
    return keys


def _same_funder(left: Funding, right: Funding) -> bool:
    left_keys, right_keys = _funder_keys(left), _funder_keys(right)
    return not left_keys or not right_keys or bool(left_keys & right_keys)


def fuse_funding(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[Funding] | None, FieldProvenance | None]:
    """Match funding on the award code first and the funder second.

    OpenAlex attaches one award to every funder of a work, so a funder match
    alone would join unrelated grants.
    """
    merged: list[Funding] = []
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, name):
        items = _facts(record).funding or []
        if not items:
            continue
        values.setdefault(record.source, [dump(item) for item in items])
        contributors.append(record.source)
        for item in items:
            key = award_key(item.award)
            match = next(
                (
                    known
                    for known in merged
                    if award_key(known.award) == key and _same_funder(known, item)
                ),
                None,
            )
            if match is None:
                merged.append(
                    item.model_copy(update={"sources": [record.source]}, deep=True)
                )
                continue
            if match.funder_name is None:
                match.funder_name = item.funder_name
            for pid in item.funder_ids:
                if pid not in match.funder_ids:
                    match.funder_ids.append(pid)
            if record.source not in match.sources:
                match.sources.append(record.source)
    if not merged:
        return None, None
    return merged, FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


class LocationKind(StrEnum):
    """Who serves a location."""

    PUBLISHER = "publisher"
    """The publisher's own site or platform."""
    REPOSITORY = "repository"
    """An institutional or subject repository."""
    PREPRINT = "preprint"
    """A preprint server."""
    AGGREGATOR = "aggregator"
    """A service that indexes or mirrors full texts, such as Europe PMC or CORE."""
    OTHER = "other"


class Location(BaseModel):
    """One place that serves the work: a landing page or a full text.

    Fusion merges locations with the same URL: the best-ranked source's
    values stay, later sources fill the fields it left empty, and
    :attr:`sources` lists every source that names the URL.
    """

    url: str
    pdf: bool = False
    """Whether ``url`` serves the full text rather than a landing page."""
    kind: LocationKind | None = None
    host: str | None = None
    """The journal, repository, or server that serves the URL, by name."""
    host_id: Pid | None = None
    """The host's identifier: ``issnl``, ``issn``, ``opendoar``, ``openalex``, or ``re3data``."""
    host_org: OrgRef | None = None
    """The organization that runs the host, such as the publisher or the university."""
    version: str | None = None
    """``submitted``, ``accepted``, or ``published``, when the source says."""
    license: License | None = None
    is_oa: bool | None = None
    """Whether the URL is free to read."""
    primary: bool | None = None
    """Whether the source names this as the work's primary location (the version of record)."""
    best_oa: bool | None = None
    """Whether the source names this as the best free-to-read location."""
    sources: list[str] = []
    """Sources that name this URL; filled by fusion."""


def location_key(location: Location) -> str:
    """Locations are one when their URLs are, ignoring scheme and ``www.``."""
    return url_key(location.url)


class WorkRef(BaseModel):
    """Another work, as a reference list or a citation list names it."""

    doi: str | None = None
    ids: list[Pid] = []
    """Identifiers other than the DOI: ``openalex``, ``pmid``, ``omid``, ``arxiv``."""
    title: str | None = None
    year: int | None = None
    venue: str | None = None
    first_author: str | None = None
    raw: str | None = None
    """The unstructured citation text, when the source gives only that."""
    sources: list[str] = []
    """Sources that list this work; filled by fusion."""


def work_ref_key(ref: WorkRef) -> Hashable:
    """References are one when their DOIs are, else their first identifiers, else their texts."""
    if ref.doi:
        return ("doi", ref.doi)
    if ref.ids:
        return ("pid", str(ref.ids[0]))
    return ("text", text_key(ref.title or ref.raw or ""))


class InstitutionSummary(BaseModel):
    """One organization the authors of a work are affiliated with."""

    org: OrgRef
    authors: list[int]
    """Positions, from zero, of the authors affiliated with :attr:`org`."""


class WorkCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    title: Annotated[str | None, authority(compare_text)] = None
    subtitle: Annotated[str | None, authority(compare_text)] = None
    type: Annotated[WorkType | None, authority(compare_work_types)] = None
    source_type: Annotated[str | None, follows("type")] = None
    """The source's own type label, before mapping to :class:`WorkType`."""
    issued: Annotated[PartialDate | None, authority(compare_dates)] = None
    published_online: Annotated[PartialDate | None, authority(compare_dates)] = None
    published_print: Annotated[PartialDate | None, authority(compare_dates)] = None
    venue: Annotated[VenueRef | None, authority(compare_venues)] = None
    volume: Annotated[str | None, authority(compare_equal)] = None
    issue: Annotated[str | None, authority(compare_equal)] = None
    pages: Annotated[str | None, authority(compare_pages)] = None
    publisher: Annotated[str | None, authority(compare_labels)] = None
    abstract: Annotated[str | None, authority(compare_never)] = None
    language: Annotated[str | None, authority(compare_equal)] = None
    """ISO 639-1 code (``en``) when the source gives one that maps."""
    authors: Annotated[list[PersonRef] | None, custom(Strategy.UNION, fuse_authors)] = (
        None
    )
    licenses: Annotated[list[License] | None, custom(Strategy.UNION, fuse_licenses)] = (
        None
    )
    funding: Annotated[list[Funding] | None, custom(Strategy.UNION, fuse_funding)] = (
        None
    )
    keywords: Annotated[list[str] | None, union(text_key)] = None
    """Free keywords, as each source writes them."""
    topics: Annotated[list[Topic] | None, union(topic_key)] = None
    """Terms from controlled schemes: OpenAlex topics, MeSH headings, SDGs, fields of science."""
    locations: Annotated[list[Location] | None, union(location_key)] = None
    is_oa: Annotated[bool | None, ANY_TRUE] = None
    """Whether any source finds the work free to read."""
    oa_status: Annotated[OaStatus | None, authority(compare_equal)] = None
    references: Annotated[list[WorkRef] | None, union(work_ref_key)] = None
    """The works this work cites."""
    cited_by: Annotated[list[WorkRef] | None, union(work_ref_key)] = None
    """The works that cite this work, from sources that list citations."""
    retracted: Annotated[bool | None, ANY_TRUE] = None
    retraction_notice: Annotated[str | None, authority(compare_equal)] = None
    """The DOI of the retraction notice."""

    @property
    def year(self) -> int | None:
        """The year of :attr:`issued`, else of the online date."""
        date = self.issued or self.published_online
        return date.year if date is not None else None


class WorkFacts(WorkCore, Facts):
    """What one source record says about a work."""

    KIND: ClassVar[EntityKind] = EntityKind.WORK
    kind: Literal[EntityKind.WORK] = EntityKind.WORK
    metrics: SourceMetrics | None = None


class Work(WorkCore, Canonical):
    """A canonical work fused from one or more source records."""

    KIND: ClassVar[EntityKind] = EntityKind.WORK
    SCHEMES: ClassVar[tuple[str, ...]] = (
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
        "oai",
    )
    UNIQUE: ClassVar[frozenset[str]] = frozenset({"pmid"})
    kind: Literal[EntityKind.WORK] = EntityKind.WORK
    metrics: dict[str, SourceMetrics] = {}
    """Per-source counts and statuses, keyed by source."""

    @computed_field
    @property
    def institutions(self) -> list[InstitutionSummary]:
        """Every organization in the authors' affiliations, with the authors it holds."""
        found: dict[Hashable, InstitutionSummary] = {}
        for position, author in enumerate(self.authors or []):
            for org in author.affiliations:
                summary = found.setdefault(
                    org_key(org), InstitutionSummary(org=org, authors=[])
                )
                if summary.org.ror is None and org.ror is not None:
                    summary.org = org
                if position not in summary.authors:
                    summary.authors.append(position)
        return list(found.values())


__all__ = [
    "InstitutionSummary",
    "Location",
    "LocationKind",
    "OaStatus",
    "SourceMetrics",
    "Work",
    "WorkCore",
    "WorkFacts",
    "WorkType",
    "compare_pages",
    "compare_venues",
    "compare_work_types",
    "fuse_authors",
    "location_key",
    "work_ref_key",
    "WorkRef",
    "fuse_funding",
    "fuse_licenses",
]
