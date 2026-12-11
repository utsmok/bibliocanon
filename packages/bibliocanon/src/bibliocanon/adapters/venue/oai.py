"""OAI-PMH repository identity (``Identify``) as a venue record."""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.oai import OaiIdentify, OaiIdentifyResponse

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts, VenueType
from bibliocanon.vocab import clean_text

SOURCE = "oai"

_RE3DATA_ID = re.compile(r"r3d1000\d+", re.IGNORECASE)
_OPENDOAR_ID = re.compile(r"opendoar[^0-9]{0,30}(?P<id>\d+)", re.IGNORECASE)


def _directory_pids(identify: OaiIdentify | None) -> list[Pid]:
    """The re3data and OpenDOAR ids the Identify description mentions.

    The typed ``OaiIdentify`` carries no description field; a future parse
    that exposes one would put it in the extra fields, so those are
    scanned too. The ids travel as ``re3data.org: r3d100010216`` and
    ``OpenDOAR: 1234`` style text.
    """
    if identify is None or not identify.model_extra:
        return []
    text = " ".join(
        value for value in identify.model_extra.values() if isinstance(value, str)
    )
    pids: list[Pid] = []
    if match := _RE3DATA_ID.search(text):
        pid = Pid.of("re3data", match.group(0))
        if pid is not None:
            pids.append(pid)
    if match := _OPENDOAR_ID.search(text):
        pid = Pid.of("opendoar", match["id"])
        if pid is not None:
            pids.append(pid)
    return pids


def oai_venue(
    identify: OaiIdentifyResponse, *, endpoint: str, fetched_at: datetime
) -> SourceRecord:
    """Map one ``Identify`` answer to a repository :class:`~bibliocanon.record.SourceRecord`.

    The record id is the endpoint (without its trailing slash), so the
    venue can cluster on it whenever the description names no OpenDOAR or
    re3data id. The admin email is dropped.
    """
    base_url = endpoint.strip().rstrip("/")
    if not base_url:
        raise ValueError("endpoint must be a non-empty URL")
    info = identify.identify
    links = [Link(kind=LinkKind.SAME, pid=pid) for pid in _directory_pids(info)]
    if not links:
        oai_pid = Pid.of("oai", base_url)
        if oai_pid is not None:
            links.append(Link(kind=LinkKind.SAME, pid=oai_pid))
    facts = VenueFacts(
        name=clean_text(info.repository_name) if info is not None else None,
        type=VenueType.REPOSITORY,
        homepage=base_url,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=base_url,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
    )


__all__ = ["SOURCE", "oai_venue"]
