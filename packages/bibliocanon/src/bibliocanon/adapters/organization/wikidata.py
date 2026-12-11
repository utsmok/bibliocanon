"""Wikidata organization items as :class:`~bibliocanon.model.SourceRecord`.

The source fetches items by ROR id (P6782) with one SPARQL ``VALUES``
query, so the adapter takes one row per organization: a plain mapping of
the selected variables, already reduced to a QID instead of an entity URL.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ...model import Link, LinkKind, PartialDate, Pid
from ...organization import OrganizationFacts, OrgType, split_acronyms
from ...record import SourceRecord
from .ror import fundref_pid, isni_pid

SOURCE = "wikidata"


class Row(BaseModel):
    """One SPARQL result row for one ROR id."""

    model_config = ConfigDict(extra="allow")

    ror: str
    item: str
    """The QID (``Q129724``), not the entity URL."""
    official: str | None = None
    """Official name (P1448)."""
    label: str | None = Field(default=None, alias="itemLabel")
    """English label of the item (the ``?itemLabel`` binding)."""
    short: str | None = None
    """Abbreviation (P1813)."""
    country: str | None = None
    """ISO 3166-1 alpha-2 code, resolved from P17 through P297."""
    isni: str | None = None
    grid: str | None = None
    fundref: list[str] = []
    lei: str | None = None
    inception: str | None = None
    website: str | None = None
    lat: float | None = None
    """The latitude of the coordinates (P625), when the query binds them."""
    lng: float | None = None


def row_of(raw: dict[str, Any]) -> Row:
    """Validate one captured SPARQL row."""
    return Row.model_validate(raw)


def _same_links(model: Row) -> list[Link]:
    """Every identifier on the item names the organization itself."""
    links = [
        pid
        for pid in (
            Pid.of("wikidata", model.item),
            Pid.of("ror", model.ror),
            isni_pid(model.isni) if model.isni else None,
            Pid.of("grid", model.grid) if model.grid else None,
            *(fundref_pid(value) for value in dict.fromkeys(model.fundref)),
            Pid.of("lei", model.lei) if model.lei else None,
        )
        if pid is not None
    ]
    return [Link(kind=LinkKind.SAME, pid=pid) for pid in links]


def to_record(
    model: Row, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Wikidata row to a :class:`SourceRecord`."""
    qid = Pid.of("wikidata", model.item)
    if qid is None:
        raise ValueError(f"Wikidata row without a QID: {model.ror}")
    name = model.official or model.label
    other_names = [
        value for value in (model.label, model.official) if value and value != name
    ]
    acronyms, short_names = split_acronyms(
        [model.short] if model.short else [], names=[name, *other_names]
    )
    other_names = list(dict.fromkeys([*other_names, *short_names]))
    fundrefs = [
        pid.value
        for pid in (fundref_pid(v) for v in dict.fromkeys(model.fundref))
        if pid
    ]
    inception = PartialDate.parse(model.inception) if model.inception else None
    facts = OrganizationFacts(
        name=name,
        other_names=other_names or None,
        acronyms=acronyms or None,
        types=[OrgType.FUNDER] if fundrefs else None,
        funder=True if fundrefs else None,
        country=model.country,
        latitude=model.lat,
        longitude=model.lng,
        website=model.website,
        urls=[model.website] if model.website else None,
        established=inception.year if inception else None,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=qid.value,
        fetched_at=fetched_at,
        links=_same_links(model),
        facts=facts,
        response_id=response_id,
    )
