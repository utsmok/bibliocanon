"""Crossref work records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.crossref.models import Work
from bibliofabric.crossref.models.base import (
    Affiliation,
    Contributor,
    CrossrefDate,
    FunderRef,
    UpdateTo,
)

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
from bibliocanon.vocab import award_key, clean_text, language_of, license_of, text_key
from bibliocanon.work import (
    Location,
    LocationKind,
    SourceMetrics,
    WorkFacts,
    WorkRef,
    WorkType,
)

SOURCE = "crossref"

VERSION_RELATIONS = ("has-preprint", "is-preprint-of", "has-version", "is-version-of")
PART_RELATIONS = ("is-part-of", "has-part")
SUPPLEMENT_RELATIONS = ("is-supplemented-by", "is-supplement-to", "has-supplement")

#: Full-text link applications that serve machine consumption, not readers.
NON_READER_APPLICATIONS = ("text-mining", "similarity-checking")

#: The canonical version of a Crossref full-text link.
LINK_VERSIONS: dict[str, str] = {
    "vor": "published",
    "am": "accepted",
}

TYPES: dict[str, WorkType] = {
    "journal-article": WorkType.ARTICLE,
    "proceedings-article": WorkType.PROCEEDINGS_ARTICLE,
    "book-chapter": WorkType.CHAPTER,
    "book-part": WorkType.CHAPTER,
    "book-section": WorkType.CHAPTER,
    "reference-entry": WorkType.CHAPTER,
    "book": WorkType.BOOK,
    "monograph": WorkType.BOOK,
    "edited-book": WorkType.BOOK,
    "reference-book": WorkType.BOOK,
    "proceedings": WorkType.PROCEEDINGS,
    "proceedings-series": WorkType.PROCEEDINGS,
    "data-paper": WorkType.ARTICLE,
    "posted-content": WorkType.PREPRINT,
    "dissertation": WorkType.DISSERTATION,
    "dataset": WorkType.DATASET,
    "report": WorkType.REPORT,
    "report-component": WorkType.REPORT,
    "peer-review": WorkType.PEER_REVIEW,
    "editorial": WorkType.EDITORIAL,
    "letter": WorkType.LETTER,
    "erratum": WorkType.ERRATUM,
    "correction": WorkType.ERRATUM,
    "addendum": WorkType.ERRATUM,
    "journal": WorkType.OTHER,
    "standard": WorkType.OTHER,
    "component": WorkType.OTHER,
    "other": WorkType.OTHER,
}

#: Subtypes and types that carry a role, as ``(kind, declared)``; a subtype
#: wins over its type. ``journal-article``, ``posted-content``, and
#: ``proceedings-article`` cover most roles and only imply research.
#: Crossref lists its types at https://api.crossref.org/types.
KINDS: dict[str, tuple[ArticleKind, bool]] = {
    "letter": (ArticleKind.LETTER, True),
    "editorial": (ArticleKind.EDITORIAL, True),
    "correction": (ArticleKind.CORRECTION, True),
    "rapid-communication": (ArticleKind.RESEARCH, True),
    "journal-article": (ArticleKind.RESEARCH, False),
    "posted-content": (ArticleKind.RESEARCH, False),
    "proceedings-article": (ArticleKind.RESEARCH, False),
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


def _funding(work: Work) -> list[Funding] | None:
    funding: dict[tuple[str | None, str | None], Funding] = {}
    for funder in work.funder:
        awards = funder.award or [None]
        for award in awards:
            if award is not None and award_key(award) is None:
                continue
            key = (clean_text(funder.name), award)
            funding.setdefault(
                key,
                Funding(
                    funder_name=key[0],
                    funder_ids=_funder_ids(funder),
                    award=award,
                ),
            )
    return list(funding.values()) or None


def _work_type(model: Work) -> WorkType:
    if (model.type or "") == "posted-content":
        # A thesis rides in as posted-content with a subtype; only the
        # subtype tells it apart from a preprint.
        if (model.subtype or "").lower() == "thesis":
            return WorkType.DISSERTATION
        return WorkType.PREPRINT
    return TYPES.get(model.type or "", WorkType.OTHER)


def _kind(model: Work) -> tuple[ArticleKind, bool] | None:
    """The role the subtype states, else the one the type implies."""
    return KINDS.get((model.subtype or "").lower()) or KINDS.get(
        (model.type or "").lower()
    )


def _topics(model: Work) -> list[Topic] | None:
    """The record's ``subject`` terms as ``crossref-subject`` topics."""
    topics: dict[str, Topic] = {}
    for subject in model.subject:
        text = clean_text(subject)
        if text is not None:
            topics.setdefault(
                text_key(text), Topic(name=text, scheme="crossref-subject")
            )
    return list(topics.values()) or None


