"""Fuse the records of one cluster into a :class:`~bibliocanon.model.Work`.

Every :class:`~bibliocanon.model.WorkCore` field has a strategy in
:class:`FusionPolicy`. ``authority`` takes the value of the best-ranked source
that has one, ``union`` merges every source's items, ``per_source`` keeps the
values apart, and ``any_true`` is true when any source says so. Every fused
field gets a :class:`~bibliocanon.model.FieldProvenance` entry with each
source's own value and a conflict level.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from .identity import Cluster, cluster
from .model import (
    ConflictLevel,
    FieldProvenance,
    Funding,
    License,
    OrgRef,
    PartialDate,
    PersonRef,
    SourceRecord,
    Strategy,
    VenueRef,
    Work,
    WorkCore,
    WorkFacts,
    WorkType,
)
from .vocab import award_key, text_key

DEFAULT_AUTHORITY: tuple[str, ...] = (
    "crossref",
    "datacite",
    "openalex",
    "openaire",
    "europepmc",
    "opencitations",
)
"""Source order for ``authority`` fields.

The DOI registration agency (Crossref or DataCite) comes first. OpenCitations
Meta comes last: the lab trial found wrong venues on 4 of 33 of its records.
"""

DEFAULT_ORCID_AUTHORITY: tuple[str, ...] = (
    "crossref",
    "datacite",
    "openaire",
    "europepmc",
    "openalex",
    "opencitations",
)
"""Source order for an author's ORCID, the ``orcid`` entry of :class:`FusionPolicy`.

