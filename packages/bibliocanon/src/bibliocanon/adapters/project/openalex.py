"""OpenAlex award records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.openalex.models.award import Award

from bibliocanon.model import (
    Amount,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
)
from bibliocanon.project import ProjectFacts, ProjectMetrics
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

from ._shared import award_link, dates, org, person

SOURCE = "openalex"


def _record_id(model: Award) -> str:
    pid = Pid.of("openalex", model.id)
    if pid is None:
        raise ValueError(f"OpenAlex award without an id: {model.display_name}")
    return pid.value


def _links(model: Award) -> list[Link]:
    """The OpenAlex id, the ``award`` id, and the grant DOI are ``same``."""
    links: dict[tuple[str, str], Link] = {}
    if (pid := Pid.of("openalex", model.id)) is not None:
        links[("openalex", pid.value)] = Link(kind=LinkKind.SAME, pid=pid)
    funder = model.funder
    link = None
    if funder is not None:
        link = award_link(
            fundref=funder.doi,
            ror=funder.ror,
            name=funder.display_name,
            code=model.funder_award_id,
        )
    if link is not None:
        links.setdefault(("award", link.pid.value), link)
    if (doi := Pid.of("doi", model.doi)) is not None:
        links.setdefault(("doi", doi.value), Link(kind=LinkKind.SAME, pid=doi))
    return list(links.values())


def _funder(model: Award) -> OrgRef | None:
    if model.funder is None:
        return None
    return org(model.funder.display_name, model.funder.ror)


def _investigator(entry) -> PersonRef | None:  # noqa: ANN001 - client model
    return person(
        given=entry.given_name,
        family=entry.family_name,
        name=entry.author.display_name if entry.author is not None else None,
        orcid=entry.orcid,
    )


def _investigators(model: Award) -> list[PersonRef] | None:
    found: list[PersonRef] = []
    for entry in (
        model.lead_investigator,
        model.co_lead_investigator,
        *model.investigators,
    ):
        if entry is None:
            continue
        if (investigator := _investigator(entry)) is not None:
            found.append(investigator)
    unique = list({investigator.name: investigator for investigator in found}.values())
    return unique or None


def _participants(model: Award) -> list[OrgRef] | None:
    found: dict[tuple[str | None, str | None], OrgRef] = {}
    entries = [*model.recipients, *model.institution_awarded]
    for entry in entries:
        name = clean_text(entry.display_name)
        ror = None
        raw = getattr(entry, "ror", None)
        if raw is not None and (pid := Pid.of("ror", raw)) is not None:
            ror = pid.value
        if name is None and ror is None:
            continue
        found.setdefault((name, ror), OrgRef(name=name, ror=ror))
    return list(found.values()) or None


def _keywords(model: Award) -> list[str] | None:
    keywords = [
        keyword
        for keyword in (clean_text(entry.display_name) for entry in model.keywords)
        if keyword
    ]
    return list(dict.fromkeys(keywords)) or None


def _amount(model: Award) -> Amount | None:
    if model.amount is None or not model.currency:
        return None
    return Amount(value=model.amount, currency=model.currency.strip().upper())


def _amount_usd(model: Award) -> Amount | None:
    """The sum converted to US dollars, when the funder or OpenAlex converts it."""
    if model.amount_usd is None:
        return None
    return Amount(value=model.amount_usd, currency="USD")


def to_record(
    model: Award, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex award to a :class:`SourceRecord`."""
    start, end = dates(
        PartialDate.parse(model.start_date), PartialDate.parse(model.end_date)
    )
    facts = ProjectFacts(
        title=clean_text(model.display_name),
        code=clean_text(model.funder_award_id),
        funder=_funder(model),
        programme=clean_text(model.funder_scheme),
        start=start,
        end=end,
        amount=_amount(model),
        amount_usd=_amount_usd(model),
        investigators=_investigators(model),
        participants=_participants(model),
        abstract=clean_text(model.description),
        keywords=_keywords(model),
        url=model.landing_page_url,
        metrics=ProjectMetrics(works_count=model.funded_outputs_count),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
