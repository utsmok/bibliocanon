"""NIH RePORTER project records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.nihreporter.models import Project

from bibliocanon.model import (
    Amount,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
)
from bibliocanon.project import ProjectFacts, award_code, award_pid
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

from ._shared import dates, person

SOURCE = "nihreporter"


def _record_id(model: Project) -> str:
    if model.appl_id is None:
        raise ValueError(
            f"NIH RePORTER project without an appl_id: {model.project_num}"
        )
    return str(model.appl_id)


def _core_code(model: Project) -> str | None:
    """The core project number: the code every application of one grant shares."""
    return model.core_project_num or model.project_num


def _links(model: Project) -> list[Link]:
    """The ``award`` pid of the core project number is ``same``."""
    code = _core_code(model)
    pid = award_pid("NIH", code)
    return [] if pid is None else [Link(kind=LinkKind.SAME, pid=pid)]


def _date(value: datetime | None) -> PartialDate | None:
    if value is None:
        return None
    return PartialDate(year=value.year, month=value.month, day=value.day)


def _funder(model: Project) -> OrgRef | None:
    if model.agency_ic_admin is None:
        return None
    return OrgRef(name=clean_text(model.agency_ic_admin.name))


def _investigators(model: Project) -> list[PersonRef] | None:
    found = [
        investigator
        for entry in model.principal_investigators
        if (investigator := person(name=entry.full_name or None)) is not None
    ]
    return found or None


def _participants(model: Project) -> list[OrgRef] | None:
    if model.organization is None:
        return None
    name = clean_text(model.organization.org_name)
    return None if name is None else [OrgRef(name=name)]


def _keywords(model: Project) -> list[str] | None:
    keywords: list[str] = []
    for raw in model.terms, model.pref_terms:
        for term in (raw or "").split(";"):
            cleaned = term.strip().strip("<>").strip()
            if cleaned:
                keywords.append(cleaned)
    return list(dict.fromkeys(keywords)) or None


def _amount(model: Project) -> Amount | None:
    """The application's awarded sum; one per fiscal year, never summed."""
    if model.award_amount is None:
        return None
    return Amount(value=float(model.award_amount), currency="USD")


def to_record(
    model: Project, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one NIH RePORTER application to a :class:`SourceRecord`."""
    code = _core_code(model)
    start, end = dates(_date(model.project_start_date), _date(model.project_end_date))
    facts = ProjectFacts(
        title=clean_text(model.project_title),
        code=award_code("NIH", code) if code else None,
        funder=_funder(model),
        programme=clean_text(model.funding_mechanism),
        start=start,
        end=end,
        amount=_amount(model),
        investigators=_investigators(model),
        participants=_participants(model),
        abstract=clean_text(model.abstract_text),
        keywords=_keywords(model),
        url=model.project_detail_url,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
