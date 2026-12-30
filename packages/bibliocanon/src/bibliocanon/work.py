"""The work kind: facts, the canonical work, and the merges a key cannot express."""

from __future__ import annotations

import bisect
from collections.abc import Hashable, Iterable, Sequence
from enum import StrEnum
from itertools import combinations
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, computed_field

from .article_kind import ArticleKind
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
from .project import award_code, funder_code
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
    with_issns = [
        issns
        for venue in values
        if (issns := {*venue.issns, *([venue.issn_l] if venue.issn_l else [])})
    ]
    if len(with_issns) > 1:
        if any(not left & right for left, right in combinations(with_issns, 2)):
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


#: Common CJK surnames (ut-metadata's ``normalize.CJK_SURNAMES`` plus the
#: other top-25 Pinyin surnames). Millions of people share one, so surname
#: plus initial does not identify an author.
_CJK_SURNAMES = frozenset(
    {
        "bao",
        "bu",
        "cao",
        "chan",
        "chang",
        "chen",
        "cheng",
        "chu",
        "deng",
        "dong",
        "feng",
        "fu",
        "gao",
        "gu",
        "guo",
        "han",
        "hao",
        "he",
        "hou",
        "hu",
        "hua",
        "huang",
        "jia",
        "jiang",
        "jie",
        "jin",
        "jing",
        "lei",
        "li",
        "liang",
        "lin",
        "liu",
        "lu",
        "luo",
        "ma",
        "mao",
        "ni",
        "pan",
        "peng",
        "qi",
        "qian",
        "qin",
        "qiu",
        "ren",
        "shen",
        "shi",
        "song",
        "su",
        "sun",
        "tang",
        "tian",
        "wan",
        "wang",
        "wei",
        "wen",
        "wu",
        "xiang",
        "xiao",
        "xie",
        "xin",
        "xu",
        "yan",
        "yang",
        "yao",
        "ye",
        "yi",
        "yin",
        "ying",
        "yu",
        "yuan",
        "zeng",
        "zha",
        "zhan",
        "zhang",
        "zhao",
        "zheng",
        "zhi",
        "zhong",
        "zhou",
        "zhu",
        "zhuang",
        "zou",
    }
)


def _given_agrees(person: PersonRef, other: PersonRef, *, common_family: bool) -> bool:
    """Whether the given names support a match.

    Under a common CJK surname the given names decide: they must be present
    on both sides and equal, because surname and initial match strangers.
    """
    mine, theirs = text_key(person.given or ""), text_key(other.given or "")
    if common_family:
        return bool(mine and theirs) and mine == theirs
    return not mine or not theirs or mine[:1] == theirs[:1]


def _match_author(
    base: list[PersonRef], person: PersonRef, position: int, used: set[int]
) -> int | None:
    family = _family_key(person)
    if not family:
        return None
    common_family = family in _CJK_SURNAMES
    candidates = [
        index
        for index, other in enumerate(base)
        if index not in used
        and _family_key(other) == family
        and _given_agrees(person, other, common_family=common_family)
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda index: abs(index - position))


class _AuthorIndex:
    """Per-call lookup index over the base author list for ``fuse_authors``."""

    __slots__ = ("_by_family", "_by_family_initial", "_cjk")

    def __init__(self, base: Sequence[PersonRef]) -> None:
        cjk: dict[tuple[str, str], list[int]] = {}
        by_family: dict[str, list[int]] = {}
        by_family_initial: dict[tuple[str, str], list[int]] = {}
        for index, other in enumerate(base):
            family = _family_key(other)
            if not family:
                continue
            given = text_key(other.given) if other.given else ""
            if family in _CJK_SURNAMES:
                if given:
                    cjk.setdefault((family, given), []).append(index)
            else:
                by_family.setdefault(family, []).append(index)
                by_family_initial.setdefault((family, given[:1]), []).append(index)
        self._cjk = cjk
        self._by_family = by_family
        self._by_family_initial = by_family_initial

    @staticmethod
    def _nearest_unused(
        bucket: list[int] | None, position: int, used: set[int]
    ) -> tuple[int, int] | None:
        if not bucket:
            return None
        pos = bisect.bisect_left(bucket, position)
        best: tuple[int, int] | None = None
        left = pos - 1
        while left >= 0 and bucket[left] in used:
            left -= 1
        if left >= 0:
            idx = bucket[left]
            best = (position - idx, idx)
        right = pos
        size = len(bucket)
        while right < size and bucket[right] in used:
            right += 1
        if right < size:
            idx = bucket[right]
            candidate = (idx - position, idx)
            if best is None or candidate < best:
                best = candidate
        return best

    def match(self, person: PersonRef, position: int, used: set[int]) -> int | None:
        family = _family_key(person)
        if not family:
            return None
        mine = text_key(person.given) if person.given else ""
        if family in _CJK_SURNAMES:
            if not mine:
                return None
            best = self._nearest_unused(self._cjk.get((family, mine)), position, used)
            return best[1] if best is not None else None
        if not mine:
            best = self._nearest_unused(self._by_family.get(family), position, used)
            return best[1] if best is not None else None
        best = self._nearest_unused(
            self._by_family_initial.get((family, mine[:1])), position, used
        )
        fallback = self._nearest_unused(
            self._by_family_initial.get((family, "")), position, used
        )
        if fallback is not None and (best is None or fallback < best):
            best = fallback
        return best[1] if best is not None else None


