"""UKRI Gateway to Research project records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from bibliofabric.ukrigtr.models.common import TopicCategory
from bibliofabric.ukrigtr.models.records import Fund, Organisation, Person, Project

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
from bibliocanon.vocab import award_key, clean_text

from ._shared import dates, person

SOURCE = "ukrigtr"


@dataclass(frozen=True)
class GtrProject:
    """A GtR project with its sub-route records, which the project routes
    serve separately from the search hit."""

    project: Project
    funds: list[Fund]
    persons: list[Person]
    organisations: list[Organisation]


def _record_id(project: Project) -> str:
    if not project.id:
        raise ValueError(f"GtR project without an id: {project.title}")
    return project.id


def _grant_references(project: Project) -> list[str]:
    """The grant references the record carries (``identifiers.identifier``)."""
    if project.identifiers is None:
        return []
    values = [
        entry.value
        for entry in project.identifiers.identifier
        if entry.value is not None and award_key(entry.value) is not None
    ]
    return list(dict.fromkeys(values))


def _links(project: Project) -> list[Link]:
    """The ``award`` pid and the GtR id of the project are ``same``."""
    links: dict[tuple[str, str], Link] = {}
    for reference in _grant_references(project):
        if (pid := award_pid("UKRI", reference)) is not None:
            links.setdefault(("award", pid.value), Link(kind=LinkKind.SAME, pid=pid))
    if (pid := Pid.of("gtr", project.id)) is not None:
        links.setdefault(("gtr", pid.value), Link(kind=LinkKind.SAME, pid=pid))
    return list(links.values())


def _date(epoch_ms: int | None) -> PartialDate | None:
    if epoch_ms is None:
        return None
    moment = datetime.fromtimestamp(epoch_ms / 1000, tz=UTC)
    return PartialDate(year=moment.year, month=moment.month, day=moment.day)


def _project_dates(
    project: Project, funds: list[Fund]
) -> tuple[PartialDate | None, PartialDate | None]:
    start, end = _date(project.start), _date(project.end)
    if start is None or end is None:
        dated = sorted(
            (fund for fund in funds if fund.start is not None),
            key=lambda f: f.start or 0,
        )
        if dated:
            start = start or _date(dated[0].start)
            end = end or _date(dated[-1].end)
    return dates(start, end)


def _amount(funds: list[Fund]) -> Amount | None:
    """The latest fund value; GtR reports actual income per year, never a total."""
    dated = sorted(
        (fund for fund in funds if fund.value_pounds is not None),
        key=lambda fund: fund.start or 0,
    )
    if not dated:
        return None
    money = dated[-1].value_pounds
    assert money is not None
    currency = (money.currency_code or "").strip().upper()
    if not currency or money.amount is None:
        return None
    return Amount(value=float(money.amount), currency=currency)


def _investigators(persons: list[Person]) -> list[PersonRef] | None:
    found = [
        investigator
        for entry in persons
        if (
            investigator := person(
                given=entry.first_name,
                family=entry.surname,
                name=" ".join(
                    part
                    for part in (entry.first_name, entry.other_names, entry.surname)
                    if part
                )
                or None,
                orcid=entry.orcid_id,
            )
        )
        is not None
    ]
    unique = list({entry.name: entry for entry in found}.values())
    return unique or None


def _participants(organisations: list[Organisation]) -> list[OrgRef] | None:
    found: dict[str, OrgRef] = {}
    for entry in organisations:
        name = clean_text(entry.name)
        if name is None:
            continue
        found.setdefault(name, OrgRef(name=name))
    return list(found.values()) or None


def _topics(project: Project) -> list[Topic] | None:
    """The research topics and subjects, typed as ``ukri-topic``/``ukri-subject``."""
    entries: list[tuple[str, list[TopicCategory]]] = [
        (
            "ukri-topic",
            project.research_topics.research_topic
            if project.research_topics is not None
            else [],
        ),
        (
            "ukri-subject",
            project.research_subjects.research_subject
            if project.research_subjects is not None
            else [],
        ),
    ]
    topics: dict[tuple[str, str], Topic] = {}
    for scheme, list_ in entries:
        for entry in list_:
            name = clean_text(entry.text)
            if name is None:
                continue
            topics.setdefault(
                (scheme, name.casefold()),
                Topic(name=name, scheme=scheme, id=entry.id),
            )
    return list(topics.values()) or None


def to_record(
    model: GtrProject, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one GtR project with its funds, persons, and organisations."""
    project = model.project
    references = _grant_references(project)
    start, end = _project_dates(project, model.funds)
    facts = ProjectFacts(
        title=clean_text(project.title),
        code=references[0] if references else None,
        funder=None
        if project.lead_funder is None
        else OrgRef(name=clean_text(project.lead_funder)),
        programme=clean_text(project.grant_category),
        start=start,
        end=end,
        amount=_amount(model.funds),
        investigators=_investigators(model.persons),
        participants=_participants(model.organisations),
        abstract=clean_text(project.abstract_text),
        topics=_topics(project),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(project),
        fetched_at=fetched_at,
        links=_links(project),
        facts=facts,
        response_id=response_id,
    )
