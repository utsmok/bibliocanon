"""Opt-in venue/repository adapters: JUFO, JCT, OpenAPC, and re3data (BC-74)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from bibliofabric.jct.models import AgreementSheetRow
from bibliofabric.jufo.models.channel import Channel, ChannelHit
from bibliofabric.re3data.models import Repository

from bibliocanon.model import Amount, Link, LinkKind, OrgRef, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts, VenueType
from bibliocanon.vocab import clean_text, language_of


def _issn_links(*raw_issns: str | None) -> tuple[list[Link], list[str]]:
    links: dict[tuple[str, str], Link] = {}
    issns: list[str] = []
    for raw in raw_issns:
        pid = Pid.of("issn", raw)
        if pid is not None:
            links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
            if pid.value not in issns:
                issns.append(pid.value)
    return list(links.values()), issns


def jufo_venue(
    model: Channel | ChannelHit,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map a JUFO channel or search hit to a venue :class:`SourceRecord`."""
    if isinstance(model, ChannelHit):
        return SourceRecord(
            source="jufo",
            record_id=str(model.jufo_id),
            fetched_at=fetched_at,
            response_id=response_id,
            links=[],
            facts=VenueFacts(
                name=clean_text(model.name),
                homepage=model.link or None,
                type=VenueType.JOURNAL
                if (model.type or "").lower() == "journal"
                else None,
            ),
        )
    links, issns = _issn_links(model.issnl, model.issn_print, model.issn_online)
    issnl_pid = Pid.of("issnl", model.issnl)
    if issnl_pid is not None:
        links.insert(0, Link(kind=LinkKind.SAME, pid=issnl_pid))
    publisher = clean_text(model.publisher)
    return SourceRecord(
        source="jufo",
        record_id=str(model.jufo_id),
        fetched_at=fetched_at,
        response_id=response_id,
        links=links,
        facts=VenueFacts(
            name=clean_text(model.name),
            other_names=[n] if (n := clean_text(model.other_title)) else None,
            type=VenueType.JOURNAL if (model.type or "").lower() == "journal" else None,
            issns=issns or None,
            issn_l=issnl_pid.value if issnl_pid is not None else None,
            publisher=publisher,
            publisher_org=OrgRef(name=publisher) if publisher else None,
            country=clean_text(model.country),
            languages=[lang] if (lang := language_of(model.language)) else None,
            homepage=model.website or None,
        ),
    )


def jct_venue(
    model: AgreementSheetRow,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one JCT transformative-agreement sheet row to a venue record."""
    links, issns = _issn_links(model.issn_print, model.issn_online)
    record_id = issns[0] if issns else (clean_text(model.journal_name) or "unknown")
    return SourceRecord(
        source="jct",
        record_id=record_id,
        fetched_at=fetched_at,
        response_id=response_id,
        links=links,
        facts=VenueFacts(
            name=clean_text(model.journal_name),
            type=VenueType.JOURNAL,
            issns=issns or None,
        ),
    )


def openapc_venue(
    row: Mapping[str, Any],
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one OpenAPC CSV row dict to a venue :class:`SourceRecord`."""
    issn_values = [
        row.get("issn"),
        row.get("issn_print"),
        row.get("issn_electronic"),
        row.get("issn_l"),
    ]
    links, issns = _issn_links(
        *(str(v) if v is not None else None for v in issn_values)
    )
    issnl_pid = Pid.of("issnl", str(row["issn_l"])) if row.get("issn_l") else None
    if issnl_pid is not None:
        links.insert(0, Link(kind=LinkKind.SAME, pid=issnl_pid))
    apc: Amount | None = None
    apc_prices: list[Amount] | None = None
    raw_euro = row.get("euro")
    if raw_euro not in (None, ""):
        try:
            value = float(raw_euro)
        except (TypeError, ValueError):
            value = None
        if value is not None and value > 0:
            apc = Amount(value=value, currency="EUR")
            apc_prices = [apc]
    record_id = str(
        row.get("doi")
        or (issnl_pid.value if issnl_pid is not None else None)
        or (issns[0] if issns else None)
        or row.get("journal_full_title")
        or "unknown"
    )
    publisher = clean_text(
        str(row["publisher"]) if row.get("publisher") is not None else None
    )
    title = clean_text(
        str(row["journal_full_title"])
        if row.get("journal_full_title") is not None
        else None
    )
    return SourceRecord(
        source="openapc",
        record_id=record_id,
        fetched_at=fetched_at,
        response_id=response_id,
        links=links,
        facts=VenueFacts(
            name=title,
            type=VenueType.JOURNAL,
            issns=issns or None,
            issn_l=issnl_pid.value if issnl_pid is not None else None,
            publisher=publisher,
            publisher_org=OrgRef(name=publisher) if publisher else None,
            apc=apc,
            has_apc=True if apc is not None else None,
            apc_prices=apc_prices,
        ),
    )


def _first_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return clean_text(value)
    for attr in ("value", "name", "text"):
        inner = getattr(value, attr, None)
        if isinstance(inner, str):
            return clean_text(inner)
    return clean_text(str(value))


def re3data_venue(
    model: Repository,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one re3data repository record to a venue :class:`SourceRecord`."""
    re3_id: str | None = None
    if model.identifiers is not None and model.identifiers.re3data:
        re3_id = model.identifiers.re3data.strip()
    links: list[Link] = []
    if re3_id and (pid := Pid.of("re3data", re3_id)) is not None:
        links.append(Link(kind=LinkKind.SAME, pid=pid))
    other_names = [
        text for item in (model.additional_names or ()) if (text := _first_text(item))
    ]
    keywords = [text for item in (model.keywords or ()) if (text := _first_text(item))]
    languages = [
        lang
        for item in (model.repository_languages or ())
        if (text := _first_text(item)) and (lang := language_of(text))
    ]
    name = _first_text(model.repository_name)
    return SourceRecord(
        source="re3data",
        record_id=re3_id or name or "unknown",
        fetched_at=fetched_at,
        response_id=response_id,
        links=links,
        facts=VenueFacts(
            name=name,
            other_names=other_names or None,
            type=VenueType.REPOSITORY,
            homepage=str(model.repository_url) if model.repository_url else None,
            keywords=keywords or None,
            languages=list(dict.fromkeys(languages)) or None,
        ),
    )


__all__ = ["jct_venue", "jufo_venue", "openapc_venue", "re3data_venue"]
