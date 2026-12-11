"""Wikidata person items as :class:`~bibliocanon.model.SourceRecord`.

One SPARQL query returns several rows per item (one per employer, id value,
and statement the query touches), so the fetch step groups the rows of one
item into a :class:`WikidataPerson` and hands that to :func:`to_record`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from bibliocanon.model import (
    Affiliation,
    Link,
    LinkKind,
    OrgRef,
    Pid,
)
from bibliocanon.person import PersonFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text
from bibliofabric.sparql import SparqlBinding

SOURCE = "wikidata"

_ENTITY_PREFIX = "http://www.wikidata.org/entity/"


def _pid(scheme: str, raw: str) -> Pid | None:
    """Normalize and shape-check one identifier value."""
    return Pid.of(scheme, raw.strip())


def _text(row: SparqlBinding, name: str) -> str | None:
    value = row.get(name)
    return value.value if value is not None else None


def _qid(row: SparqlBinding, name: str) -> str | None:
    raw = _text(row, name)
    if raw is None or not raw.startswith(_ENTITY_PREFIX):
        return None
    return raw[len(_ENTITY_PREFIX) :]


@dataclass
class WikidataPerson:
    """The rows of one Wikidata item that carries a person."""

    qid: str
    label: str | None = None
    given: str | None = None
    family: str | None = None
    orcids: list[str] = field(default_factory=list)
    isnis: list[str] = field(default_factory=list)
    viafs: list[str] = field(default_factory=list)
    gnds: list[str] = field(default_factory=list)
    scopus_ids: list[str] = field(default_factory=list)
    employers: list[OrgRef] = field(default_factory=list)


def person_from_rows(rows: Sequence[SparqlBinding]) -> WikidataPerson | None:
    """Merge the rows of one item; ``None`` when no row names an item."""
    merged: WikidataPerson | None = None
    for row in rows:
        qid = _qid(row, "item")
        if qid is None:
            continue
        if merged is None:
            merged = WikidataPerson(qid=qid)
        merged.label = merged.label or clean_text(_text(row, "itemLabel"))
        merged.given = merged.given or clean_text(_text(row, "givenLabel"))
        merged.family = merged.family or clean_text(_text(row, "familyLabel"))
        for name, target in (
            ("orcid", merged.orcids),
            ("isni", merged.isnis),
            ("viaf", merged.viafs),
            ("gnd", merged.gnds),
            ("scopus", merged.scopus_ids),
        ):
            value = _text(row, name)
            if value and value not in target:
                target.append(value)
        if _qid(row, "employer") is not None:
            ror_pid = Pid.of("ror", _text(row, "ror"))
            employer = OrgRef(
                name=clean_text(_text(row, "employerLabel")),
                ror=ror_pid.value if ror_pid is not None else None,
            )
            if (employer.name or employer.ror) and employer not in merged.employers:
                merged.employers.append(employer)
    return merged


def _same(scheme: str, values: list[str]) -> list[Link]:
    return [
        Link(kind=LinkKind.SAME, pid=pid)
        for raw in values
        if (pid := _pid(scheme, raw)) is not None
    ]


def to_record(
    model: WikidataPerson, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Wikidata item to a :class:`SourceRecord`."""
    links = [Link(kind=LinkKind.SAME, pid=Pid(scheme="wikidata", value=model.qid))]
    links.extend(_same("orcid", model.orcids))
    links.extend(_same("isni", model.isnis))
    links.extend(_same("viaf", model.viafs))
    links.extend(_same("gnd", model.gnds))
    links.extend(_same("scopus", model.scopus_ids))
    return SourceRecord(
        source=SOURCE,
        record_id=model.qid,
        fetched_at=fetched_at,
        links=links,
        facts=PersonFacts(
            name=model.label,
            given=model.given,
            family=model.family,
            affiliations=[
                Affiliation(org=employer, relation="employment")
                for employer in model.employers
            ]
            or None,
        ),
        response_id=response_id,
    )
