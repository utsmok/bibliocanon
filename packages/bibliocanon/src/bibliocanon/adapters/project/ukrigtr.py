"""UKRI Gateway to Research award records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.ukrigtr.models.v3 import V3Award

from bibliocanon.model import (
    Amount,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    Topic,
)
from bibliocanon.project import ProjectFacts, award_pid
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

from ._shared import person

SOURCE = "ukrigtr"

#: v3 classification types map onto the two topic schemes the fusion uses.
TOPIC_SCHEMES = {"ResearchTopic": "ukri-topic", "SubjectArea": "ukri-subject"}


def _grant_references(award: V3Award) -> list[str]:
    """The grant references the record carries (``grantRefNumber``)."""
    reference = clean_text(award.grant_ref_number)
    return [reference] if reference else []


def _record_id(award: V3Award) -> str:
    if not award.id:
        raise ValueError(f"GtR award without an id: {award.project_title}")
    return award.id


def _links(award: V3Award) -> list[Link]:
    """The ``award`` pid and the GtR id of the award are ``same``."""
    links: dict[tuple[str, str], Link] = {}
    for reference in _grant_references(award):
        if (pid := award_pid("UKRI", reference)) is not None:
            links.setdefault(("award", pid.value), Link(kind=LinkKind.SAME, pid=pid))
    if (pid := Pid.of("gtr", award.id)) is not None:
        links.setdefault(("gtr", pid.value), Link(kind=LinkKind.SAME, pid=pid))
    return list(links.values())


def _date(moment: datetime | None) -> PartialDate | None:
    if moment is None:
        return None
    return PartialDate(year=moment.year, month=moment.month, day=moment.day)


def _amount(award: V3Award) -> Amount | None:
    """The total grant value; GtR amounts are pounds, so the currency is GBP."""
    if award.total_grant_value is None:
        return None
    return Amount(value=float(award.total_grant_value), currency="GBP")


def _investigators(award: V3Award) -> list[PersonRef] | None:
    found = [
        investigator
        for link in award.links
        if (linked := link.person) is not None
        and (
            investigator := person(
                given=linked.first_name,
                family=linked.surname,
                name=linked.preferred_name,
            )
        )
        is not None
    ]
    unique = list({entry.name: entry for entry in found}.values())
    return unique or None


def _participants(award: V3Award) -> list[OrgRef] | None:
    found: dict[str, OrgRef] = {}
    for link in award.links:
        name = clean_text(link.organisation.name) if link.organisation else None
        if name is None:
            continue
        found.setdefault(name, OrgRef(name=name))
    return list(found.values()) or None


def _topics(award: V3Award) -> list[Topic] | None:
    """The award classifications, typed as ``ukri-topic``/``ukri-subject``."""
    topics: dict[tuple[str, str], Topic] = {}
    for entry in award.classifications:
        name = clean_text(entry.classification_text)
        scheme = TOPIC_SCHEMES.get(entry.type or "")
        if name is None or scheme is None:
            continue
        topics.setdefault(
            (scheme, name.casefold()),
            Topic(name=name, scheme=scheme, id=entry.id),
        )
    return list(topics.values()) or None


def to_record(
    model: V3Award, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one GTR-3 award; the detail record merges its linked entities."""
    references = _grant_references(model)
    start, end = _date(model.start_date), _date(model.end_date)
    facts = ProjectFacts(
        title=clean_text(model.project_title),
        code=references[0] if references else None,
        funder=None
        if model.funding_org_long_name is None and model.funding_org_name is None
        else OrgRef(
            name=clean_text(model.funding_org_long_name or model.funding_org_name)
        ),
        programme=clean_text(model.grant_category),
        start=start,
        end=end,
        amount=_amount(model),
        investigators=_investigators(model),
        participants=_participants(model),
        abstract=clean_text(
            model.project_additional_data.abstract_text
            if model.project_additional_data is not None
            else None
        ),
        topics=_topics(model),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
