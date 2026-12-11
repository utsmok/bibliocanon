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


def fuse_affiliations(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[Affiliation] | None, FieldProvenance | None]:
    """One tie per organization and relation, with every source on the entry.

    Two entries are one when their relations match and their organizations
    are one: the same ROR id, or (when one entry carries no ROR id, as ORCID
    ties with only a Ringgold key often do) the same name. The first entry's
    role and dates stay; a later entry fills what the first left out, and a
    ROR id replaces a name-only organization reference.
    """
    merged: list[Affiliation] = []
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, name):
        items = _facts(record).affiliations or []
        if not items:
            continue
        values.setdefault(record.source, [dump(item) for item in items])
        contributors.append(record.source)
        for item in items:
            match = next(
                (
                    known
                    for known in merged
                    if known.relation == item.relation
                    and _same_org(known.org, item.org)
                ),
                None,
            )
            if match is None:
                merged.append(
                    item.model_copy(update={"sources": [record.source]}, deep=True)
                )
                continue
            if match.role is None:
                match.role = item.role
            if match.start is None:
                match.start = item.start
            if match.end is None:
                match.end = item.end
            if item.org.ror is not None and match.org.ror is None:
                match.org = item.org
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