Publishers deposit Crossref and DataCite ORCIDs. OpenAIRE ranks before
OpenAlex because, in the lab trial, OpenAlex's ORCID was never the one whose
ORCID record lists the work when the two disagreed (0 of 7), and OpenAIRE's
was in 4 of 7. A claim that OpenAIRE marks ``orcid_pending`` ranks after
every confirmed claim.
"""

STRATEGIES: dict[str, Strategy] = {
    "title": Strategy.AUTHORITY,
    "subtitle": Strategy.AUTHORITY,
    "type": Strategy.AUTHORITY,
    "issued": Strategy.AUTHORITY,
    "published_online": Strategy.AUTHORITY,
    "published_print": Strategy.AUTHORITY,
    "venue": Strategy.AUTHORITY,
    "volume": Strategy.AUTHORITY,
    "issue": Strategy.AUTHORITY,
    "pages": Strategy.AUTHORITY,
    "publisher": Strategy.AUTHORITY,
    "abstract": Strategy.AUTHORITY,
    "language": Strategy.AUTHORITY,
    "authors": Strategy.UNION,
    "licenses": Strategy.UNION,
    "funding": Strategy.UNION,
    "retracted": Strategy.ANY_TRUE,
}
"""The strategy of every fused field; ``source_type`` follows ``type``."""


@dataclass(frozen=True)
class FusionPolicy:
    """Source order per field; fields without an entry use :attr:`default`."""

    default: tuple[str, ...] = DEFAULT_AUTHORITY
    fields: dict[str, tuple[str, ...]] = field(
        default_factory=lambda: {"orcid": DEFAULT_ORCID_AUTHORITY}
    )

    def order(self, name: str) -> tuple[str, ...]:
        """Return the source order for field ``name``."""
        return self.fields.get(name, self.default)

    def rank(self, name: str, source: str) -> int:
        """Return the position of ``source`` for field ``name``; unknown sources rank last."""
        order = self.order(name)
        return order.index(source) if source in order else len(order)


def _sorted(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> list[SourceRecord]:
    return sorted(records, key=lambda record: policy.rank(name, record.source))


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    if isinstance(value, list):
        return [_dump(item) for item in value]
    if isinstance(value, PartialDate | WorkType):
        return str(value)
    return value


def _texts_agree(left: str, right: str) -> bool:
    a, b = text_key(left), text_key(right)
    return a == b or (bool(a) and bool(b) and (a.startswith(b) or b.startswith(a)))


def _compare_text(values: list[Any]) -> ConflictLevel:
    first = values[0]
    agree = all(_texts_agree(first, other) for other in values[1:])
    return ConflictLevel.NONE if agree else ConflictLevel.CONFLICT


def _compare_dates(values: list[PartialDate]) -> ConflictLevel:
    years = {value.year for value in values}
    if max(years) - min(years) > 1:
        return ConflictLevel.CONFLICT
    if len(years) > 1 or len({str(value) for value in values}) > 1:
        return ConflictLevel.MINOR
    return ConflictLevel.NONE


def _compare_labels(values: list[Any]) -> ConflictLevel:
    """Names that label an entity whose identity lies elsewhere: a mismatch is minor."""
    level = _compare_text(values)
    return ConflictLevel.MINOR if level is ConflictLevel.CONFLICT else level


def _compare_venues(values: list[VenueRef]) -> ConflictLevel:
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
    return _compare_labels(names) if len(names) > 1 else ConflictLevel.NONE


_VERSION_TYPES = frozenset({WorkType.ARTICLE, WorkType.PREPRINT, WorkType.REVIEW})


def _compare_types(values: list[WorkType]) -> ConflictLevel:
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


def _compare_pages(values: list[str]) -> ConflictLevel:
    firsts = {_first_page(value) for value in values}
    return ConflictLevel.NONE if len(firsts) == 1 else ConflictLevel.CONFLICT


def _compare_equal(values: list[Any]) -> ConflictLevel:
    keys = {str(value).strip().casefold() for value in values}
    return ConflictLevel.NONE if len(keys) == 1 else ConflictLevel.CONFLICT


def _compare_never(_values: list[Any]) -> ConflictLevel:
    return ConflictLevel.NONE


_COMPARATORS: dict[str, Callable[[list[Any]], ConflictLevel]] = {
    "title": _compare_text,
    "subtitle": _compare_text,
    "publisher": _compare_labels,
    "type": _compare_types,
    "issued": _compare_dates,
    "published_online": _compare_dates,
    "published_print": _compare_dates,
    "venue": _compare_venues,
    "volume": _compare_equal,
    "issue": _compare_equal,
    "pages": _compare_pages,
    "language": _compare_equal,
    "abstract": _compare_never,
}


def _authority(
    name: str, records: Sequence[SourceRecord], policy: FusionPolicy
) -> tuple[Any, SourceRecord | None, FieldProvenance | None]:
    candidates = [
        (record, getattr(record.facts, name))
        for record in _sorted(records, policy, name)
        if getattr(record.facts, name) is not None
    ]
    if not candidates:
        return None, None, None
    chosen_record, chosen = candidates[0]
    per_source: dict[str, Any] = {}
    for record, value in candidates:
        per_source.setdefault(record.source, value)
    values = {source: _dump(value) for source, value in per_source.items()}
    comparator = _COMPARATORS.get(name, _compare_equal)
    compared = list(per_source.values())
    conflict = comparator(compared) if len(compared) > 1 else ConflictLevel.NONE
    return (
        chosen,
        chosen_record,
        FieldProvenance(
            strategy=Strategy.AUTHORITY,
            chosen=[chosen_record.source],
            values=values,
            conflict=conflict,
        ),
    )


def _family_key(person: PersonRef) -> str:
    words = text_key(person.family or person.name).split()
    return words[-1] if words else ""


def _initial(person: PersonRef) -> str:
    given = text_key(person.given or "")
    return given[:1]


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

    Confirmed claims beat pending ones; among those, the ``orcid`` source
    order decides. Returns ``True`` when the claims name different ORCIDs.
    """
    if not claims:
        return False
    ranked = sorted(
        claims, key=lambda claim: (claim[2], policy.rank("orcid", claim[0]))
    )
    chosen = ranked[0][1]
    agreeing = [claim for claim in ranked if claim[1] == chosen]
    target.orcid = chosen
    target.orcid_pending = all(pending for _, _, pending in agreeing)
    target.orcid_sources = list(dict.fromkeys(source for source, _, _ in agreeing))
    return len({orcid for _, orcid, _ in claims}) > 1


def _fuse_authors(
    records: Sequence[SourceRecord], policy: FusionPolicy
) -> tuple[list[PersonRef] | None, FieldProvenance | None]:
    ordered = [
        record for record in _sorted(records, policy, "authors") if record.facts.authors
    ]
    if not ordered:
        return None, None
    base_record = ordered[0]
    base = [person.model_copy(deep=True) for person in base_record.facts.authors or []]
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
        authors = record.facts.authors or []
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


def _fuse_licenses(
    records: Sequence[SourceRecord], policy: FusionPolicy
) -> tuple[list[License] | None, FieldProvenance | None]:
    merged: dict[str, License] = {}
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, "licenses"):
        licenses = record.facts.licenses or []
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


def _fuse_funding(
    records: Sequence[SourceRecord], policy: FusionPolicy
) -> tuple[list[Funding] | None, FieldProvenance | None]:
    merged: list[Funding] = []
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, "funding"):
        items = record.facts.funding or []
        if not items:
            continue
        values.setdefault(record.source, [_dump(item) for item in items])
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


def _fuse_retracted(
    records: Sequence[SourceRecord],
) -> tuple[bool | None, FieldProvenance | None]:
    values = {
        record.source: record.facts.retracted
        for record in records
        if record.facts.retracted is not None
    }
    if not values:
        return None, None
    retracted = any(values.values())
    chosen = [source for source, value in values.items() if value == retracted]
    conflict = (
        ConflictLevel.CONFLICT if len(set(values.values())) > 1 else ConflictLevel.NONE
    )
    return retracted, FieldProvenance(
        strategy=Strategy.ANY_TRUE, chosen=chosen, values=values, conflict=conflict
    )


def fuse_cluster(group: Cluster, policy: FusionPolicy | None = None) -> Work:
    """Fuse the records of one cluster into a :class:`~bibliocanon.model.Work`."""
    policy = policy or FusionPolicy()
    records = group.records
    fused: dict[str, Any] = {}
    provenance: dict[str, FieldProvenance] = {}
    for name, strategy in STRATEGIES.items():
        if strategy is not Strategy.AUTHORITY:
            continue
        value, chosen_record, entry = _authority(name, records, policy)
        if entry is None or chosen_record is None:
            continue
        fused[name] = value
        provenance[name] = entry
        if name == "type":
            fused["source_type"] = chosen_record.facts.source_type
    special: dict[str, tuple[Any, FieldProvenance | None]] = {
        "authors": _fuse_authors(records, policy),
        "licenses": _fuse_licenses(records, policy),
        "funding": _fuse_funding(records, policy),
        "retracted": _fuse_retracted(records),
    }
    for name, (value, entry) in special.items():
        if entry is not None:
            fused[name] = value
            provenance[name] = entry
    metrics = {
        record.source: record.facts.metrics
        for record in records
        if record.facts.metrics is not None
    }
    record_ids: dict[str, list[str]] = {}
    for record in records:
        record_ids.setdefault(record.source, []).append(record.record_id)
    return Work(
        canonical_id=group.canonical_id,
        identifiers=group.identifiers,
        links=group.links,
        metrics=metrics,
        records=record_ids,
        provenance=provenance,
        **fused,
    )


def fuse(
    records: Iterable[SourceRecord], policy: FusionPolicy | None = None
) -> list[Work]:
    """Cluster ``records`` and fuse every cluster."""
    return [fuse_cluster(group, policy) for group in cluster(records)]


def _assert_fields_covered() -> None:
    handled = set(STRATEGIES) | {"source_type"}
    missing = set(WorkCore.model_fields) - handled
    extra = set(WorkFacts.model_fields) - set(WorkCore.model_fields) - {"metrics"}
    if missing or extra:
        raise RuntimeError(
            f"fusion strategies out of sync with the model: {missing | extra}"
        )


_assert_fields_covered()

__all__ = [
    "DEFAULT_AUTHORITY",
    "DEFAULT_ORCID_AUTHORITY",
    "STRATEGIES",
    "FusionPolicy",
    "fuse",
    "fuse_cluster",
]
