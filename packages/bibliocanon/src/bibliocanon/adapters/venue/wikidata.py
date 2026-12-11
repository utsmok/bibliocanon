"""Wikidata SPARQL rows as :class:`~bibliocanon.record.SourceRecord`.

One SPARQL query with a ``VALUES`` clause over the queried ISSNs answers
rows that bind ``?issn`` (P236), ``?item``, ``?itemLabel``, ``?issnl``
(P7363), ``?publisherLabel`` (P123), ``?cc`` (the ISO 3166-1 alpha-2 code
of P495), ``?homepage`` (P856), and ``?langCodes`` (the ISO 639-1 codes of
P424 on the P407 languages, space-separated by ``GROUP_CONCAT``). Several
items can carry one ISSN; every row becomes its own record and clustering
joins them over the shared ISSN.

The QID lookup answers one row per queried item; its rows bind ``?issns``
(the item's member ISSNs, space-separated by ``GROUP_CONCAT``) and
``?openalexId`` (P10283, ``SAMPLE``) instead of the single ``?issn``.
"""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.sparql import SparqlBinding, SparqlBindingValue

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.venue import VenueFacts

SOURCE = "wikidata"

_ENTITY = re.compile(r"(Q\d+)$")
_ISO_CODE = re.compile(r"^[A-Za-z]{2}$")


def _value(row: SparqlBinding, name: str) -> str | None:
    """The value of one variable, or ``None`` when the row leaves it unbound."""
    bound: SparqlBindingValue | None = row.get(name)
    return bound.value if bound is not None else None


def _qid(row: SparqlBinding) -> str | None:
    """The QID of the row's item (``http://www.wikidata.org/entity/Q118398``)."""
    item = _value(row, "item")
    if item is None or (match := _ENTITY.search(item)) is None:
        return None
    return match[1]


def _issns(row: SparqlBinding) -> list[Pid]:
    """Every normalized ISSN of a row: the single ``?issn`` of the ISSN
    lookup, plus the member ISSNs of the QID lookup's ``?issns`` concat."""
    single = _value(row, "issn")
    values = [single] if single else (_value(row, "issns") or "").split()
    pids: list[Pid] = []
    seen: set[str] = set()
    for raw in values:
        pid = Pid.of("issn", raw)
        if pid is not None and str(pid) not in seen:
            seen.add(str(pid))
            pids.append(pid)
    return pids


def wikidata_venue(
    model: SparqlBinding, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Wikidata result row to a record keyed by the item's QID.

    A row of the QID lookup binds ``?issns`` (the item's member ISSNs,
    space-separated by ``GROUP_CONCAT``) and ``?openalexId`` (P10283,
    ``SAMPLE``); rows of the ISSN lookup bind the single ``?issn`` instead
    and leave ``?issns`` and ``?openalexId`` unbound.
    """
    qid = Pid.of("wikidata", _qid(model))
    links: list[Link] = []
    if qid is not None:
        links.append(Link(kind=LinkKind.SAME, pid=qid))
    issn_l = Pid.of("issnl", _value(model, "issnl"))
    if issn_l is not None:
        links.append(Link(kind=LinkKind.SAME, pid=issn_l))
    issns = _issns(model)
    links.extend(Link(kind=LinkKind.SAME, pid=issn) for issn in issns)
    openalex = Pid.of("openalex", _value(model, "openalexId"))
    if openalex is not None:
        links.append(Link(kind=LinkKind.SAME, pid=openalex))
    country = _value(model, "cc")
    codes = (_value(model, "langCodes") or "").split()
    languages = sorted({code for code in codes if _ISO_CODE.match(code)})
    homepage = _value(model, "homepage")
    facts = VenueFacts(
        name=_value(model, "itemLabel"),
        issn_l=issn_l.value if issn_l is not None else None,
        issns=[pid.value for pid in issns] or None,
        publisher=_value(model, "publisherLabel"),
        country=country if country is not None and _ISO_CODE.match(country) else None,
        homepage=homepage,
        languages=languages or None,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=qid.value if qid is not None else (_qid(model) or ""),
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )


__all__ = ["SOURCE", "wikidata_venue"]
