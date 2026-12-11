"""DOAJ journal records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from datetime import datetime

from bibliocanon.model import Amount, License, Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts
from bibliocanon.vocab import language_of, license_of
from bibliofabric.doaj.models import Journal

SOURCE = "doaj"

#: An ISO 3166-1 alpha-2 code; DOAJ publisher countries arrive as full names too.
_ISO_CODE = re.compile(r"^[A-Za-z]{2}$")


def _issn_links(journal: Journal) -> list[Link]:
    """The print and electronic ISSNs of the journal, and its DOAJ id."""
    links: dict[str, Link] = {}
    bibjson = journal.bibjson
    for medium, value in (("print", bibjson.pissn), ("online", bibjson.eissn)):
        pid = Pid.of("issn", value)
        if pid is not None:
            links[str(pid)] = Link(kind=LinkKind.SAME, pid=pid, relation=medium)
    if journal.id:
        pid = Pid.of("doaj", journal.id)
        if pid is not None:
            links[str(pid)] = Link(kind=LinkKind.SAME, pid=pid)
    return list(links.values())


def _apc(journal: Journal) -> Amount | None:
    """The APC maximum list price; DOAJ states none for a journal without charges."""
    apc = journal.bibjson.apc
    if apc is None:
        return None
    for price in apc.max:
        if price.price is not None and price.currency:
            return Amount(value=price.price, currency=price.currency)
    return None


def _licenses(journal: Journal) -> list[License] | None:
    """The journal licenses, deduplicated by family."""
    licenses: dict[str, License] = {}
    for entry in journal.bibjson.license:
        license = license_of(entry.type or entry.url)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def doaj_venue(
    model: Journal, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one DOAJ journal to a record; DOAJ lists gold OA journals only."""
    bibjson = model.bibjson
    links = _issn_links(model)
    publisher = bibjson.publisher
    country = publisher.country if publisher else None
    facts = VenueFacts(
        name=bibjson.title,
        other_names=[bibjson.alternative_title] if bibjson.alternative_title else None,
        issns=[link.pid.value for link in links if link.pid.scheme == "issn"] or None,
        publisher=publisher.name if publisher else None,
        country=country if country and _ISO_CODE.match(country) else None,
        homepage=bibjson.ref.journal if bibjson.ref else None,
        languages=[
            code
            for code in (language_of(value) for value in bibjson.language)
            if code is not None
        ]
        or None,
        open_access=bibjson.boai,
        in_doaj=(
            model.admin.in_doaj
            if model.admin is not None and model.admin.in_doaj is not None
            else True
        ),
        seal=model.admin.sealed if model.admin is not None else None,
        apc=_apc(model),
        licenses=_licenses(model),
        start_year=bibjson.oa_start,
    )
    record_id = model.id or next(
        (link.pid.value for link in links if link.pid.scheme == "issn"), ""
    )
    return SourceRecord(
        source=SOURCE,
        record_id=record_id,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )


__all__ = ["SOURCE", "doaj_venue"]
