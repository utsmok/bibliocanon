"""The person kind: what person records say, and the canonical person."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

from pydantic import BaseModel

from .model import (
    Affiliation,
    Canonical,
    EntityKind,
    Facts,
    FieldProvenance,
    OrgRef,
    Topic,
    dump,
)
from .rules import (
    FusionPolicy,
    Strategy,
    authority,
    compare_equal,
    compare_labels,
    compare_never,
    custom,
    topic_key,
    union,
    url_key,
)
from .vocab import text_key
from .work import WorkRef, work_ref_key

if TYPE_CHECKING:
    from .record import SourceRecord


def _facts(record: SourceRecord) -> PersonFacts:
    facts = record.facts
    if not isinstance(facts, PersonFacts):
        raise TypeError(f"{record.source} record {record.record_id} is not a person")
    return facts


def _sorted(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> list[SourceRecord]:
    return sorted(
        records, key=lambda record: policy.rank(EntityKind.PERSON, name, record.source)
    )


def _same_org(left: OrgRef, right: OrgRef) -> bool:
    """One organization: the same ROR id, or the same normalized name when a
    ROR id is missing on one side (an ORCID tie often names only the employer)."""
    if left.ror is not None and right.ror is not None:
        return left.ror == right.ror
    if left.name and right.name:
        return text_key(left.name) == text_key(right.name)
    return False


def _fill_org(target: OrgRef, source: OrgRef) -> OrgRef:
    """``target`` with the ROR id, country, or name ``source`` adds."""
    update: dict[str, str | None] = {}
    for field in ("ror", "country", "name"):
        if getattr(target, field) is None and getattr(source, field) is not None:
            update[field] = getattr(source, field)
    return target.model_copy(update=update) if update else target


def _same_tie(left: Affiliation, right: Affiliation) -> bool:
    """The same role over the same years: one statement said twice."""
    return (
        left.role == right.role and left.start == right.start and left.end == right.end
    )


def _one_tie(known: Affiliation, item: Affiliation, source: str) -> bool:
    """Whether ``item`` describes the tie ``known`` already carries.

    Ties from different sources merge when they name one organization and
    their relations do not disagree: a generic ``affiliation`` joins the
    ``employment`` or ``education`` it qualifies. Two statements of one
    source merge only when they are the same statement (same role and
    dates): ORCID tenures and roles at one organization stay separate
    entries, because they are career steps, not duplicates.
    """
    if known.relation != item.relation and "affiliation" not in (
        known.relation,
        item.relation,
    ):
        return False
    if not _same_org(known.org, item.org):
        return False
    if source in known.sources:
        return _same_tie(known, item)
    return True


def fuse_affiliations(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[Affiliation] | None, FieldProvenance | None]:
    """One tie per organization, relation, and tenure, with every source on it.

    Two entries are one when their organizations are one (the same ROR id,
    or the same normalized name when one entry carries no ROR id) and their
    relations are compatible. The specific relation (``employment``,
    ``education``) stays; a later source fills the role, dates, or ROR id
    the first left out, and never replaces a filled one. Entries of one
    source at one organization merge only when role and dates match, so
    distinct ORCID tenures and roles at one employer stay separate.
    """
    merged: list[Affiliation] = []
    values: dict[str, Any] = {}
    seen_values: dict[str, set[Any]] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, name):
        items = _facts(record).affiliations or []
        if not items:
            continue
        dumped = [dump(item) for item in items]
        if record.source in values:
            seen = seen_values[record.source]
            for item, item_dump in zip(items, dumped, strict=True):
                marker = (
                    item.org.ror or item.org.name,
                    item.relation,
                    item.role,
                    item.start,
                    item.end,
                )
                if marker in seen:
                    continue
                seen.add(marker)
                values[record.source].append(item_dump)
        else:
            values[record.source] = dumped
            seen_values[record.source] = {
                (
                    item.org.ror or item.org.name,
                    item.relation,
                    item.role,
                    item.start,
                    item.end,
                )
                for item in items
            }
        contributors.append(record.source)
        for item in items:
            match = next(
                (known for known in merged if _one_tie(known, item, record.source)),
                None,
            )
            if match is None:
                merged.append(
                    item.model_copy(update={"sources": [record.source]}, deep=True)
                )
                continue
            match.org = _fill_org(match.org, item.org)
            if match.role is None:
                match.role = item.role
            if match.start is None:
                match.start = item.start
            if match.end is None:
                match.end = item.end
            if match.relation == "affiliation" and item.relation != "affiliation":
                match.relation = item.relation
            if record.source not in match.sources:
                match.sources.append(record.source)
    if not merged:
        return None, None
    return merged, FieldProvenance(
        strategy=Strategy.UNION,
        chosen=list(dict.fromkeys(contributors)),
        values=values,
    )


class PersonMetrics(BaseModel):
    """Counts that differ by source definition and are never combined."""

    works_count: int | None = None
    cited_by_count: int | None = None
    h_index: int | None = None
    i10_index: int | None = None


class PersonCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    name: Annotated[str | None, authority(compare_labels)] = None
    """The display name, in "Given Family" order."""
    given: Annotated[str | None, authority(compare_labels)] = None
    family: Annotated[str | None, authority(compare_labels)] = None
    other_names: Annotated[list[str] | None, union(text_key)] = None
    """Name variants, transliterations, and earlier names."""
    affiliations: Annotated[
        list[Affiliation] | None, custom(Strategy.UNION, fuse_affiliations)
    ] = None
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
    topics: Annotated[list[Topic] | None, union(topic_key)] = None
    """Terms from controlled schemes: OpenAlex topics and their fields, or a
    source's own subject scheme."""
    works: Annotated[list[WorkRef] | None, union(work_ref_key)] = None
    """The person's works, as the ORCID works summary lists them: one entry
    per work, with its DOI or other identifier, title, year, and venue."""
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


__all__ = ["Person", "PersonCore", "PersonFacts", "PersonMetrics", "fuse_affiliations"]
