"""Europe PMC search result entries as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.europepmc.models import Article, Author

from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import (
    Funding,
    License,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    Topic,
    VenueRef,
)
from bibliocanon.record import SourceRecord
from bibliocanon.rules import url_key
from bibliocanon.vocab import (
    award_key,
    clean_text,
    language_of,
    license_of,
    split_name,
)
from bibliocanon.work import (
    Location,
    LocationKind,
    SourceMetrics,
    WorkFacts,
    WorkType,
)

SOURCE = "europepmc"

#: ``pubTypeList`` labels that map to a canonical type; the most specific
#: label of a record decides the type.
TYPES: dict[str, WorkType] = {
    "journal article": WorkType.ARTICLE,
    "research-article": WorkType.ARTICLE,
    "review": WorkType.REVIEW,
    "preprint": WorkType.PREPRINT,
    "proceedings article": WorkType.PROCEEDINGS_ARTICLE,
    "book": WorkType.BOOK,
    "book chapter": WorkType.CHAPTER,
    "dataset": WorkType.DATASET,
    "dissertation": WorkType.DISSERTATION,
    "thesis": WorkType.DISSERTATION,
    "report": WorkType.REPORT,
    "editorial": WorkType.EDITORIAL,
    "letter": WorkType.LETTER,
    "erratum": WorkType.ERRATUM,
    "corrected and republished article": WorkType.ERRATUM,
    "news": WorkType.OTHER,
    "case reports": WorkType.OTHER,
    "meta-analysis": WorkType.OTHER,
}


#: ``pubTypeList`` labels that name a broad type; a specific label found on
#: the same record wins, because PubMed lists "Journal Article" first.
GENERIC_TYPE_LABELS = frozenset({"journal article", "research-article"})

#: Publication types that state a role. PubMed defines the terms
#: (https://www.nlm.nih.gov/mesh/pubtypes.html); ``review-article`` is
#: Europe PMC's own.
DECLARED_KINDS: dict[str, ArticleKind] = {
    "published erratum": ArticleKind.CORRECTION,
    "erratum": ArticleKind.CORRECTION,
    "retraction notice": ArticleKind.CORRECTION,
    "corrected and republished article": ArticleKind.CORRECTION,
    "guideline": ArticleKind.GUIDELINE,
    "practice guideline": ArticleKind.GUIDELINE,
    "case reports": ArticleKind.CASE_REPORT,
    "review": ArticleKind.REVIEW,
    "systematic review": ArticleKind.REVIEW,
    "scoping review": ArticleKind.REVIEW,
    "meta-analysis": ArticleKind.REVIEW,
    "review-article": ArticleKind.REVIEW,
    "editorial": ArticleKind.EDITORIAL,
    "comment": ArticleKind.COMMENT,
    "letter": ArticleKind.LETTER,
    "news": ArticleKind.NEWS,
    "newspaper article": ArticleKind.NEWS,
}

#: The declared kind that wins when one record carries several, most
#: specific first: PubMed lists ``Review`` and ``Editorial`` beside the
#: broader labels of the same record. A letter that PubMed also files as
#: a comment stays a letter, so ``Letter`` ranks above ``Comment``.
_KIND_ORDER = (
    ArticleKind.CORRECTION,
    ArticleKind.GUIDELINE,
    ArticleKind.CASE_REPORT,
    ArticleKind.REVIEW,
    ArticleKind.EDITORIAL,
    ArticleKind.LETTER,
    ArticleKind.NEWS,
    ArticleKind.COMMENT,
)

#: Publication types that cover most roles and only imply research.
INFERRED_KINDS = GENERIC_TYPE_LABELS | {"preprint", "proceedings article"}


def _type(rec: Article) -> tuple[WorkType, str | None]:
    labels = rec.pub_type_list or []
    lowered = [(label, label.lower()) for label in labels]
    for label, low in lowered:
        if low in GENERIC_TYPE_LABELS:
            continue
        if (known := TYPES.get(low)) is not None:
            return known, label
    for label, low in lowered:
        if (known := TYPES.get(low)) is not None:
            return known, label
    return WorkType.OTHER, labels[0] if labels else None


def _kind(rec: Article) -> tuple[ArticleKind | None, bool | None]:
    """The role the publication types state, and whether they declare it.

    A record whose types name no kind is ``other``; a record without types
    has none.
    """
    labels = {label.strip().casefold() for label in rec.pub_type_list or []}
    declared = {DECLARED_KINDS[label] for label in labels if label in DECLARED_KINDS}
    if declared:
        return min(declared, key=_KIND_ORDER.index), False
    if not labels:
        return None, None
    research = bool(labels & INFERRED_KINDS)
    return (ArticleKind.RESEARCH if research else ArticleKind.OTHER), True


_YEAR_RE = re.compile(r"\d{4}", re.ASCII)


def _issued(rec: Article) -> PartialDate | None:
    """The print date of ``journalInfo``, else the ``pubYear`` alone."""
    info = rec.journal_info
    if info is not None and (date := PartialDate.parse(info.print_publication_date)):
        return date
    if rec.pub_year and _YEAR_RE.fullmatch(rec.pub_year.strip()):
        return PartialDate(year=int(rec.pub_year.strip()))
    return None


def _venue(rec: Article) -> VenueRef | None:
    info = rec.journal_info
    journal = info.journal if info is not None else None
    name = clean_text(journal.title) if journal is not None else None
    issns: list[str] = []
    if journal is not None:
        for raw in (journal.issn, journal.essn):
            pid = Pid.of("issn", raw)
            if pid is not None and pid.value not in issns:
                issns.append(pid.value)
    if name is None and not issns:
        # A book or report names no journal; its book title is the venue.
        book = rec.book_or_report_details
        name = clean_text(book.book_title) if book is not None else None
        if name is None:
            return None
    return VenueRef(name=name, issns=issns)


def _authors(rec: Article) -> list[PersonRef] | None:
    authors = rec.authors
    if not authors:
        # ``authorString`` holds initials ("Tao S"), so family and given stay
        # unparsed; the string is kept as the display name only.
        return [
            PersonRef(name=name)
            for entry in (rec.author_string or "").split(", ")
            if (name := clean_text(entry))
        ] or None
    people: list[PersonRef] = []
    for author in authors:
        given, family = author.first_name, author.last_name
        name = clean_text(" ".join(part for part in (given, family) if part))
        if name is None:
            name = clean_text(author.full_name)
        if name is None:
            continue
        parsed_given, parsed_family = split_name(name)
        orcid = None
        if author.author_id is not None and author.author_id.type == "ORCID":
            orcid = Pid.of("orcid", author.author_id.value)
        affiliations = _affiliations(author)
        people.append(
            PersonRef(
                name=name,
                given=given or parsed_given,
                family=family or parsed_family,
                orcid=orcid.value if orcid is not None else None,
                affiliations=affiliations,
            )
        )
    return people or None


def _affiliations(author: Author) -> list[OrgRef]:
    """The author's affiliations as organization refs; Europe PMC gives
    affiliation strings and no ROR ids."""
    details = getattr(author, "author_affiliation_details_list", None)
    if details is None:
        return []
    affiliations: list[OrgRef] = []
    seen: set[str] = set()
    for entry in details.author_affiliation or []:
        name = clean_text(entry.affiliation)
        if name is not None and name not in seen:
            seen.add(name)
            affiliations.append(OrgRef(name=name))
    return affiliations


def _licenses(rec: Article) -> list[License] | None:
    license = license_of(rec.license)
    return [license] if license is not None else None


def _subjects(rec: Article) -> tuple[list[str] | None, list[Topic] | None]:
    """``(keywords, topics)``: the keyword list is free text, the MeSH
    headings are topics of the ``mesh`` scheme."""
    keywords: list[str] = []
    for raw in (rec.keyword_list.keyword if rec.keyword_list else None) or []:
        if (text := clean_text(raw)) is not None and text not in keywords:
            keywords.append(text)
    topics: list[Topic] = []
    seen: set[str] = set()
    headings = (
        rec.mesh_heading_list.mesh_heading if rec.mesh_heading_list else None
    ) or []
    for heading in headings:
        name = clean_text(heading.descriptor_name)
        if name is not None and name not in seen:
            seen.add(name)
            topics.append(Topic(name=name, scheme="mesh"))
    return keywords or None, topics or None


#: Full-text ``site`` values with a known kind; other sites stay untyped.
LOCATION_KINDS: dict[str, LocationKind] = {
    "europe_pmc": LocationKind.AGGREGATOR,
    "doi": LocationKind.PUBLISHER,
}

_OPEN_AVAILABILITY = frozenset({"OA", "F"})


def _locations(rec: Article) -> list[Location] | None:
    """One Location per full-text URL: ``documentStyle`` marks PDFs, the
    availability code says whether the URL is free to read, and the site
    names the host."""
    entries = (
        rec.full_text_url_list.full_text_url if rec.full_text_url_list else None
    ) or []
    locations: dict[str, Location] = {}
    for entry in entries:
        url = (entry.url or "").strip()
        if not url:
            continue
        code = (entry.availability_code or "").strip().upper()
        is_oa = True if code in _OPEN_AVAILABILITY else (False if code == "S" else None)
        site = (entry.site or "").strip()
        locations.setdefault(
            url_key(url),
            Location(
                url=url,
                pdf=(entry.document_style or "").strip().casefold() == "pdf",
                kind=LOCATION_KINDS.get(site.casefold()),
                host=clean_text(site),
                is_oa=is_oa,
            ),
        )
    return list(locations.values()) or None


def _funding(rec: Article) -> list[Funding] | None:
    grants = rec.grants
    if not grants:
        return None
    funding: list[Funding] = []
    seen: set[tuple[str, str]] = set()
    for grant in grants:
        name = clean_text(grant.agency)
        award = grant.grant_id
        key = (name or "", award or "")
        if key in seen:
            continue
        seen.add(key)
        funding.append(
            Funding(
                funder_name=name,
                award=award if award_key(award) is not None else None,
            )
        )
    return funding or None


def to_record(
    model: Article, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Europe PMC search result entry to a :class:`SourceRecord`."""
    source = model.source or ""
    identifier = model.id or ""
    if not source or not identifier:
        raise ValueError(f"Europe PMC record without source or id: {model.doi}")
    keywords, topics = _subjects(model)
    kind = _kind(model)
    facts = WorkFacts(
        title=clean_text(model.title),
        type=_type(model)[0],
        source_type=_type(model)[1],
        article_kind=kind[0],
        article_kind_approximate=kind[1],
        issued=_issued(model),
        published_online=PartialDate.parse(model.first_publication_date),
        venue=_venue(model),
        volume=model.journal_info.volume if model.journal_info is not None else None,
        issue=model.journal_info.issue if model.journal_info is not None else None,
        pages=model.page_info or None,
        publisher=(
            model.book_or_report_details.publisher
            if model.book_or_report_details is not None
            else None
        ),
        abstract=clean_text(model.abstract_text),
        language=language_of(model.language),
        authors=_authors(model),
        keywords=keywords,
        topics=topics,
        licenses=_licenses(model),
        funding=_funding(model),
        locations=_locations(model),
        is_oa=model.is_open_access,
        metrics=SourceMetrics(cited_by_count=model.cited_by_count),
    )
    links: list[Link] = []
    for scheme, raw in (
        ("doi", model.doi),
        ("pmid", model.pmid),
        ("pmcid", model.pmcid),
    ):
        if (pid := Pid.of(scheme, raw)) is not None:
            links.append(Link(kind=LinkKind.SAME, pid=pid))
    return SourceRecord(
        source=SOURCE,
        record_id=f"{source}:{identifier}",
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )
