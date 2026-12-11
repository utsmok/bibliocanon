"""NSF Award Search records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import date, datetime

from bibliofabric.nsfawards.models import Award

from bibliocanon.model import (
    Amount,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
)
from bibliocanon.project import ProjectFacts, award_pid
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

from ._shared import dates, person

SOURCE = "nsfawards"


def _record_id(model: Award) -> str:
    if not model.id:
        raise ValueError(f"NSF award without an id: {model.title}")
    return model.id


def _links(model: Award) -> list[Link]:
    """The ``award`` pid of the NSF award id is ``same``."""
    pid = award_pid("NSF", model.id)
    return [] if pid is None else [Link(kind=LinkKind.SAME, pid=pid)]


def _date(value: date | None) -> PartialDate | None:
    if value is None:
        return None
    return PartialDate(year=value.year, month=value.month, day=value.day)


def _investigators(model: Award) -> list[PersonRef] | None:
    found = [
        investigator
        for name in (model.pd_pi_name, *model.pi, *model.co_pd_pi)
        if (investigator := person(name=name)) is not None
    ]
    if not found and (model.pi_first_name or model.pi_last_name):
        investigator = person(
            given=model.pi_first_name,
            family=model.pi_last_name,
            name=" ".join(
                part
                for part in (
                    model.pi_first_name,
                    model.pi_middle_initial,
                    model.pi_last_name,
                )
                if part
            ),
        )
        if investigator is not None:
            found.append(investigator)
    unique = list({entry.name: entry for entry in found}.values())
    return unique or None


def _programme(model: Award) -> str | None:
    return clean_text(model.fund_program_name) or (
        clean_text(model.primary_program[0]) if model.primary_program else None
    )


def _keywords(model: Award) -> list[str] | None:
    """The NSF program element the award runs under (``program``)."""
    program = clean_text(model.program)
    return [program] if program else None


def _amount(model: Award) -> Amount | None:
    """The estimated total of the award; the obligated sum is a different kind."""
    value = model.estimated_total_amt
    if value is None:
        value = model.funds_obligated_amt
    if value is None:
        return None
    return Amount(value=float(value), currency="USD")


def to_record(
    model: Award, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one NSF award to a :class:`SourceRecord`."""
    start, end = dates(
        _date(model.start_date or model.amendment_date), _date(model.exp_date)
    )
    facts = ProjectFacts(
        title=clean_text(model.title),
        code=model.id,
        funder=OrgRef(name="National Science Foundation"),
        programme=_programme(model),
        start=start,
        end=end,
        amount=_amount(model),
        investigators=_investigators(model),
        participants=None
        if clean_text(model.awardee_name) is None
        else [OrgRef(name=clean_text(model.awardee_name))],
        abstract=clean_text(model.abstract_text),
        keywords=_keywords(model),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
