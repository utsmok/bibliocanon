"""Opt-in work adapters: PubMed, iCite, bioRxiv/medRxiv, DBLP, Zenodo, S2 (BC-74)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bibliofabric.dblp.models import Publication as DblpPublication
from bibliofabric.icite.models.publication import Publication as ICitePublication
from bibliofabric.pubmed.models.article import PubmedArticle
from bibliofabric.rxiv.models import Preprint
from bibliofabric.semanticscholar.models import Paper as S2Paper
from bibliofabric.zenodo.models import ZenodoRecord

from bibliocanon.model import (
    License,
    Link,
    LinkKind,
    PartialDate,
    PersonRef,
    Pid,
    Topic,
    VenueRef,
)
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text, language_of, license_of, split_name
from bibliocanon.work import SourceMetrics, WorkFacts, WorkType


def _add_link(links: dict[tuple[str, str], Link], scheme: str, raw: Any) -> None:
    if raw is None:
        return
    pid = Pid.of(scheme, str(raw))
    if pid is not None:
        links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))


def _person_from_name(raw: str | None) -> PersonRef | None:
    cleaned = clean_text(raw)
    if not cleaned:
        return None
    given, family = split_name(cleaned)
    return PersonRef(name=cleaned, given=given, family=family)


def pubmed_work(
    model: PubmedArticle,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one PubMed article to a work :class:`SourceRecord`."""
    citation = model.medline_citation
    article = citation.article if citation is not None else None
    pmid = str(citation.pmid) if citation is not None and citation.pmid else None
    links: dict[tuple[str, str], Link] = {}
    _add_link(links, "pmid", pmid)
    doi: str | None = None
    if model.pubmed_data is not None:
        for aid in getattr(model.pubmed_data, "article_ids", ()) or ():
            id_type = (getattr(aid, "idtype", "") or "").lower()
            value = getattr(aid, "value", None)
            if id_type == "doi" and value:
                _add_link(links, "doi", value)
                doi_pid = Pid.of("doi", value)
                doi = doi_pid.value if doi_pid is not None else doi
            elif id_type == "pmc" and value:
                _add_link(links, "pmcid", value)
    authors: list[PersonRef] = []
    for author in getattr(article, "authors", ()) or ():
        fore = clean_text(getattr(author, "fore_name", None))
        last = clean_text(getattr(author, "last_name", None))
        collective = clean_text(getattr(author, "collective_name", None))
        display = " ".join(p for p in (fore, last) if p) or collective or None
        if not display:
            continue
        authors.append(PersonRef(name=display, given=fore, family=last))
    abstract_parts = [
        text
        for section in getattr(article, "abstract_sections", ()) or ()
        if (text := clean_text(getattr(section, "text", None)))
    ]
    topics = [
        Topic(name=name, scheme="mesh", id=getattr(heading.descriptor, "ui", None))
        for heading in getattr(citation, "mesh_headings", ()) or ()
        if (
            name := clean_text(
                getattr(getattr(heading, "descriptor", None), "name", None)
            )
        )
    ]
    keywords = [
        text
        for kw in getattr(citation, "keywords", ()) or ()
        if (
            text := clean_text(getattr(kw, "text", kw if isinstance(kw, str) else None))
        )
    ]
    journal = getattr(article, "journal", None)
    venue_name = clean_text(getattr(journal, "title", None))
    venue = VenueRef(name=venue_name) if venue_name else None
    langs = [
        lang
        for raw in getattr(article, "languages", ()) or ()
        if (lang := language_of(raw))
    ]
    return SourceRecord(
        source="pubmed",
        record_id=pmid or doi or "unknown",
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=WorkFacts(
            title=clean_text(getattr(article, "title", None)),
            abstract=" ".join(abstract_parts) or None,
            authors=authors or None,
            venue=venue,
            language=langs[0] if langs else None,
            topics=topics or None,
            keywords=keywords or None,
        ),
    )


