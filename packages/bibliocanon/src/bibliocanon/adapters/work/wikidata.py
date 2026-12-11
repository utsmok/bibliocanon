"""Wikidata SPARQL rows as :class:`~bibliocanon.record.SourceRecord`.

The QID lookup answers one row per queried work item, carrying the DOI
(P356), the PMID (P698), the PMCID (P932), the arXiv id (P818), and the
OpenAlex id (P10283), space-separated by ``GROUP_CONCAT`` when an item
holds several of one kind. The record keys on the item's QID, links every
id it found, and carries the item label as the title, so the resolver asks
the work sources for the linked ids in the next round.
"""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.sparql import SparqlBinding, SparqlBindingValue

from bibliocanon.model import Link, LinkKind, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text
from bibliocanon.work import WorkFacts

SOURCE = "wikidata"

_ENTITY = re.compile(r"(Q\d+)$")

#: Space-separated ``GROUP_CONCAT`` bindings and the scheme each names.
_BINDINGS: tuple[tuple[str, str], ...] = (
    ("dois", "doi"),
    ("pmids", "pmid"),
    ("pmcids", "pmcid"),
    ("arxivs", "arxiv"),
    ("openalexs", "openalex"),
)


def _value(row: SparqlBinding, name: str) -> str | None:
    """The value of one variable, or ``None`` when the row leaves it unbound."""
    bound: SparqlBindingValue | None = row.get(name)
    return bound.value if bound is not None else None


def to_record(
    model: SparqlBinding, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Wikidata result row to a record keyed by the item's QID."""
    item = _value(model, "item")
    match = _ENTITY.search(item) if item else None
    qid = Pid.of("wikidata", match[1]) if match else None
    links: list[Link] = []
    if qid is not None:
        links.append(Link(kind=LinkKind.SAME, pid=qid))
    for binding, scheme in _BINDINGS:
        links.extend(
            Link(kind=LinkKind.SAME, pid=pid)
            for raw in (_value(model, binding) or "").split()
            if (pid := Pid.of(scheme, raw)) is not None
        )
    return SourceRecord(
        source=SOURCE,
        record_id=qid.value if qid is not None else (match[1] if match else ""),
        fetched_at=fetched_at,
        links=links,
        facts=WorkFacts(title=clean_text(_value(model, "itemLabel"))),
        response_id=response_id,
    )


__all__ = ["SOURCE", "to_record"]
