"""ISSN Portal records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from datetime import datetime
from typing import NamedTuple

from bibliofabric.issn.models import IssnLRecord, IssnRecord, TitleValue

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts

SOURCE = "issn"

#: The ISO 3166 code inside a ``spatial`` URL
#: (``https://www.iso.org/obp/ui/#iso:code:3166:US``).
_ISO_SPATIAL = re.compile(r"iso:code:3166:([A-Za-z]{2})")
_NON_URL = "bibpurl.oclc.org"


class PortalRecord(NamedTuple):
    """The pair one ISSN query answers: the record node and its ISSN-L node."""

    record: IssnRecord
    """The ``/resource/ISSN/{issn}`` node of the queried ISSN."""
    cluster: IssnLRecord | None
    """The ``/resource/ISSN-L`` node of the cluster, when the Portal has one."""


def _pid(scheme: str, raw: str | None) -> Pid | None:
    """Return ``Pid.of`` output; a malformed value never becomes a link."""
    return Pid.of(scheme, raw)


def _medium_links(record: IssnRecord, cluster: IssnLRecord | None) -> list[Link]:
    """The record's ISSN, the ISSN-L, and the other media of the cluster.

    Each member ISSN is a ``same`` alias whose relation names its medium
    (``print`` or ``online``).
    """
    links: dict[str, Link] = {}
    own = _pid("issn", record.issn or record.identifier)
    if own is not None:
        medium = record.medium
        links[str(own)] = Link(
            kind=LinkKind.SAME,
            pid=own,
            relation=medium.lower() if medium else None,
        )
    issn_l = _pid("issnl", record.issn_l or (cluster.issn_l if cluster else None))
    if issn_l is not None:
        links[str(issn_l)] = Link(kind=LinkKind.SAME, pid=issn_l)
    for part in cluster.has_part if cluster else []:
        pid = _pid("issn", part.identifier or (part.id or "").rsplit("/", 1)[-1])
        if pid is None or str(pid) in links:
            continue
        links[str(pid)] = Link(
            kind=LinkKind.SAME,
            pid=pid,
            relation=part.medium.lower() if part.medium else None,
        )
    return list(links.values())


def _cancelled(record: IssnRecord) -> list[Link]:
    """Cancelled ISSNs: former or superseding identifiers, never ``same``."""
    links: list[Link] = []
    for value in record.has_cancelled_issn_l:
        pid = _pid("issn", value)
        if pid is not None:
            links.append(
                Link(kind=LinkKind.VERSION, pid=pid, relation="has-cancelled-issn-l")
            )
    node = record.identified_by
    if isinstance(node, dict):
        issn_node = node.get("#ISSN")
        cancelled = issn_node.has_cancelled_issn if issn_node else []
        in_favor = issn_node.cancelled_in_favor_of if issn_node else []
    elif node is not None:
        cancelled, in_favor = node.has_cancelled_issn, node.cancelled_in_favor_of
    else:
        cancelled, in_favor = [], []
    for relation, values in (
        ("has-cancelled-issn", cancelled),
        ("cancelled-in-favour-of", in_favor),
    ):
        for value in values:
            pid = _pid("issn", value)
            if pid is not None:
                links.append(Link(kind=LinkKind.VERSION, pid=pid, relation=relation))
    return links


def _names(record: IssnRecord) -> tuple[str | None, list[str]]:
    """The main title and every variant the record carries."""
    name = record.title
    variants: dict[str, str] = {}
    candidates = [record.key_title, *(record.name or []), *record.alternate_name]
    candidates.extend(
        str(variant.main_title)
        for variant in record.title_variants
        if isinstance(variant, TitleValue)
    )
    for candidate in candidates:
        if not candidate:
            continue
        key = candidate.strip().casefold()
        if name is not None and key == name.strip().casefold():
            continue
        variants.setdefault(key, candidate)
    return name, list(variants.values())


def _country(record: IssnRecord) -> str | None:
    """The ISO 3166-1 alpha-2 code of the first ``iso:code`` spatial URL."""
    for url in record.spatial:
        if match := _ISO_SPATIAL.search(url):
            return match[1].upper()
    return None


def _homepage(record: IssnRecord) -> str | None:
    """The first URL that is neither a ``bibpurl`` redirect stub nor a URN."""
    for url in record.url:
        if url.startswith(("http://", "https://")) and _NON_URL not in url:
            return url
    return None


def _status(record: IssnRecord) -> str | None:
    """The record status without its ``recordStatus:`` prefix (``register``)."""
    status = record.main_entity_of.status if record.main_entity_of else None
    if status is None:
        return None
    return status.removeprefix("recordStatus:").lower() or None


def issn_venue(
    model: PortalRecord, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one ISSN Portal record with its ISSN-L cluster to a record."""
    record = model.record
    own = _pid("issn", record.issn or record.identifier)
    record_id = own.value if own is not None else (record.identifier or record.id or "")
    name, other_names = _names(record)
    issn_l = record.issn_l or (model.cluster.issn_l if model.cluster else None)
    links = _medium_links(record, model.cluster)
    facts = VenueFacts(
        name=name,
        other_names=other_names or None,
        issn_l=issn_l_pid.value if (issn_l_pid := _pid("issnl", issn_l)) else None,
        issns=(
            sorted({link.pid.value for link in links if link.pid.scheme == "issn"})
            or None
        ),
        country=_country(record),
        homepage=_homepage(record),
        status=_status(record),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=record_id,
        fetched_at=fetched_at,
        links=links + _cancelled(record),
        facts=facts,
        response_id=response_id,
    )


__all__ = ["SOURCE", "PortalRecord", "issn_venue"]
