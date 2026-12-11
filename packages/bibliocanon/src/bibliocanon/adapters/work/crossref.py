"""Crossref work records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliocanon.model import (
    Funding,
    License,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    VenueRef,
)
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import award_key, clean_text, language_of, license_of
from bibliocanon.work import SourceMetrics, WorkFacts, WorkType
from bibliofabric.crossref.models import Work
from bibliofabric.crossref.models.base import Affiliation, Contributor, CrossrefDate

SOURCE = "crossref"

VERSION_RELATIONS = ("has-preprint", "is-preprint-of", "has-version", "is-version-of")
PART_RELATIONS = ("is-part-of", "has-part")
SUPPLEMENT_RELATIONS = ("is-supplement-to", "is-supplemented-by", "has-supplement")

TYPES: dict[str, WorkType] = {
    "journal-article": WorkType.ARTICLE,
    "proceedings-article": WorkType.PROCEEDINGS_ARTICLE,
    "book-chapter": WorkType.CHAPTER,
    "book": WorkType.BOOK,
    "monograph": WorkType.BOOK,
    "edited-book": WorkType.BOOK,
    "reference-book": WorkType.BOOK,
    "proceedings": WorkType.PROCEEDINGS,
    "posted-content": WorkType.PREPRINT,
    "dissertation": WorkType.DISSERTATION,
    "dataset": WorkType.DATASET,
    "report": WorkType.REPORT,
    "report-component": WorkType.REPORT,
    "peer-review": WorkType.PEER_REVIEW,
    "editorial": WorkType.EDITORIAL,
    "letter": WorkType.LETTER,
    "erratum": WorkType.ERRATUM,
    "journal": WorkType.OTHER,
    "standard": WorkType.OTHER,
    "component": WorkType.OTHER,
    "other": WorkType.OTHER,
}


def _link_kind(relation: str) -> LinkKind:
    """The kind for one Crossref relation name; unknown names stay ``related``."""
    if relation in VERSION_RELATIONS:
        return LinkKind.VERSION
    if relation in PART_RELATIONS:
        return LinkKind.PART
    if relation in SUPPLEMENT_RELATIONS:
        return LinkKind.SUPPLEMENT
    return LinkKind.RELATED


def _links(work: Work) -> list[Link]:
    """The record's own DOI is ``same``; every relation target is typed by name."""
    links: dict[tuple[str, str, str | None], Link] = {}
    if (doi := Pid.of("doi", work.doi)) is not None:
        links[("doi", doi.value, None)] = Link(kind=LinkKind.SAME, pid=doi)
    for relation, targets in (work.relation or {}).items():
        for target in targets:
            pid = Pid.of((target.id_type or "").lower(), target.id)
            if pid is None:
                continue
            kind = _link_kind(relation)
            links.setdefault(
                (pid.scheme, pid.value, relation),
                Link(kind=kind, pid=pid, relation=relation),
            )
    return list(links.values())


def _record_id(work: Work) -> str:
    doi = Pid.of("doi", work.doi)
    if doi is None:
        raise ValueError(f"Crossref work without a DOI: {work.url}")
    return doi.value


def _date(date: CrossrefDate | None) -> PartialDate | None:
    if date is None or not date.date_parts:
        return None
    return PartialDate.from_parts([*date.date_parts[0], None])


def _venue(work: Work) -> VenueRef | None:
    name = clean_text(work.container_title[0] if work.container_title else None)
    issns = [pid.value for raw in work.issn if (pid := Pid.of("issn", raw)) is not None]
    if name is None and not issns:
        return None
    return VenueRef(name=name, issns=issns)


def _author(contributor: Contributor) -> PersonRef | None:
    given, family = contributor.given, contributor.family
    if not family and not given and contributor.name:
        given, family = None, None
        name = clean_text(contributor.name)
    else:
        name = " ".join(part for part in (given, family) if part) or None
    if name is None:
        return None
    affiliations = [
        org
        for affiliation in contributor.affiliation
        if (org := _org(affiliation)) is not None
    ]
    orcid = Pid.of("orcid", contributor.orcid)
    return PersonRef(
        name=name,
        given=given,
        family=family,
        orcid=orcid.value if orcid is not None else None,
        affiliations=affiliations,
    )


def _org(affiliation: Affiliation) -> OrgRef | None:
    name = clean_text(affiliation.name)
    ror = next(
        (
            Pid.of("ror", identifier.id)
            for identifier in affiliation.ids
            if (identifier.id_type or "").upper() == "ROR"
        ),
        None,
    )
    if name is None and ror is None:
        return None
    return OrgRef(name=name, ror=ror.value if ror is not None else None)


def _licenses(work: Work) -> list[License] | None:
    licenses: dict[str, License] = {}
    for entry in work.license:
        license = license_of(entry.url)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _funding(work: Work) -> list[Funding] | None:
    funding: dict[tuple[str | None, str | None], Funding] = {}
    for funder in work.funder:
        fundref = Pid.of("doi", funder.doi)
        awards = funder.award or [None]
        for award in awards:
            if award is not None and award_key(award) is None:
                continue
            key = (clean_text(funder.name), award)
            funding.setdefault(
                key,
                Funding(
                    funder_name=key[0],
                    funder_ids=[fundref] if fundref is not None else [],
                    award=award,
                ),
            )
    return list(funding.values()) or None


def to_record(
    model: Work, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Crossref work to a :class:`SourceRecord`."""
    retracted = True if model.is_retracted else None
    facts = WorkFacts(
        title=clean_text(model.primary_title),
        subtitle=clean_text(model.subtitle[0] if model.subtitle else None),
        type=TYPES.get(model.type or "", WorkType.OTHER),
        source_type=model.type,
        issued=_date(model.issued),
        published_online=_date(model.published_online),
        published_print=_date(model.published_print),
        venue=_venue(model),
        volume=model.volume,
        issue=model.issue,
        pages=model.page or model.article_number,
        publisher=clean_text(model.publisher),
        abstract=clean_text(model.abstract),
        language=language_of(model.language),
        authors=[
            person
            for contributor in model.author
            if (person := _author(contributor)) is not None
        ]
        or None,
        licenses=_licenses(model),
        funding=_funding(model),
        retracted=retracted,
        metrics=SourceMetrics(
            cited_by_count=model.is_referenced_by_count,
            references_count=model.references_count,
        ),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(model),
        facts=facts,
        response_id=response_id,
    )
