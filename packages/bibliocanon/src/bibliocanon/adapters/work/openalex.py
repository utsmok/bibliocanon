"""OpenAlex work records as :class:`~bibliocanon.record.SourceRecord`."""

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
from bibliocanon.rules import url_key
from bibliocanon.vocab import award_key, clean_text, language_of, license_of, split_name
from bibliocanon.work import Location, SourceMetrics, WorkFacts, WorkType
from bibliofabric.openalex.models import Work
from bibliofabric.openalex.models.common import Location as OpenAlexLocation

SOURCE = "openalex"

TYPES: dict[str, WorkType] = {
    "article": WorkType.ARTICLE,
    "review": WorkType.REVIEW,
    "preprint": WorkType.PREPRINT,
    "book-chapter": WorkType.CHAPTER,
    "book": WorkType.BOOK,
    "monograph": WorkType.BOOK,
    "reference-book": WorkType.BOOK,
    "proceedings": WorkType.PROCEEDINGS,
    "proceedings-article": WorkType.PROCEEDINGS_ARTICLE,
    "dataset": WorkType.DATASET,
    "software": WorkType.SOFTWARE,
    "dissertation": WorkType.DISSERTATION,
    "report": WorkType.REPORT,
    "standard": WorkType.OTHER,
    "editorial": WorkType.EDITORIAL,
    "letter": WorkType.LETTER,
    "erratum": WorkType.ERRATUM,
    "peer-review": WorkType.PEER_REVIEW,
    "paratext": WorkType.OTHER,
    "other": WorkType.OTHER,
}


