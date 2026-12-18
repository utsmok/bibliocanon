"""Citation-edge claims merged across sources.

One edge is a claim ``(citing, cited, source)``; :func:`merge_edges`
merges per-source observations into one edge per work pair with
union-with-dedup semantics, next to the per-work reference lists that
fusion already builds. The same pair reported by several sources keeps
one observation per source, and the number of sources is the edge's
confidence. An edge read from the citing work's own reference list
outranks one inferred from a citation list.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EdgeObservation:
    """One source saying one work cites another."""

    citing: str
    cited: str
    source: str
    #: True when the source read the citing work's own reference list.
    from_reference_list: bool = False


@dataclass(frozen=True)
class MergedEdge:
    """One work-to-work citation with every source that reported it."""

    citing: str
    cited: str
    sources: tuple[str, ...] = field(default=())
    from_reference_list: bool = False

    @property
    def confidence(self) -> int:
        """How many sources report this edge."""
        return len(self.sources)


def merge_edges(observations: Iterable[EdgeObservation]) -> list[MergedEdge]:
    """Merge per-source observations into one edge per work pair.

    Observations whose ends are the same work are dropped (a work citing
    itself is upstream noise, not signal). The result is ordered by
    (citing, cited) so callers get a stable list.
    """
    grouped: dict[tuple[str, str], list[str]] = {}
    reference_list: dict[tuple[str, str], bool] = {}
    for obs in observations:
        if obs.citing == obs.cited:
            continue
        key = (obs.citing, obs.cited)
        sources = grouped.setdefault(key, [])
        if obs.source not in sources:
            sources.append(obs.source)
        reference_list[key] = reference_list.get(key, False) or obs.from_reference_list
    return [
        MergedEdge(
            citing=key[0],
            cited=key[1],
            sources=tuple(sorted(sources)),
            from_reference_list=reference_list[key],
        )
        for key, sources in sorted(grouped.items())
    ]


__all__ = ["EdgeObservation", "MergedEdge", "merge_edges"]