def _same_org_ref(left: OrgRef, right: OrgRef) -> bool:
    """Whether two references plausibly name one organization."""
    return (left.ror is not None and left.ror == right.ror) or (
        left.name is not None
        and right.name is not None
        and text_key(left.name) == text_key(right.name)
    )


def _org_merge(known: OrgRef, org: OrgRef) -> OrgRef:
    """``known`` with the fields ``org`` adds (a later source's ROR id, country)."""
    return OrgRef(
        name=known.name or org.name,
        ror=known.ror or org.ror,
        country=known.country or org.country,
    )


def _merge_affiliations(target: list[OrgRef], extra: Iterable[OrgRef]) -> list[OrgRef]:
    merged = list(target)
    for org in extra:
        for index, known in enumerate(merged):
            if _same_org_ref(org, known):
                merged[index] = _org_merge(known, org)
                break
        else:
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
    dissent: list[str] = []
    values: dict[str, Any] = {}
    contributors = [base_record.source]
    author_index = _AuthorIndex(base) if len(ordered) > 1 else None
    for record in ordered:
        authors = _facts(record).authors or []
        values.setdefault(
            record.source, [person.orcid or person.name for person in authors]
        )
        if record is base_record:
            continue
        if len(authors) != len(base):
            if conflict is ConflictLevel.NONE:
                conflict = ConflictLevel.MINOR
            if record.source not in dissent:
                dissent.append(record.source)
        used: set[int] = set()
        assert author_index is not None
        for position, person in enumerate(authors):
            index = author_index.match(person, position, used)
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
            if person.corresponding:
                # A source that says nothing leaves the flag as it is.
                base[index].corresponding = True
            if record.source not in contributors:
                contributors.append(record.source)
    for target, author_claims in zip(base, claims, strict=True):
        if _resolve_orcid(target, author_claims, policy):
            conflict = ConflictLevel.CONFLICT
            chosen = target.orcid
            dissent.extend(
                source for source, orcid, _ in author_claims if orcid != chosen
            )
    return base, FieldProvenance(
        strategy=Strategy.UNION,
        chosen=contributors,
        values=values,
        conflict=conflict,
        dissent=list(dict.fromkeys(dissent)),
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


def _funder_codes(funding: Funding) -> set[str]:
    """The Funder Registry codes of the funder ids (else the name), bridging id schemes.

    Crossref names a funder by its FundRef DOI and OpenAlex by its ROR id;
    :func:`~bibliocanon.project.funder_code` maps both to one code.
    """
    codes: set[str] = set()
    for pid in funding.funder_ids:
        if pid.scheme == "ror":
            code = funder_code(ror=pid.value)
        elif pid.scheme == "doi" and pid.is_fundref:
            code = funder_code(fundref=pid.value)
        else:
            continue
        if code is not None:
            codes.add(code)
    if not codes and funding.funder_name:
        code = funder_code(name=funding.funder_name)
        if code is not None:
            codes.add(code)
    return codes


def _award_keys(funding: Funding) -> set[str | None]:
    if funding.award is None:
        return {None}
    keys: set[str | None] = set()
    for code in _funder_codes(funding):
        normalized = award_code(code, funding.award)
        if normalized is not None:
            keys.add(normalized.casefold())
    if not keys:
        keys.add(award_key(funding.award))
    return keys


def _same_funder(left: Funding, right: Funding) -> bool:
    left_keys, right_keys = _funder_keys(left), _funder_keys(right)
    if not left_keys or not right_keys:
        return True
    return bool(left_keys & right_keys) or bool(
        _funder_codes(left) & _funder_codes(right)
    )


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
            item_keys = _award_keys(item)
            match = next(
                (
                    known
                    for known in merged
                    if _award_keys(known) & item_keys and _same_funder(known, item)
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


def fuse_oa_status(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[OaStatus | None, FieldProvenance | None]:
    """The open access status of the best-ranked source, with one promotion.

    A work whose sources say ``closed`` while a repository serves a free
    copy is green: the status describes where the work is readable, and the
    repository copy makes it readable.
    """
    ordered = [
        (record, status)
        for record in _sorted(records, policy, name)
        if (status := _facts(record).oa_status) is not None
    ]
    if not ordered:
        return None, None
    chosen_record, chosen = ordered[0]
    per_source: dict[str, OaStatus] = {}
    for record, status in ordered:
        per_source.setdefault(record.source, status)
    if chosen is OaStatus.CLOSED and any(
        location.kind is LocationKind.REPOSITORY
        and (location.is_oa is True or location.pdf)
        for record in records
        for location in _facts(record).locations or []
    ):
        chosen = OaStatus.GREEN
    compared = list(per_source.values())
    conflict = compare_equal(compared)
    dissent: list[str] = []
    if conflict is not ConflictLevel.NONE:
        dissent = [
            source
            for source, status in per_source.items()
            if source != chosen_record.source
            and compare_equal([chosen, status]) is not ConflictLevel.NONE
        ]
    return chosen, FieldProvenance(
        strategy=Strategy.AUTHORITY,
        chosen=[chosen_record.source],
        values={source: dump(status) for source, status in per_source.items()},
        conflict=conflict,
        dissent=dissent,
    )


def fuse_locations(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[Location] | None, FieldProvenance | None]:
    """Locations are one URL each: the best-ranked source's values stay, and
    each later source fills the fields the first left empty. A ``pdf`` flag
    the first source does not claim is upgraded when a later source serves
    the full text on the same URL."""
    merged: dict[str, Location] = {}
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, name):
        items = _facts(record).locations or []
        if not items:
            continue
        values.setdefault(record.source, [dump(item) for item in items])
        added = False
        for item in items:
            key = location_key(item)
            known = merged.get(key)
            if known is None:
                merged[key] = item.model_copy(update={"sources": [record.source]})
                added = True
                continue
            update: dict[str, Any] = {}
            for field in Location.model_fields:
                if field == "sources":
                    continue
                current, other = getattr(known, field), getattr(item, field)
                if field == "pdf":
                    if not current and other:
                        update[field] = True
                elif (current is None or current == []) and other not in (None, []):
                    update[field] = other
            sources = known.sources
            if record.source not in sources:
                sources = [*sources, record.source]
                update["sources"] = sources
            merged[key] = known.model_copy(update=update) if update else known
        if added or record.source not in contributors:
            contributors.append(record.source)
    if not merged:
        return None, None
    return list(merged.values()), FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


def fuse_references(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[WorkRef] | None, FieldProvenance | None]:
    """References are one DOI (else first identifier, else text) each, with
    one exception: a source that gives only OpenAlex work ids, as OpenAlex's
    own ``referenced_works`` does, is dropped when a DOI-bearing source lists
    references too. The W ids name the same cited works and can never be
    matched to their DOIs, so keeping them would double every reference."""
    merged: dict[Hashable, WorkRef] = {}
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, name):
        items = _facts(record).references or []
        if not items:
            continue
        values.setdefault(record.source, [dump(item) for item in items])
        added = False
        for item in items:
            key = work_ref_key(item)
            if key not in merged:
                merged[key] = item.model_copy(update={"sources": [record.source]})
                added = True
        if added or record.source not in contributors:
            contributors.append(record.source)
    if not merged:
        return None, None
    if any(ref.doi for ref in merged.values()):
        merged = {
            key: ref
            for key, ref in merged.items()
            if ref.doi or not any(pid.scheme == "openalex" for pid in ref.ids)
        }
    return list(merged.values()), FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


_MINOR_KINDS = frozenset({ArticleKind.LETTER, ArticleKind.COMMENT})


def _compare_kinds(values: list[ArticleKind]) -> ConflictLevel:
    """Two declared kinds that differ conflict, except a letter against a comment.

    PubMed files a letter to the editor with ``Comment``, so the two names
    often describe one text.
    """
    kinds = set(values)
    if len(kinds) == 1:
        return ConflictLevel.NONE
    return ConflictLevel.MINOR if kinds <= _MINOR_KINDS else ConflictLevel.CONFLICT


def fuse_article_kind(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[ArticleKind | None, FieldProvenance | None]:
    """The kind of the best-ranked source that states it; a declared kind beats an inferred one.

    An inferred kind (``article_kind_approximate``) never counts as dissent:
    a generic ``article`` type does not contradict a ``review``.
    """
    ordered: list[tuple[SourceRecord, ArticleKind, bool]] = []
    for record in _sorted(records, policy, name):
        facts = _facts(record)
        if facts.article_kind is not None:
            ordered.append(
                (record, facts.article_kind, bool(facts.article_kind_approximate))
            )
    if not ordered:
        return None, None
    values: dict[str, Any] = {}
    declared: dict[str, tuple[SourceRecord, ArticleKind]] = {}
    for record, kind, approximate in ordered:
        values.setdefault(record.source, dump(kind))
        if not approximate:
            declared.setdefault(record.source, (record, kind))
    if declared:
        chosen_record, chosen = next(iter(declared.values()))
    else:
        chosen_record, chosen = ordered[0][:2]
    compared = [kind for _, kind in declared.values()]
    conflict = _compare_kinds(compared) if len(compared) > 1 else ConflictLevel.NONE
    dissent = [
        source
        for source, (_, kind) in declared.items()
        if source != chosen_record.source
        and _compare_kinds([chosen, kind]) is not ConflictLevel.NONE
    ]
    return chosen, FieldProvenance(
        strategy=Strategy.AUTHORITY,
        chosen=[chosen_record.source],
        values=values,
        conflict=conflict,
        dissent=dissent,
    )


class WorkCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    title: Annotated[str | None, authority(compare_text)] = None
    subtitle: Annotated[str | None, authority(compare_text)] = None
    type: Annotated[WorkType | None, authority(compare_work_types)] = None
    source_type: Annotated[str | None, follows("type")] = None
    """The source's own type label, before mapping to :class:`WorkType`."""
    article_kind: Annotated[
        ArticleKind | None, custom(Strategy.AUTHORITY, fuse_article_kind)
    ] = None
    """The role of the work, such as research, review, or correction."""
    article_kind_approximate: Annotated[bool | None, follows("article_kind")] = None
    """Whether the chosen source only implied the kind from a generic type."""
    is_paratext: Annotated[bool | None, ANY_TRUE] = None
    """Whether a source files the work as paratext, such as a cover or a contents page."""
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
    locations: Annotated[
        list[Location] | None, custom(Strategy.UNION, fuse_locations)
    ] = None
    is_oa: Annotated[bool | None, ANY_TRUE] = None
    """Whether any source finds the work free to read."""
    oa_status: Annotated[
        OaStatus | None, custom(Strategy.AUTHORITY, fuse_oa_status)
    ] = None
    references: Annotated[
        list[WorkRef] | None, custom(Strategy.UNION, fuse_references)
    ] = None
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
    UNIQUE: ClassVar[frozenset[str]] = frozenset({"doi", "pmid"})
    """A DOI or PMID names one work, so records carrying different values of
    either stay in separate clusters (OpenCitations Meta rows fold a preprint
    and a republication into one row; those DOIs come over as links)."""
    kind: Literal[EntityKind.WORK] = EntityKind.WORK
    metrics: dict[str, SourceMetrics] = {}
    """Per-source counts and statuses, keyed by source."""

    @computed_field
    @property
    def institutions(self) -> list[InstitutionSummary]:
        """Every organization in the authors' affiliations, with the authors it holds.

        A ROR id decides, and a name-only twin of a ROR-bearing organization
        joins it, with its own fields filling the gaps."""
        summaries: list[InstitutionSummary] = []
        for position, author in enumerate(self.authors or []):
            for org in author.affiliations:
                found = None
                for summary in summaries:
                    if _same_org_ref(org, summary.org):
                        found = summary
                        break
                if found is None:
                    summaries.append(InstitutionSummary(org=org, authors=[position]))
                    continue
                found.org = _org_merge(found.org, org)
                if position not in found.authors:
                    found.authors.append(position)
        return summaries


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
    "fuse_article_kind",
    "fuse_authors",
    "location_key",
    "work_ref_key",
    "WorkRef",
    "fuse_funding",
    "fuse_licenses",
    "fuse_locations",
    "fuse_oa_status",
    "fuse_references",
]
