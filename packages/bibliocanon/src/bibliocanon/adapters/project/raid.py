"""RAiD records as :class:`~bibliocanon.record.SourceRecord`.

The RAiD Federation API answers a ``raid`` handle filter with complete
metadata records: title, description, date range, organisations (by ROR),
contributors (by ORCID), and subjects. The handle path
(``10.26259/488751``) is the record id and the one ``same`` link.
"""

from __future__ import annotations

from datetime import datetime

from bibliofabric.raid import Raid

from bibliocanon.model import Link, LinkKind, OrgRef, PartialDate, Pid
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

SOURCE = "raid"


def _first_text(models: list, attribute: str) -> str | None:
    """The first non-blank ``text`` of a list of local-text blocks."""
    for model in models:
        text = clean_text(getattr(model, attribute, None))
        if text is not None:
            return text
    return None


def to_record(
    model: Raid, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one RAiD metadata record to a :class:`SourceRecord`."""
    handle = Pid.of("raid", model.id)
    if handle is None:
        raise ValueError("RAiD record without an identifier id")
    date = model.date
    keywords = [
        keyword.text.strip()
        for subject in model.subject
        for keyword in subject.keyword
        if keyword.text and keyword.text.strip()
    ]
    facts = ProjectFacts(
        title=_first_text(model.title, "text"),
        abstract=_first_text(model.description, "text"),
        start=PartialDate.parse(date.start_date) if date is not None else None,
        end=PartialDate.parse(date.end_date) if date is not None else None,
        participants=[
            OrgRef(ror=ror.value)
            for organisation in model.organisation
            if organisation.id and (ror := Pid.of("ror", organisation.id)) is not None
        ]
        or None,
        keywords=sorted({keyword for keyword in keywords if keyword}) or None,
        url=next(
            (
                entry.url
                for entry in model.alternate_url
                if entry.url and entry.url.strip()
            ),
            None,
        ),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=handle.value,
        fetched_at=fetched_at,
        links=[Link(kind=LinkKind.SAME, pid=handle)],
        facts=facts,
        response_id=response_id,
    )


__all__ = ["SOURCE", "to_record"]
