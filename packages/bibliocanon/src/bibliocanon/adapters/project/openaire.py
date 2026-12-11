"""OpenAIRE project records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.openaire.models.project import Project

from bibliocanon.model import (
    Amount,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    Pid,
)
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

from ._shared import award_link, dates

SOURCE = "openaire"


def _record_id(model: Project) -> str:
    if not model.id:
        raise ValueError(f"OpenAIRE project without an id: {model.title}")
    return model.id


def _links(model: Project) -> list[Link]:
    """The OpenAIRE id and the ``award`` id of the project are ``same``."""
    links: dict[tuple[str, str], Link] = {}
    if (pid := Pid.of("openaire", model.id)) is not None:
        links[("openaire", pid.value)] = Link(kind=LinkKind.SAME, pid=pid)
    for funding in model.fundings:
        link = award_link(
            name=funding.short_name or None,
            code=model.code,
        ) or award_link(name=funding.name or None, code=model.code)
        if link is not None:
            links.setdefault(("award", link.pid.value), link)
    return list(links.values())


def _funder(model: Project) -> OrgRef | None:
    """The funder of the first funding entry that carries a name."""
    for funding in model.fundings:
        if name := clean_text(funding.name):
            return OrgRef(name=name)
    return None


def _programme(model: Project) -> str | None:
    """The call, else the funding stream description."""
    if call := clean_text(model.call_identifier):
        return call
    for funding in model.fundings:
        if stream := clean_text(funding.funding_stream.description):
            return stream
    return None


def _amount(model: Project) -> Amount | None:
    """The granted sum in the stated currency; ``None`` without a currency."""
    currency = model.granted.currency.strip().upper()
    value = model.granted.funded_amount
    if value is None:
        value = model.granted.total_cost
    if not currency or value is None:
        return None
    return Amount(value=value, currency=currency)


def _keywords(model: Project) -> list[str] | None:
    keywords = [
        keyword for subject in model.subjects if (keyword := clean_text(subject))
    ]
    return list(dict.fromkeys(keywords)) or None


def _participants(model: Project) -> list[OrgRef] | None:
    """The participant organizations of the ``hasParticipant`` links."""
    found: dict[tuple[str | None, str | None], OrgRef] = {}
    for link in model.links:
        if link.header.relationClass != "hasParticipant":
            continue
        name = clean_text(link.legalname)
        ror = next(
            (
                pid.value
                for entry in link.pid
                if entry.type_code.upper() == "ROR"
                and (pid := Pid.of("ror", entry.value)) is not None
            ),
            None,
        )
        if name is None and ror is None:
            continue
        country = link.country.code or None
        found.setdefault((name, ror), OrgRef(name=name, ror=ror, country=country))
    return list(found.values()) or None


def to_record(
    model: Project, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAIRE project to a :class:`SourceRecord`."""
    start, end = dates(
        PartialDate.parse(model.start_date), PartialDate.parse(model.end_date)
    )
    facts = ProjectFacts(
        title=clean_text(model.title) or None,
        acronym=clean_text(model.acronym) or None,
        code=clean_text(model.code),
        funder=_funder(model),
        programme=_programme(model),
        start=start,
        end=end,
        amount=_amount(model),
        abstract=clean_text(model.summary) or None,
        keywords=_keywords(model),
        participants=_participants(model),
        url=model.website_url,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
