"""Crossref journal records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.crossref.models import Journal

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts, VenueMetrics

SOURCE = "crossref"


def _issn_links(journal: Journal) -> list[Link]:
    """Every ISSN of the journal names it; ``issn-type`` gives the medium."""
    types: dict[str, str | None] = {}
    for entry in journal.issn_type:
        pid = Pid.of("issn", entry.value)
        if pid is not None:
            types[pid.value] = entry.type
    links: dict[str, Link] = {}
    for value in journal.issn:
        pid = Pid.of("issn", value)
        if pid is None:
            continue
        medium = types.get(pid.value)
        links[str(pid)] = Link(
            kind=LinkKind.SAME, pid=pid, relation=medium.lower() if medium else None
        )
    return list(links.values())


def crossref_venue(
    model: Journal, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Crossref journal to a record; the record key is its first ISSN.

    Crossref answers 404 for e-ISSN-only journals absent from its index,
    which the fetch layer treats as no answer.
    """
    links = _issn_links(model)
    facts = VenueFacts(
        name=model.primary_title or None,
        issns=[pid.value for pid in (Pid.of("issn", v) for v in model.issn) if pid]
        or None,
        publisher=model.publisher,
        metrics=VenueMetrics(
            works_count=model.counts.total_dois if model.counts else None
        ),
    )
    record_id = next((link.pid.value for link in links), "")
    return SourceRecord(
        source=SOURCE,
        record_id=record_id,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )


__all__ = ["SOURCE", "crossref_venue"]
