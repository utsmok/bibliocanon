"""OpenAlex source records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

from bibliofabric.openalex.models import Source

from bibliocanon.model import Amount, Link, LinkKind, OrgRef, Pid, Topic
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts, VenueMetrics, VenueType

SOURCE = "openalex"

TYPES: dict[str, VenueType] = {
    "journal": VenueType.JOURNAL,
    "conference": VenueType.CONFERENCE,
    "repository": VenueType.REPOSITORY,
    "book series": VenueType.BOOK_SERIES,
    "ebook platform": VenueType.PLATFORM,
}
"""The OpenAlex source types that map to a canonical venue type."""


class HostOrg(NamedTuple):
    """The publisher or institution behind a source, with its ROR id."""

    name: str | None
    ror: str | None


class OpenAlexSource(NamedTuple):
    """The source entity and the identity of its host organization."""

    source: Source
    host: HostOrg | None


def _links(source: Source) -> list[Link]:
    """The OpenAlex id, the ISSN-L, every member ISSN, and the QID are ``same``."""
    links: dict[str, Link] = {}
    openalex = Pid.of("openalex", source.id)
    if openalex is not None:
        links[str(openalex)] = Link(kind=LinkKind.SAME, pid=openalex)
    issn_l = Pid.of("issnl", source.issn_l)
    if issn_l is not None:
        links[str(issn_l)] = Link(kind=LinkKind.SAME, pid=issn_l)
    for value in source.issn:
        pid = Pid.of("issn", value)
        if pid is not None and str(pid) not in links:
            links[str(pid)] = Link(kind=LinkKind.SAME, pid=pid)
    ids = source.ids
    if ids is not None:
        qid = Pid.of("wikidata", ids.wikidata)
        if qid is not None:
            links[str(qid)] = Link(kind=LinkKind.SAME, pid=qid)
    return list(links.values())


def openalex_venue(
    model: OpenAlexSource, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex source to a record.

    The host organization is the publisher's identity, carried as an
    :class:`~bibliocanon.model.OrgRef` with a ROR id when OpenAlex knows one.
    """
    source = model.source
    openalex = Pid.of("openalex", source.id)
    record_id = openalex.value if openalex is not None else (source.id or "")
    host = model.host
    publisher_org = OrgRef(name=host.name, ror=host.ror) if host is not None else None
    publisher = (host.name if host is not None else None) or (
        source.host_organization_name
    )
    facts = VenueFacts(
        name=source.display_name,
        other_names=(
            [title for title in source.alternate_titles if title != source.display_name]
            or None
        ),
        abbreviated_name=source.abbreviated_title,
        type=TYPES.get(source.type or "", VenueType.OTHER) if source.type else None,
        issn_l=(issn_l.value if (issn_l := Pid.of("issnl", source.issn_l)) else None),
        issns=_issns(source),
        publisher=publisher,
        publisher_org=publisher_org,
        country=source.country_code,
        homepage=source.homepage_url,
        open_access=source.is_oa,
        in_doaj=source.is_in_doaj,
        apc=Amount(value=source.apc_usd, currency="USD")
        if source.apc_usd is not None
        else None,
        apc_prices=_apc_prices(source),
        topics=_topics(source),
        start_year=source.first_publication_year,
        metrics=VenueMetrics(
            works_count=source.works_count,
            cited_by_count=source.cited_by_count,
            h_index=source.summary_stats.h_index if source.summary_stats else None,
            i10_index=source.summary_stats.i10_index if source.summary_stats else None,
        ),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=record_id,
        fetched_at=fetched_at,
        links=_links(source),
        facts=facts,
        response_id=response_id,
    )


def _issns(source: Source) -> list[str] | None:
    """The member ISSNs, normalized; an invalid one is no ISSN."""
    values = [
        pid.value for raw in source.issn if (pid := Pid.of("issn", raw)) is not None
    ]
    return values or None


def _apc_prices(source: Source) -> list[Amount] | None:
    """Every listed APC price in the currency the publisher states."""
    prices = [
        Amount(value=entry.price, currency=entry.currency.strip().upper())
        for entry in source.apc_prices
        if entry.price is not None and entry.currency.strip()
    ]
    return prices or None


def _topics(source: Source) -> list[Topic] | None:
    """The journal's OpenAlex topics, typed as ``openalex-topic``."""
    topics: dict[str, Topic] = {}
    for entry in source.topics:
        name = entry.display_name
        key = Pid.of("openalex", entry.id)
        if name is None or key is None:
            continue
        topics.setdefault(
            key.value,
            Topic(
                name=name,
                scheme="openalex-topic",
                id=key.value,
                score=entry.score,
            ),
        )
    return list(topics.values()) or None


__all__ = ["SOURCE", "HostOrg", "OpenAlexSource", "openalex_venue"]