def _links(work: Work) -> list[Link]:
    """Every identifier of the work: its own ids are ``same``."""
    links: dict[tuple[str, str], Link] = {}
    if (doi := Pid.of("doi", work.doi)) is not None:
        links[("doi", doi.value)] = Link(kind=LinkKind.SAME, pid=doi)
    ids = work.ids
    if ids is not None:
        for scheme, raw in (
            ("openalex", ids.openalex),
            ("doi", ids.doi),
            ("pmid", ids.pmid),
            ("pmcid", ids.pmcid),
        ):
            if (pid := Pid.of(scheme, raw)) is not None:
                links.setdefault((scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
        if ids.mag is not None and (mag := Pid.of("mag", str(ids.mag))) is not None:
            links.setdefault(("mag", mag.value), Link(kind=LinkKind.SAME, pid=mag))
        if (arxiv := Pid.of("arxiv", ids.arxiv)) is not None:
            links.setdefault(
                ("arxiv", arxiv.value),
                Link(kind=LinkKind.VERSION, pid=arxiv, relation="arxiv"),
            )
    return list(links.values())


def _record_id(work: Work) -> str:
    openalex = Pid.of("openalex", work.id)
    if openalex is None:
        raise ValueError(f"OpenAlex work without an id: {work.doi}")
    return openalex.value


def _dates(work: Work) -> tuple[PartialDate | None, PartialDate | None]:
    """``(issued, published_online)``: OpenAlex knows one date, usually online.

    A day- or month-precise ``publication_date`` is the online date and
    ``issued`` stays empty; a year-only date becomes ``issued``.
    """
    online = PartialDate.parse(work.publication_date)
    issued: PartialDate | None = None
    if online is not None and online.month is None:
        issued, online = online, None
    elif online is None and work.publication_year is not None:
        issued = PartialDate(year=work.publication_year)
    return issued, online


def _venue(location: OpenAlexLocation | None) -> VenueRef | None:
    if location is None or location.source is None:
        return None
    source = location.source
    name = clean_text(source.display_name)
    issns = [
        pid.value for raw in source.issn if (pid := Pid.of("issn", raw)) is not None
    ]
    issn_l = Pid.of("issn", source.issn_l)
    if name is None and not issns and issn_l is None:
        return None
    return VenueRef(
        name=name,
        issns=issns,
        issn_l=issn_l.value if issn_l is not None else None,
    )


def _pages(work: Work) -> str | None:
    biblio = work.biblio
    if biblio is None:
        return None
    first, last = biblio.first_page, biblio.last_page
    if first and last and first != last:
        return f"{first}-{last}"
    return first or last or None


def _authors(work: Work) -> list[PersonRef] | None:
    if not work.authorships:
        return None
    authors: list[PersonRef] = []
    for authorship in work.authorships:
        author = authorship.author
        name = clean_text(author.display_name) if author is not None else None
        if name is None:
            name = clean_text(authorship.raw_author_name)
        if name is None:
            continue
        given, family = split_name(name)
        orcid = Pid.of("orcid", author.orcid) if author is not None else None
        affiliations = [
            org
            for institution in authorship.institutions
            if (org := _org(clean_text(institution.display_name), institution.ror))
            is not None
        ]
        authors.append(
            PersonRef(
                name=name,
                given=given,
                family=family,
                orcid=orcid.value if orcid is not None else None,
                affiliations=affiliations,
            )
        )
    return authors or None


def _org(name: str | None, ror: str | None) -> OrgRef | None:
    ror_pid = Pid.of("ror", ror)
    if name is None and ror_pid is None:
        return None
    return OrgRef(name=name, ror=ror_pid.value if ror_pid is not None else None)


def _licenses(work: Work) -> list[License] | None:
    if work.primary_location is None:
        return None
    license = license_of(work.primary_location.license)
    return [license] if license is not None else None


def _funding(work: Work) -> list[Funding] | None:
    if not work.awards:
        return None
    rors: dict[str, str | None] = {
        funder.id or "": funder.ror for funder in work.funders
    }
    funding: list[Funding] = []
    seen: set[tuple[str | None, str]] = set()
    for award in work.awards:
        key = award_key(award.funder_award_id)
        funder = (key, award.funder_id or "")
        if funder in seen:
            continue
        seen.add(funder)
        ror = Pid.of("ror", rors.get(award.funder_id or ""))
        funding.append(
            Funding(
                funder_name=clean_text(award.funder_display_name),
                funder_ids=[ror] if ror is not None else [],
                award=award.funder_award_id if key is not None else None,
            )
        )
    return funding or None


VERSIONS: dict[str, str] = {
    "submittedVersion": "submitted",
    "acceptedVersion": "accepted",
    "publishedVersion": "published",
}


def _locations(work: Work) -> list[Location] | None:
    """Every landing page and full text the work's locations carry, one
    URL each; when one URL serves both roles, the full text wins."""
    locations: dict[str, Location] = {}
    for entry in work.locations:
        host = entry.source.display_name if entry.source is not None else None
        version = VERSIONS.get(entry.version or "")
        for url, pdf in ((entry.pdf_url, True), (entry.landing_page_url, False)):
            if not url:
                continue
            locations.setdefault(
                url_key(url),
                Location(url=url, pdf=pdf, host=host, version=version),
            )
    return list(locations.values()) or None


def _subjects(work: Work) -> list[str] | None:
    subjects = [
        name for keyword in work.keywords if (name := clean_text(keyword.display_name))
    ]
    return list(dict.fromkeys(subjects)) or None


def to_record(
    model: Work, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex work to a :class:`SourceRecord`."""
    issued, published_online = _dates(model)
    source_type = model.type or None
    facts = WorkFacts(
        title=clean_text(model.title),
        type=TYPES.get(model.type or "", WorkType.OTHER),
        source_type=source_type,
        issued=issued,
        published_online=published_online,
        venue=_venue(model.primary_location),
        volume=model.biblio.volume if model.biblio is not None else None,
        issue=model.biblio.issue if model.biblio is not None else None,
        pages=_pages(model),
        abstract=clean_text(model.reconstructed_abstract),
        language=language_of(model.language),
        authors=_authors(model),
        subjects=_subjects(model),
        licenses=_licenses(model),
        funding=_funding(model),
        locations=_locations(model),
        retracted=model.is_retracted,
        metrics=(
            SourceMetrics(
                cited_by_count=model.cited_by_count,
                references_count=model.referenced_works_count,
                oa_status=model.open_access.oa_status
                if model.open_access is not None
                else None,
            )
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
