"""Group source records into clusters that name the same entity.

Only ``same`` links join records, and only records of one kind. ``version``,
``part``, ``supplement``, and ``related`` links become links between clusters,
because aggregators fold distinct works and whole version families into one
record.

Each kind names the schemes that have one value per entity
(:attr:`~bibliocanon.model.Canonical.UNIQUE`: ORCID for persons, ROR for
organizations, ISSN-L for venues). Clustering never joins two values of such
a scheme: a record that would join them stays with the cluster of its own
value, and every cluster involved reports an
:class:`~bibliocanon.model.IdentityConflict`. A wrong split is easier to see
and fix than a wrong merge.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import combinations

from pydantic import BaseModel

from .model import (
    ClusterLink,
    DuplicateCandidate,
    EntityKind,
    IdentityConflict,
    LinkKind,
    Pid,
)
from .record import KINDS, SourceRecord
from .vocab import text_key


@dataclass
class Cluster:
    """Source records that name the same entity."""

    kind: EntityKind
    records: list[SourceRecord]
    identifiers: list[Pid]
    canonical_id: str
    links: list[ClusterLink] = field(default_factory=list)
    identity_conflicts: list[IdentityConflict] = field(default_factory=list)
    possible_duplicates: list[DuplicateCandidate] = field(default_factory=list)


def _rank(kind: EntityKind, pid: Pid) -> tuple[int, str, str]:
    schemes = KINDS[kind].canonical.SCHEMES
    position = schemes.index(pid.scheme) if pid.scheme in schemes else len(schemes)
    return position, pid.scheme, pid.value


def canonical_id(kind: EntityKind, identifiers: Iterable[Pid]) -> str:
    """Return ``urn:biblio:<kind>:<scheme>:<value>`` for the best-ranked identifier.

    Identifiers rank by the kind's ``SCHEMES``, then by scheme and value, so
    the same identifiers always give the same id.

    Raises:
        ValueError: ``identifiers`` is empty.
    """
    best = min(identifiers, key=lambda pid: _rank(kind, pid), default=None)
    if best is None:
        raise ValueError("a cluster needs at least one identifier")
    return f"urn:biblio:{kind}:{best.scheme}:{best.value}"


class _Groups:
    """Union-find over record indexes that refuses to join two values of a unique scheme."""

    def __init__(self, size: int, unique: frozenset[str]) -> None:
        self.parent = list(range(size))
        self.unique = unique
        self.values: list[dict[str, str]] = [{} for _ in range(size)]
        self.conflicts: dict[int, list[IdentityConflict]] = {}

    def find(self, index: int) -> int:
        while self.parent[index] != index:
            self.parent[index] = self.parent[self.parent[index]]
            index = self.parent[index]
        return index

    def clash(self, left: int, right: int) -> tuple[str, str, str] | None:
        """The first unique scheme on which the two groups hold different values."""
        mine, theirs = self.values[left], self.values[right]
        for scheme in sorted(mine.keys() & theirs.keys()):
            if mine[scheme] != theirs[scheme]:
                return scheme, mine[scheme], theirs[scheme]
        return None

    def report(self, root: int, scheme: str, values: list[str], record: str) -> None:
        conflicts = self.conflicts.setdefault(root, [])
        for conflict in conflicts:
            if conflict.scheme == scheme and conflict.values == values:
                if record not in conflict.records:
                    conflict.records.append(record)
                return
        conflicts.append(
            IdentityConflict(scheme=scheme, values=values, records=[record])
        )

    def union(self, left: int, right: int, record: str) -> bool:
        """Join two groups unless they clash; report the clash on both."""
        left, right = self.find(left), self.find(right)
        if left == right:
            return True
        clash = self.clash(left, right)
        if clash is not None:
            scheme, mine, theirs = clash
            self.report(left, scheme, [mine, theirs], record)
            self.report(right, scheme, [theirs, mine], record)
            return False
        root, child = min(left, right), max(left, right)
        self.parent[child] = root
        for scheme, value in self.values[child].items():
            self.values[root].setdefault(scheme, value)
        self.conflicts.setdefault(root, []).extend(self.conflicts.pop(child, []))
        return True

    def claim(self, index: int, pid: Pid, record: str) -> bool:
        """Record a unique-scheme value on the group of ``index``; refuse a second value."""
        if pid.scheme not in self.unique:
            return True
        root = self.find(index)
        known = self.values[root].get(pid.scheme)
        if known is None:
            self.values[root][pid.scheme] = pid.value
            return True
        if known == pid.value:
            return True
        self.report(root, pid.scheme, [known, pid.value], record)
        return False


def _cluster_links(
    kind: EntityKind, records: list[SourceRecord], own: set[Pid]
) -> list[ClusterLink]:
    merged: dict[tuple[LinkKind, Pid], ClusterLink] = {}
    for record in records:
        for link in record.links:
            if link.kind is LinkKind.SAME or link.pid in own:
                continue
            entry = merged.setdefault(
                (link.kind, link.pid), ClusterLink(kind=link.kind, pid=link.pid)
            )
            if link.relation is not None and link.relation not in entry.relations:
                entry.relations.append(link.relation)
            if record.source not in entry.sources:
                entry.sources.append(record.source)
    return sorted(
        merged.values(), key=lambda entry: (entry.kind, _rank(kind, entry.pid))
    )


def _cluster_kind(kind: EntityKind, records: list[SourceRecord]) -> list[Cluster]:
    groups = _Groups(len(records), KINDS[kind].canonical.UNIQUE)
    owner: dict[Pid, int] = {}
    own_pids: list[list[Pid]] = [[] for _ in records]
    for index, record in enumerate(records):
        # Every record pre-claims its unique-scheme values on its own group
        # before any union runs: a shared scheme that ranks earlier could
        # otherwise merge two records whose unique values conflict, and the
        # conflict would surface only as a dropped value after the merge.
        for pid in sorted(
            (pid for pid in record.same_pids() if pid.scheme in groups.unique),
            key=lambda pid: _rank(kind, pid),
        ):
            groups.claim(index, pid, record.key)
    for index, record in enumerate(records):
        pids = sorted(set(record.same_pids()), key=lambda pid: _rank(kind, pid))
        for pid in pids:
            if pid in owner:
                if groups.union(owner[pid], index, record.key):
                    own_pids[index].append(pid)
            elif groups.claim(index, pid, record.key):
                owner[pid] = index
                own_pids[index].append(pid)
    members: dict[int, list[int]] = {}
    for index in range(len(records)):
        members.setdefault(groups.find(index), []).append(index)
    clusters = []
    for root, indexes in members.items():
        group = [records[index] for index in indexes]
        identifiers = sorted(
            {pid for index in indexes for pid in own_pids[index]},
            key=lambda pid: _rank(kind, pid),
        )
        if not identifiers:
            first = group[0]
            identifiers = [Pid(scheme=first.source, value=first.record_id)]
        clusters.append(
            Cluster(
                kind=kind,
                records=group,
                identifiers=identifiers,
                canonical_id=canonical_id(kind, identifiers),
                links=_cluster_links(kind, group, set(identifiers)),
                identity_conflicts=groups.conflicts.get(root, []),
            )
        )
    return clusters


_STRONG_WORK_SCHEMES = frozenset({"doi", "pmid", "pmcid", "arxiv"})


def _work_key(group: Cluster) -> tuple[str, str] | None:
    """Normalized title and first author's family name of the cluster's best record."""
    for record in group.records:
        facts = record.facts
        title = getattr(facts, "title", None)
        authors = getattr(facts, "authors", None)
        if title and authors:
            family = text_key(authors[0].family or authors[0].name).split()
            if family:
                return text_key(title), family[-1]
    return None


def _work_year(group: Cluster) -> int | None:
    for record in group.records:
        year = getattr(record.facts, "year", None)
        if year is not None:
            return year
    return None


def _possible_work_duplicates(clusters: list[Cluster]) -> None:
    """Pair work clusters with one title, first author, and year within one year.

    Only a cluster without a DOI, PMID, PMCID, or arXiv id gets candidates
    (repository records, typically), and candidates never merge: the
    OpenAlex and OpenAIRE matchers show that wrong merges cost more than
    duplicates.
    """
    keyed: dict[tuple[str, str], list[Cluster]] = {}
    for group in clusters:
        key = _work_key(group)
        if key is not None and len(key[0]) >= 20:  # noqa: PLR2004
            keyed.setdefault(key, []).append(group)
    for same in keyed.values():
        for group in same:
            if any(pid.scheme in _STRONG_WORK_SCHEMES for pid in group.identifiers):
                continue
            year = _work_year(group)
            for other in same:
                other_year = _work_year(other)
                if other is group or (
                    year is not None
                    and other_year is not None
                    and abs(year - other_year) > 1
                ):
                    continue
                group.possible_duplicates.append(
                    DuplicateCandidate(
                        canonical_id=other.canonical_id, rule="title+first_author+year"
                    )
                )


def cluster(records: Iterable[SourceRecord]) -> list[Cluster]:
    """Group ``records`` into clusters joined by shared ``same`` identifiers.

    Records of different kinds never join. A record without any ``same``
    identifier forms a cluster on its own, named by its source and record
    id. Clusters come back by kind, in the order of their first record.
    """
    by_kind: dict[EntityKind, list[SourceRecord]] = {}
    for record in records:
        by_kind.setdefault(record.kind, []).append(record)
    clusters: list[Cluster] = []
    for kind, members in by_kind.items():
        found = _cluster_kind(kind, members)
        if kind is EntityKind.WORK:
            _possible_work_duplicates(found)
        clusters.extend(found)
    return clusters


class JoinEdge(BaseModel):
    """Two records of one cluster joined by one shared ``same`` identifier."""

    left: str
    """Record key ``source:record_id`` of the first record."""
    right: str
    """Record key ``source:record_id`` of the second record."""
    pid: Pid
    """The identifier both records carry."""


def join_evidence(records: Iterable[SourceRecord]) -> list[JoinEdge]:
    """List which shared ``same`` identifier connects each pair of ``records``.

    One edge per pair per shared identifier; duplicates are dropped.
    """
    same: dict[tuple[str, str], set[str]] = {}
    for record in records:
        for pid in record.same_pids():
            same.setdefault((pid.scheme, pid.value), set()).add(record.key)
    seen: set[tuple[str, str, str, str]] = set()
    edges: list[JoinEdge] = []
    for (scheme, value), keys in same.items():
        for left, right in combinations(sorted(keys), 2):
            mark = (left, right, scheme, value)
            if mark not in seen:
                seen.add(mark)
                edges.append(
                    JoinEdge(
                        left=left, right=right, pid=Pid(scheme=scheme, value=value)
                    )
                )
    return edges


__all__ = ["Cluster", "JoinEdge", "canonical_id", "cluster", "join_evidence"]
