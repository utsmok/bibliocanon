"""Opt-in organization adapter: GLEIF LEI records (BC-74)."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.gleif.models import LeiRecord

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.organization import OrganizationFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text


def gleif_organization(
    model: LeiRecord,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one GLEIF LEI record to an organization :class:`SourceRecord`."""
    lei_val = model.lei or model.id
    links: list[Link] = []
    if lei_val and (pid := Pid.of("lei", lei_val)) is not None:
        links.append(Link(kind=LinkKind.SAME, pid=pid))
    entity = model.entity
    legal_name = (
        clean_text(entity.legal_name.name)
        if entity is not None and entity.legal_name is not None
        else None
    )
    name = legal_name or clean_text(model.name)
    other_names = [
        text
        for item in (entity.other_names if entity is not None else ()) or ()
        if (text := clean_text(getattr(item, "name", None)))
    ]
    country: str | None = None
    if entity is not None and entity.legal_address is not None:
        country = clean_text(entity.legal_address.country)
    return SourceRecord(
        source="gleif",
        record_id=str(lei_val or "unknown"),
        fetched_at=fetched_at,
        response_id=response_id,
        links=links,
        facts=OrganizationFacts(
            name=name,
            other_names=other_names or None,
            country=country,
        ),
    )


__all__ = ["gleif_organization"]