def icite_work(
    model: ICitePublication,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one NIH iCite publication record to a work :class:`SourceRecord`."""
    links: dict[tuple[str, str], Link] = {}
    _add_link(links, "pmid", model.pmid)
    _add_link(links, "doi", model.doi)
    authors: list[PersonRef] = []
    for author in model.authors or ():
        name = clean_text(
            author.fullName
            or " ".join(p for p in (author.firstName, author.lastName) if p)
        )
        if name:
            authors.append(
                PersonRef(
                    name=name,
                    given=clean_text(author.firstName),
                    family=clean_text(author.lastName),
                )
            )
    return SourceRecord(
        source="icite",
        record_id=str(model.pmid),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=WorkFacts(
            title=clean_text(model.title),
            issued=PartialDate(year=model.year) if model.year else None,
            venue=VenueRef(name=j) if (j := clean_text(model.journal)) else None,
            authors=authors or None,
            metrics=SourceMetrics(cited_by_count=model.citation_count),
        ),
    )


def rxiv_work(
    model: Preprint,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one bioRxiv/medRxiv preprint to a work :class:`SourceRecord`."""
    links: dict[tuple[str, str], Link] = {}
    _add_link(links, "doi", model.doi)
    if (
        model.published
        and model.published.lower() != "na"
        and (pub_pid := Pid.of("doi", model.published)) is not None
    ):
        links.setdefault(
            ("doi-published", pub_pid.value),
            Link(kind=LinkKind.RELATED, pid=pub_pid, relation="published_as"),
        )
    authors = [
        person
        for part in (model.authors or "").split(";")
        if (person := _person_from_name(part)) is not None
    ]
    lic = license_of(model.license)
    return SourceRecord(
        source="rxiv",
        record_id=str(model.doi or "unknown"),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=WorkFacts(
            title=clean_text(model.title),
            type=WorkType.PREPRINT,
            issued=PartialDate.parse(str(model.date)) if model.date else None,
            abstract=clean_text(model.abstract),
            authors=authors or None,
            venue=VenueRef(name=s) if (s := clean_text(model.server)) else None,
            licenses=[lic] if lic is not None else None,
            keywords=[c] if (c := clean_text(model.category)) else None,
        ),
    )


def dblp_work(
    model: DblpPublication,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one DBLP publication to a work :class:`SourceRecord`."""
    links: dict[tuple[str, str], Link] = {}
    _add_link(links, "doi", model.doi)
    authors: list[PersonRef] = []
    for author in model.authors or ():
        name = clean_text(author.name)
        if not name:
            continue
        orcid_pid = Pid.of("orcid", author.orcid) if author.orcid else None
        given, family = split_name(name)
        authors.append(
            PersonRef(
                name=name,
                given=given,
                family=family,
                orcid=orcid_pid.value if orcid_pid is not None else None,
            )
        )
    venue_name = clean_text(
        model.venue[0]
        if isinstance(model.venue, list) and model.venue
        else model.venue
        if isinstance(model.venue, str)
        else None
    )
    year = int(model.year) if model.year and str(model.year).isdigit() else None
    is_oa = True if (model.access or "").lower() == "open" else None
    return SourceRecord(
        source="dblp",
        record_id=str(model.key or model.doi or "unknown"),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=WorkFacts(
            title=clean_text(model.title),
            source_type=clean_text(model.type),
            issued=PartialDate(year=year) if year else None,
            venue=VenueRef(name=venue_name) if venue_name else None,
            volume=clean_text(model.volume),
            issue=clean_text(model.number),
            pages=clean_text(model.pages),
            publisher=clean_text(model.publisher),
            authors=authors or None,
            is_oa=is_oa,
        ),
    )


def zenodo_work(
    model: ZenodoRecord,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one Zenodo record to a work :class:`SourceRecord`."""
    meta = model.metadata
    links: dict[tuple[str, str], Link] = {}
    _add_link(links, "doi", model.doi or (meta.doi if meta is not None else None))
    authors: list[PersonRef] = []
    for creator in getattr(meta, "creators", ()) or ():
        name = clean_text(getattr(creator, "name", None))
        if not name:
            continue
        orcid_pid = Pid.of("orcid", getattr(creator, "orcid", None))
        given, family = split_name(name)
        authors.append(
            PersonRef(
                name=name,
                given=given,
                family=family,
                orcid=orcid_pid.value if orcid_pid is not None else None,
            )
        )
    licenses: list[License] | None = None
    raw_lic = getattr(meta, "license", None)
    lic_id = getattr(raw_lic, "id", None) if not isinstance(raw_lic, str) else raw_lic
    if lic := license_of(lic_id):
        licenses = [lic]
    access_right = (getattr(meta, "access_right", None) or "").lower()
    is_oa = True if access_right == "open" else False if access_right else None
    keywords = [
        text for kw in getattr(meta, "keywords", ()) or () if (text := clean_text(kw))
    ]
    return SourceRecord(
        source="zenodo",
        record_id=str(model.id or model.recid or "unknown"),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=WorkFacts(
            title=clean_text(model.title or getattr(meta, "title", None)),
            issued=PartialDate.parse(getattr(meta, "publication_date", None)),
            abstract=clean_text(getattr(meta, "description", None)),
            language=language_of(getattr(meta, "language", None)),
            authors=authors or None,
            keywords=keywords or None,
            licenses=licenses,
            is_oa=is_oa,
        ),
    )


def semanticscholar_work(
    model: S2Paper,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one Semantic Scholar paper to a work :class:`SourceRecord`."""
    links: dict[tuple[str, str], Link] = {}
    _add_link(links, "s2", model.paper_id)
    ext = model.external_ids
    if ext is not None:
        _add_link(links, "doi", ext.doi)
        _add_link(links, "pmid", ext.pubmed)
        _add_link(links, "pmcid", ext.pubmed_central)
        _add_link(links, "arxiv", ext.arxiv)
        _add_link(links, "mag", ext.mag)
    authors: list[PersonRef] = []
    for author in model.authors or ():
        name = clean_text(getattr(author, "name", None))
        if name:
            given, family = split_name(name)
            authors.append(PersonRef(name=name, given=given, family=family))
    topics = [
        Topic(name=name, scheme="s2-field")
        for field in (model.fields_of_study or ())
        if (name := clean_text(field))
    ]
    issued = (
        PartialDate.parse(str(model.publication_date))
        if model.publication_date
        else (PartialDate(year=model.year) if model.year else None)
    )
    return SourceRecord(
        source="semanticscholar",
        record_id=str(model.paper_id),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=WorkFacts(
            title=clean_text(model.title),
            abstract=clean_text(model.abstract),
            issued=issued,
            venue=VenueRef(name=v) if (v := clean_text(model.venue)) else None,
            authors=authors or None,
            topics=topics or None,
            is_oa=model.is_open_access,
            metrics=SourceMetrics(
                cited_by_count=model.citation_count,
                references_count=model.reference_count,
            ),
        ),
    )


__all__ = [
    "dblp_work",
    "icite_work",
    "pubmed_work",
    "rxiv_work",
    "semanticscholar_work",
    "zenodo_work",
]
