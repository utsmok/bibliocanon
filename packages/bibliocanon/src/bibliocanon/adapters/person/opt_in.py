"""Opt-in person adapters: VIAF and lobid-GND (BC-74)."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.lobidgnd.models import GndResource
from bibliofabric.viaf.models import ViafCluster

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.person import PersonFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text, split_name


def viaf_person(
    model: ViafCluster,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one VIAF cluster to a person :class:`SourceRecord`."""
    links: list[Link] = []
    if model.viaf_id and (pid := Pid.of("viaf", str(model.viaf_id))) is not None:
        links.append(Link(kind=LinkKind.SAME, pid=pid))
    headings = [
        text
        for item in (
            model.main_headings.data if model.main_headings is not None else ()
        )
        if (text := clean_text(getattr(item, "text", str(item))))
    ]
    name = headings[0] if headings else None
    given, family = split_name(name) if name else (None, None)
    return SourceRecord(
        source="viaf",
        record_id=str(model.viaf_id or "unknown"),
        fetched_at=fetched_at,
        response_id=response_id,
        links=links,
        facts=PersonFacts(
            name=name,
            given=given,
            family=family,
            other_names=headings[1:] or None,
        ),
    )


def lobidgnd_person(
    model: GndResource,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one lobid-GND authority record to a person :class:`SourceRecord`."""
    links: dict[tuple[str, str], Link] = {}
    gnd_id = model.gnd_identifier
    if gnd_id and (pid := Pid.of("gnd", gnd_id)) is not None:
        links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
    for same in model.same_as or ():
        same_id = str(getattr(same, "id", "") or "")
        if "orcid.org/" in same_id and (pid := Pid.of("orcid", same_id)) is not None:
            links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
        elif "viaf.org/viaf/" in same_id:
            viaf_val = same_id.rstrip("/").rsplit("/", 1)[-1]
            if (pid := Pid.of("viaf", viaf_val)) is not None:
                links.setdefault(
                    (pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid)
                )
        elif "isni.org/" in same_id:
            isni_val = same_id.rstrip("/").rsplit("/", 1)[-1]
            if (pid := Pid.of("isni", isni_val)) is not None:
                links.setdefault(
                    (pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid)
                )
    name = clean_text(model.preferred_name)
    given, family = split_name(name) if name else (None, None)
    variants = [text for raw in (model.variant_name or ()) if (text := clean_text(raw))]
    bio = next(
        (
            text
            for raw in (model.biographical_or_historical_information or ())
            if (text := clean_text(raw))
        ),
        None,
    )
    return SourceRecord(
        source="lobidgnd",
        record_id=str(gnd_id or model.id or "unknown"),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=PersonFacts(
            name=name,
            given=given,
            family=family,
            other_names=variants or None,
            biography=bio,
        ),
    )


__all__ = ["lobidgnd_person", "viaf_person"]
