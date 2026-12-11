"""DOAJ journal records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.doaj.models import Journal

from bibliocanon.model import Amount, License, Link, LinkKind, Pid, Topic
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts
from bibliocanon.vocab import language_of, license_of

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
    """The APC maximum list price; zero when DOAJ declares no charges.

    A journal without charges has no price, so the zero amount takes the
    currency of a declared price entry; without one, ``None`` stands for
    the unknown currency of a chargeless journal.
    """
    apc = journal.bibjson.apc
    if apc is None:
        return None
    currency = next(
        (
            (entry.currency or "").strip().upper()
            for entry in apc.max
            if (entry.currency or "").strip()
        ),
        "",
    )
    if apc.has_apc is False:
        return Amount(value=0, currency=currency) if currency else None
    for price in apc.max:
        if price.price is not None and price.currency:
            return Amount(value=price.price, currency=price.currency)
    return None


def _apc_prices(journal: Journal) -> list[Amount] | None:
    """Every declared APC price in its own currency."""
    apc = journal.bibjson.apc
    if apc is None:
        return None
    prices = [
        Amount(value=entry.price, currency=(entry.currency or "").strip().upper())
        for entry in apc.max
        if entry.price is not None and (entry.currency or "").strip()
    ]
    return prices or None


def _topics(journal: Journal) -> list[Topic] | None:
    """The classification entries as topics, in the scheme the subject names."""
    topics: dict[str, Topic] = {}
    for subject in journal.bibjson.subject:
        term = (subject.term or "").strip()
        if not term:
            continue
        scheme = (subject.scheme or "").strip().lower() or None
        entry = Topic(name=term, scheme=scheme, id=subject.code or None)
        topics.setdefault(entry.name.casefold(), entry)
    return list(topics.values()) or None


def _licenses(journal: Journal) -> list[License] | None:
    """The journal licenses, deduplicated by family, version kept when stated.

    A license entry names the family (``CC BY``) and links the versioned
    text; the URL maps to the SPDX id, so the version survives.
    """
    licenses: dict[str, License] = {}
    for entry in journal.bibjson.license:
        mapped = license_of(entry.url)
        if mapped is None or mapped.spdx is None:
            typed = license_of(entry.type)
            mapped = typed if mapped is None else (typed or mapped)
        if mapped is not None:
            licenses.setdefault(mapped.key, mapped)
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
        has_apc=model.bibjson.apc.has_apc if model.bibjson.apc else None,
        apc_prices=_apc_prices(model),
        licenses=_licenses(model),
        topics=_topics(model),
        keywords=[
            keyword
            for keyword in (value.strip() for value in bibjson.keywords)
            if keyword
        ]
        or None,
        preservation=[service.strip() for service in bibjson.preservation.service]
        or None
        if bibjson.preservation is not None
        else None,
        review_process=[step.strip() for step in bibjson.editorial.review_process]
        or None
        if bibjson.editorial is not None
        else None,
        oa_start=bibjson.oa_start,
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
