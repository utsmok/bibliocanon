"""Europe PMC search result entries as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliocanon.model import (
    Funding,
    License,
    Link,
    LinkKind,
    PartialDate,
    PersonRef,
    Pid,
    VenueRef,
)
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import (
    award_key,
    clean_text,
    language_of,
    license_of,
    split_name,
)
from bibliocanon.work import SourceMetrics, WorkFacts, WorkType
from bibliofabric.europepmc.models import Article

SOURCE = "europepmc"

#: ``pubTypeList`` labels that map to a canonical type; the first label of a
#: record that appears here decides the type.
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


def _type(rec: Article) -> tuple[WorkType, str | None]:
    labels = rec.pub_type_list or []
    for label in labels:
        if (known := TYPES.get(label.lower())) is not None:
            return known, label
    return WorkType.OTHER, labels[0] if labels else None


def _issued(rec: Article) -> PartialDate | None:
    """The print date of ``journalInfo``, else the ``pubYear`` alone."""
    info = rec.journal_info
    if info is not None and (date := PartialDate.parse(info.print_publication_date)):
        return date
    if rec.pub_year and rec.pub_year.strip().isdigit():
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
        people.append(
            PersonRef(
                name=name,
                given=given or parsed_given,
                family=family or parsed_family,
                orcid=orcid.value if orcid is not None else None,
            )
        )
    return people or None


def _licenses(rec: Article) -> list[License] | None:
    license = license_of(rec.license)
    return [license] if license is not None else None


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
    facts = WorkFacts(
        title=clean_text(model.title),
        type=_type(model)[0],
        source_type=_type(model)[1],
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
        licenses=_licenses(model),
        funding=_funding(model),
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