def _locations(model: Work) -> list[Location] | None:
    """The landing pages and reader-facing full texts the record names.

    ``URL`` and ``resource.primary.URL`` are the landing pages of the
    publisher; a ``link`` entry serves readers unless its intended
    application is text mining or similarity checking.
    """
    host = clean_text(model.container_title[0] if model.container_title else None)
    publisher = clean_text(model.publisher)
    host_org = OrgRef(name=publisher) if publisher is not None else None
    locations: dict[str, Location] = {}

    def put(
        url: str | None,
        *,
        pdf: bool = False,
        version: str | None = None,
        primary: bool | None = None,
    ) -> None:
        if not url:
            return
        key = url_key(url)
        found = locations.get(key)
        if found is None:
            locations[key] = Location(
                url=url,
                pdf=pdf,
                kind=LocationKind.PUBLISHER,
                host=host,
                host_org=host_org,
                version=version,
                primary=primary,
            )
        else:
            if pdf:
                found.pdf = True
            if primary:
                found.primary = True

    put(model.url)
    if model.resource is not None:
        put(
            model.resource.primary.url if model.resource.primary else None,
            primary=True,
        )
    for link in model.link:
        application = link.intended_application or ""
        if application.lower() in NON_READER_APPLICATIONS:
            continue
        put(
            link.url,
            pdf=(link.content_type or "").lower() == "application/pdf",
            version=LINK_VERSIONS.get(link.content_version or ""),
        )
    return list(locations.values()) or None


def _licenses(work: Work) -> list[License] | None:
    licenses: dict[str, License] = {}
    for entry in work.license:
        # Text-mining clauses restate the reader license; they are not one.
        if (entry.content_version or "").lower() == "tdm":
            continue
        license = license_of(entry.url)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _funder_ids(funder: FunderRef) -> list[Pid]:
    ids: list[Pid] = []
    fundref = Pid.of("doi", funder.doi)
    if fundref is not None:
        ids.append(fundref)
    for identifier in funder.id:
        if (identifier.id_type or "").upper() != "ROR":
            continue
        ror = Pid.of("ror", identifier.id)
        if ror is not None and ror not in ids:
            ids.append(ror)
    return ids


def _references(model: Work) -> list[WorkRef] | None:
    """The reference list, as bare references a reader can follow.

    A reference with a DOI keeps it; one with only prose keeps the
    unstructured text, plus whatever bibliographic keys it carries.
    """
    refs: dict[tuple[str, str], WorkRef] = {}
    for reference in model.reference:
        doi = Pid.of("doi", reference.doi)
        title = clean_text(reference.article_title)
        raw = clean_text(reference.unstructured)
        if doi is None and title is None and raw is None:
            continue
        key = (
            ("doi", doi.value)
            if doi is not None
            else ("text", text_key(title or raw or ""))
        )
        refs.setdefault(
            key,
            WorkRef(
                doi=doi.value if doi is not None else None,
                title=title,
                year=_year(reference.year),
                venue=clean_text(reference.journal_title),
                first_author=clean_text(reference.author),
                raw=raw,
            ),
        )
    return list(refs.values()) or None


def _year(raw: str | None) -> int | None:
    match = re.match(r"(\d{4})", raw.strip()) if raw else None
    return int(match.group(1)) if match else None


def _is_retraction_entry(entry: UpdateTo) -> bool:
    return (entry.type or "").lower() in (
        "retraction",
        "withdrawal",
        "retraction notice",
    )


def _retraction_notice(model: Work) -> str | None:
    """The DOI of the notice that retracts or withdraws the work.

    ``updated-by`` lists the notices on the retracted work; ``update-to``
    carries the same pairs from the notice's side. A publisher notice wins
    over a Retraction Watch record of the same retraction.
    """
    entries = [entry for entry in model.updated_by if _is_retraction_entry(entry)]
    if not entries:
        entries = [entry for entry in model.update_to if _is_retraction_entry(entry)]
    own = Pid.of("doi", model.doi)

    def notice(entry: UpdateTo) -> Pid | None:
        pid = Pid.of("doi", entry.doi)
        if pid is not None and pid != own:
            return pid
        return None

    publisher = [
        entry for entry in entries if (entry.source or "").lower() == "publisher"
    ]
    for group in (publisher, entries):
        for entry in group:
            if (pid := notice(entry)) is not None:
                return pid.value
    return None


def to_record(
    model: Work, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Crossref work to a :class:`SourceRecord`."""
    retracted = True if model.is_retracted else None
    kind = _kind(model)
    facts = WorkFacts(
        title=clean_text(model.primary_title),
        subtitle=clean_text(model.subtitle[0] if model.subtitle else None),
        type=_work_type(model),
        source_type=model.type,
        article_kind=kind[0] if kind else None,
        article_kind_approximate=not kind[1] if kind else None,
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
        topics=_topics(model),
        licenses=_licenses(model),
        funding=_funding(model),
        locations=_locations(model),
        references=_references(model),
        retracted=retracted,
        retraction_notice=_retraction_notice(model) if retracted else None,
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
