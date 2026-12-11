"""OpenAlex source records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

from bibliocanon.model import Amount, Link, LinkKind, OrgRef, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts, VenueMetrics, VenueType
from bibliofabric.openalex.models import Institution, Publisher, Source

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
        issn_l=source.issn_l,
        issns=source.issn or None,
        publisher=publisher,
        publisher_org=publisher_org,
        country=source.country_code,
        homepage=source.homepage_url,
        open_access=source.is_oa,
        in_doaj=source.is_in_doaj,
        apc=Amount(value=source.apc_usd, currency="USD")
        if source.apc_usd is not None
        else None,
        metrics=VenueMetrics(
            works_count=source.works_count, cited_by_count=source.cited_by_count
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


def _host(model: Institution | Publisher) -> HostOrg:
    """The name and ROR id of an OpenAlex publisher or institution."""
    ror = model.ids.ror if model.ids is not None else None
    return HostOrg(name=model.display_name, ror=ror)


__all__ = ["SOURCE", "HostOrg", "OpenAlexSource", "openalex_venue"]
