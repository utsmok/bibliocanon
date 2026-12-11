"""Group source records into clusters of the same work.

Only ``same`` links join records. ``version``, ``part``, ``supplement``, and
``related`` links become links between clusters, because aggregators fold
distinct works and whole version families into one record.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from .model import SCHEME_RANK, ClusterLink, LinkKind, Pid, SourceRecord


@dataclass
class Cluster:
    """Source records that name the same work."""

    records: list[SourceRecord]
    identifiers: list[Pid]
    canonical_id: str
    links: list[ClusterLink] = field(default_factory=list)


def _rank(pid: Pid) -> tuple[int, str, str]:
    try:
        position = SCHEME_RANK.index(pid.scheme)
    except ValueError:
        position = len(SCHEME_RANK)
    return position, pid.scheme, pid.value


def canonical_id(identifiers: Iterable[Pid]) -> str:
    """Return ``urn:biblio:work:<scheme>:<value>`` for the best-ranked identifier.

    Identifiers rank by :data:`~bibliocanon.model.SCHEME_RANK`, then by
    scheme and value, so the same identifiers always give the same id.

    Raises:
        ValueError: ``identifiers`` is empty.
    """
    best = min(identifiers, key=_rank, default=None)
    if best is None:
        raise ValueError("a cluster needs at least one identifier")
    return f"urn:biblio:work:{best.scheme}:{best.value}"


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, index: int) -> int:
        while self.parent[index] != index:
            self.parent[index] = self.parent[self.parent[index]]
            index = self.parent[index]
        return index

    def union(self, left: int, right: int) -> None:
        root_left, root_right = self.find(left), self.find(right)
        if root_left != root_right:
            self.parent[max(root_left, root_right)] = min(root_left, root_right)


def _cluster_links(records: list[SourceRecord], own: set[Pid]) -> list[ClusterLink]:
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
    return sorted(merged.values(), key=lambda entry: (entry.kind, _rank(entry.pid)))


def cluster(records: Iterable[SourceRecord]) -> list[Cluster]:
    """Group ``records`` into clusters joined by shared ``same`` identifiers.

    A record without any ``same`` identifier forms a cluster on its own,
    named by its source and record id. Clusters come back in the order of
    their first record.
    """
    ordered = list(records)
    union_find = _UnionFind(len(ordered))
    owner: dict[Pid, int] = {}
    for index, record in enumerate(ordered):
        for pid in record.same_pids():
            if pid in owner:
                union_find.union(owner[pid], index)
            else:
                owner[pid] = index
    groups: dict[int, list[SourceRecord]] = {}
    for index, record in enumerate(ordered):
        groups.setdefault(union_find.find(index), []).append(record)
    clusters = []
    for members in groups.values():
        identifiers = sorted(
            {pid for record in members for pid in record.same_pids()}, key=_rank
        )
        if not identifiers:
            first = members[0]
            identifiers = [Pid(scheme=first.source, value=first.record_id)]
        clusters.append(
            Cluster(
                records=members,
                identifiers=identifiers,
                canonical_id=canonical_id(identifiers),
                links=_cluster_links(members, set(identifiers)),
            )
        )
    return clusters


__all__ = ["Cluster", "canonical_id", "cluster"]
