"""How the resolver asks each source for entities by identifier.

A :class:`SourceSpec` names a source and an entity kind, the identifier
schemes it can look up, how to build its bibliofabric client, how to fetch
models for a list of identifiers, and how to map one model to a
:class:`~bibliocanon.record.SourceRecord`. One module per kind lists that
kind's specs in ``SPECS``; :data:`SOURCES` gathers them.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..model import EntityKind
from . import organization, person, project, venue, work
from .base import (
    PER_PID_CONCURRENCY,
    Adapter,
    Fetched,
    Fetcher,
    SourceSpec,
    batch,
    per_pid,
    scheme_of,
)

SOURCES: dict[EntityKind, dict[str, SourceSpec]] = {
    module.KIND: {spec.name: spec for spec in module.SPECS}
    for module in (work, person, organization, venue, project)
}
"""Every source the resolver knows, by kind and name."""


def specs_for(kind: EntityKind, names: Sequence[str] | None = None) -> list[SourceSpec]:
    """Return the specs of ``kind`` named in ``names``, or the default ones.

    Raises:
        KeyError: a name is not a source of ``kind``.
    """
    known = SOURCES[kind]
    if names is None:
        return [spec for spec in known.values() if spec.default]
    return [known[name] for name in names]


__all__ = [
    "SOURCES",
    "Adapter",
    "Fetched",
    "Fetcher",
    "PER_PID_CONCURRENCY",
    "SourceSpec",
    "batch",
    "per_pid",
    "scheme_of",
    "specs_for",
]
