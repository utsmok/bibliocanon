"""Retraction Watch CSV rows as :class:`~bibliocanon.record.SourceRecord`.

Retraction Watch is loaded from a local bulk CSV dump rather than fetched per
DOI: pass the mapping returned by
:func:`bibliofabric.crossref.retraction_watch.group_retractions_by_doi` to
:func:`retraction_watch_records` (or to
:func:`bibliocanon.sources.work.retraction_watch_source`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime

from bibliofabric.crossref.retraction_watch import RetractionWatchRecord

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.work import WorkFacts

SOURCE = "retraction_watch"


def to_record(
    model: RetractionWatchRecord,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord | None:
    """Map one Retraction Watch row to a :class:`SourceRecord`, or ``None``.

    Only rows whose ``retraction_nature`` is ``"Retraction"`` (case-insensitive,
    trimmed) produce a record; expressions of concern, corrections, and
    reinstatements return ``None``. Placeholder DOIs such as ``"unavailable"``
    are dropped via :meth:`Pid.of`.
    """
    if (model.retraction_nature or "").strip().casefold() != "retraction":
        return None
    original_doi = Pid.of("doi", model.original_paper_doi)
    if original_doi is None:
        return None
    notice_doi = Pid.of("doi", model.retraction_doi)
    facts = WorkFacts(
        retracted=True,
        retraction_notice=notice_doi.value if notice_doi is not None else None,
    )
    record_id = model.record_id.strip() or original_doi.value
    return SourceRecord(
        source=SOURCE,
        record_id=record_id,
        fetched_at=fetched_at,
        links=[Link(kind=LinkKind.SAME, pid=original_doi)],
        facts=facts,
        response_id=response_id,
    )


def retraction_watch_records(
    index: Mapping[str | None, Sequence[RetractionWatchRecord]],
    pids: Iterable[Pid] | None = None,
    *,
    fetched_at: datetime | None = None,
) -> list[SourceRecord]:
    """Convert entries from a Retraction Watch DOI index to source records.

    When ``pids`` is given, only DOI identifiers present in ``index`` are
    converted; otherwise every row in ``index`` is considered.
    """
    timestamp = fetched_at or datetime.now(UTC)
    if pids is None:
        candidates = (row for rows in index.values() for row in rows)
    else:
        candidates = (
            row
            for pid in pids
            if pid.scheme == "doi"
            for row in index.get(pid.value, ())
        )
    records: list[SourceRecord] = []
    for row in candidates:
        record = to_record(row, fetched_at=timestamp)
        if record is not None:
            records.append(record)
    return records


__all__ = ["SOURCE", "retraction_watch_records", "to_record"]
