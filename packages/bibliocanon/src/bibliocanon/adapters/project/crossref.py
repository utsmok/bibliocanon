"""Crossref grant records as :class:`~bibliocanon.record.SourceRecord`.

Grant DOIs (``10.3030/856619`` and friends) are Crossref works of type
``grant``. Registration agencies deposit little beyond the DOI itself: the
European Commission's records carry no title, funder, or amount. The
adapter maps what a record has and leaves the rest to the other sources.
"""

from __future__ import annotations

from datetime import datetime

from bibliocanon.model import (
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
)
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import award_key, clean_text
from bibliofabric.crossref.models import Work
from bibliofabric.crossref.models.base import Contributor, CrossrefDate

from ._shared import award_link

SOURCE = "crossref"


def _record_id(work: Work) -> str:
    doi = Pid.of("doi", work.doi)
    if doi is None:
        raise ValueError(f"Crossref grant without a DOI: {work.url}")
    return doi.value


def _links(work: Work) -> list[Link]:
    """The grant DOI and, when the record names funder and award, the ``award`` pid."""
    links: dict[tuple[str, str], Link] = {}
    if (doi := Pid.of("doi", work.doi)) is not None:
        links[("doi", doi.value)] = Link(kind=LinkKind.SAME, pid=doi)
    for funder in work.funder:
        for award in funder.award:
            if award_key(award) is None:
                continue
            link = award_link(fundref=funder.doi, name=funder.name, code=award)
            if link is not None:
                links.setdefault(("award", link.pid.value), link)
    return list(links.values())


def _date(date: CrossrefDate | None) -> PartialDate | None:
    if date is None or not date.date_parts:
        return None
    return PartialDate.from_parts([*date.date_parts[0], None])


def _funder(work: Work) -> OrgRef | None:
    name = next(
        (clean_text(funder.name) for funder in work.funder if funder.name), None
    )
    return None if name is None else OrgRef(name=name)


def _contributor(contributor: Contributor) -> PersonRef | None:
    name = " ".join(
        part for part in (contributor.given, contributor.family) if part
    ) or clean_text(contributor.name)
    if name is None:
        return None
    orcid = Pid.of("orcid", contributor.orcid)
    return PersonRef(
        name=name,
        given=clean_text(contributor.given),
        family=clean_text(contributor.family),
        orcid=orcid.value if orcid is not None else None,
    )


def _investigators(work: Work) -> list[PersonRef] | None:
    found = [
        investigator
        for contributor in work.author
        if (investigator := _contributor(contributor)) is not None
    ]
    return found or None


def _code(work: Work) -> str | None:
    """The first award number a funder entry carries."""
    for funder in work.funder:
        for award in funder.award:
            if award_key(award) is not None:
                return award
    return None


def _url(work: Work) -> str | None:
    if work.resource is None or work.resource.primary is None:
        return None
    return work.resource.primary.url


def to_record(
    model: Work, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Crossref grant work to a :class:`SourceRecord`."""
    facts = ProjectFacts(
        title=clean_text(model.primary_title),
        code=_code(model),
        funder=_funder(model),
        start=_date(model.issued),
        investigators=_investigators(model),
        url=_url(model),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
