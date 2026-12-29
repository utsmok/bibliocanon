"""DataCite DOI records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from collections.abc import Hashable
from datetime import datetime

from bibliofabric.datacite.models.doi import (
    Affiliation,
    Creator,
    DataCiteDoi,
    Publisher,
    RelatedItem,
)

from bibliocanon.article_kind import ArticleKind, kind_from_label
from bibliocanon.links import PART_RELATIONS, is_supplement_document, owned_relation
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
    location_license,
    split_name,
    text_key,
)
from bibliocanon.work import (
    Location,
    LocationKind,
    SourceMetrics,
    WorkFacts,
    WorkRef,
    WorkType,
    work_ref_key,
)

SOURCE = "datacite"

VERSION_RELATIONS = (
    "HasVersion",
    "IsVersionOf",
    "IsNewVersionOf",
    "IsPreviousVersionOf",
)
REFERENCE_RELATIONS = ("References",)
CITED_BY_RELATIONS = ("IsReferencedBy", "IsCitedBy")

#: ``relatedIdentifierType`` / ``alternateIdentifierType`` values bibliocanon
#: keeps; anything else (URL, ISSN, ...) names no persistent identifier.
SCHEMES: dict[str, str] = {
    "DOI": "doi",
    "arXiv": "arxiv",
    "Handle": "handle",
    "ISBN": "isbn",
    "PMID": "pmid",
    "PMCID": "pmcid",
}

TYPES: dict[str, WorkType] = {
    "Audiovisual": WorkType.OTHER,
    "Book": WorkType.BOOK,
    "BookChapter": WorkType.CHAPTER,
    "Collection": WorkType.OTHER,
    "ConferencePaper": WorkType.PROCEEDINGS_ARTICLE,
    "ConferenceProceeding": WorkType.PROCEEDINGS,
    "DataPaper": WorkType.ARTICLE,
    "Dataset": WorkType.DATASET,
    "Dissertation": WorkType.DISSERTATION,
    "Image": WorkType.OTHER,
    "InteractiveResource": WorkType.OTHER,
    "JournalArticle": WorkType.ARTICLE,
    "PeerReview": WorkType.PEER_REVIEW,
    "Preprint": WorkType.PREPRINT,
    "Report": WorkType.REPORT,
    "Software": WorkType.SOFTWARE,
    "Sound": WorkType.OTHER,
    "Standard": WorkType.OTHER,
    "Text": WorkType.OTHER,
    "Workflow": WorkType.OTHER,
    "Other": WorkType.OTHER,
}

#: ``resourceTypeGeneral`` values of text that reads as research. They apply
#: only when the ``resourceType`` label names no kind.
_RESEARCH_GENERAL_TYPES = frozenset({"Preprint", "JournalArticle", "Text"})


def _kind(model: DataCiteDoi) -> tuple[ArticleKind | None, bool | None]:
    """The kind the ``resourceType`` label names, else research when the
    general type implies it. The kind is always inferred: a free label such
    as ``Journal Article`` does not separate research from a letter."""
    label = model.types.resourceType if model.types is not None else None
    kind = kind_from_label(label)
    if kind is None and (model.resource_type or "") in _RESEARCH_GENERAL_TYPES:
        kind = ArticleKind.RESEARCH
    return kind, True if kind is not None else None


def _links(doi: Pid, model: DataCiteDoi) -> list[Link]:
    """The record's DOI and its alternate identifiers are ``same``; typed
    relations follow ``relatedIdentifiers``."""
    links: dict[tuple[str, str, str | None], Link] = {
        ("doi", doi.value, None): Link(kind=LinkKind.SAME, pid=doi)
    }
    for identifier in [*model.identifiers, *model.alternateIdentifiers]:
        scheme = SCHEMES.get(identifier.identifierType or "")
        pid = Pid.of(scheme, identifier.identifier) if scheme else None
        if pid is not None:
            links.setdefault(
                (pid.scheme, pid.value, None), Link(kind=LinkKind.SAME, pid=pid)
            )
    for related in model.relatedIdentifiers:
        scheme = SCHEMES.get(related.relatedIdentifierType or "")
        pid = Pid.of(scheme, related.relatedIdentifier) if scheme else None
        if pid is None:
            continue
        kind = _link_kind(related.relationType or "")
        if kind is None:
            continue
        relation = related.relationType or None
        links.setdefault(
            (pid.scheme, pid.value, relation),
            Link(kind=kind, pid=pid, relation=relation),
        )
    for item in model.relatedItems:
        pid = _item_pid(item)
        if pid is None:
            continue
        kind = _link_kind(item.relationType or "")
        if kind is None:
            continue
        relation = item.relationType or None
        links.setdefault(
            (pid.scheme, pid.value, relation),
            Link(kind=kind, pid=pid, relation=relation),
        )
    return list(links.values())


def _item_pid(item: RelatedItem) -> Pid | None:
    """The related item's identifier under the same scheme filter as
    ``relatedIdentifiers``: only persistent ids become links."""
    identifier = item.relatedItemIdentifier
    if identifier is None:
        return None
    scheme = SCHEMES.get(identifier.relatedItemIdentifierType or "")
    if scheme is None:
        return None
    return Pid.of(scheme, identifier.relatedItemIdentifier)


def _is_supplement_document(model: DataCiteDoi) -> bool:
    """Whether the record is a figshare ``Journal contribution`` that
    supplements another work: a document, not an article."""
    return is_supplement_document(
        model.resource_type,
        model.types.resourceType if model.types is not None else None,
        [
            (related.relationType, related.relatedIdentifier)
            for related in model.relatedIdentifiers
        ],
    )


def _link_kind(relation: str) -> LinkKind | None:
    """The kind for one DataCite relation type, or ``None`` when the relation
    names no link: another version, the work this record belongs to
    (:data:`~bibliocanon.links.OWNED_RELATIONS`), or a citation. A relation
    such as ``IsDerivedFrom`` names somebody's work about the record; an
    unrelated deposit that derives from three papers is none of theirs."""
    if relation in VERSION_RELATIONS:
        return LinkKind.VERSION
    if owned_relation(relation) is not None:
        return LinkKind.PART if relation in PART_RELATIONS else LinkKind.SUPPLEMENT
    if relation in REFERENCE_RELATIONS or relation in CITED_BY_RELATIONS:
        return LinkKind.RELATED
    return None


def _record_id(model: DataCiteDoi) -> str:
    doi = Pid.of("doi", model.doi or model.id)
    if doi is None:
        raise ValueError(f"DataCite record without a DOI: {model.id}")
    return doi.value


def _issued(model: DataCiteDoi) -> PartialDate | None:
    for date in model.dates:
        if (date.dateType or "") == "Issued":
            parsed = PartialDate.parse(date.date)
            if parsed is not None:
                return parsed
    if model.publicationYear is not None:
        return PartialDate(year=model.publicationYear)
    return None


def _venue(model: DataCiteDoi) -> VenueRef | None:
    """The container as a venue; a ``DataRepository`` container is not one.

    Zenodo fills the title of its ``DataRepository`` container with a file
    name and a description, which would otherwise win the venue field.
    """
    container = model.container
    if container is None or container.type == "DataRepository":
        return None
    name = clean_text(container.title)
    issns = [
        pid.value
        for identifier_type, raw in ((container.identifierType, container.identifier),)
        if (identifier_type or "").upper() == "ISSN"
        and (pid := Pid.of("issn", raw)) is not None
    ]
    if name is None and not issns:
        return None
    return VenueRef(name=name, issns=issns)


def _pages(first: str | None, last: str | None) -> str | None:
    if first and last and first != last:
        return f"{first}-{last}"
    return first or last or None


def _author(creator: Creator) -> PersonRef | None:
    given, family = creator.givenName, creator.familyName
    name = " ".join(part for part in (given, family) if part) or clean_text(
        creator.name
    )
    if name is None:
        return None
    if (
        not given
        and not family
        and (creator.nameType or "").casefold() != "organizational"
    ):
        given, family = split_name(name)
    orcid = next(
        (
            Pid.of("orcid", identifier.nameIdentifier)
            for identifier in creator.nameIdentifiers
            if (identifier.nameIdentifierScheme or "").upper() == "ORCID"
        ),
        None,
    )
    affiliations = [
        org
        for affiliation in creator.affiliation
        if (org := _org(affiliation)) is not None
    ]
    return PersonRef(
        name=name,
        given=given,
        family=family,
        orcid=orcid.value if orcid is not None else None,
        affiliations=affiliations,
    )


def _org(affiliation: Affiliation) -> OrgRef | None:
    name = clean_text(affiliation.name)
    ror = (
        Pid.of("ror", affiliation.affiliationIdentifier)
        if (affiliation.affiliationIdentifierScheme or "").upper() == "ROR"
        else None
    )
    if name is None and ror is None:
        return None
    return OrgRef(name=name, ror=ror.value if ror is not None else None)


def _licenses(model: DataCiteDoi) -> list[License] | None:
    licenses: dict[str, License] = {}
    for rights in model.rightsList:
        raw = next(
            (
                value.strip()
                for value in (rights.rightsIdentifier, rights.rightsUri, rights.rights)
                if value and value.strip()
            ),
            None,
        )
        if raw is None or raw.casefold().startswith("info:eu-repo/"):
            continue
        license = license_of(raw)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _funding(model: DataCiteDoi) -> list[Funding] | None:
    funding: dict[tuple[str | None, str | None], Funding] = {}
    for reference in model.fundingReferences:
        pid = _funder_pid(
            reference.funderIdentifierType or "", reference.funderIdentifier
        )
        award = reference.awardNumber
        if award is not None and award_key(award) is None:
            award = None
        key = (clean_text(reference.funderName), award)
        funding.setdefault(
            key,
            Funding(
                funder_name=key[0],
                funder_ids=[pid] if pid is not None else [],
                award=award,
            ),
        )
    return list(funding.values()) or None


def _funder_pid(identifier_type: str, raw: str | None) -> Pid | None:
    lowered = identifier_type.lower()
    if "ror" in lowered:
        return Pid.of("ror", raw)
    if "fundref" in lowered or "crossref" in lowered:
        return Pid.of("doi", raw)
    return None


def _abstract(model: DataCiteDoi) -> str | None:
    abstracts = [
        d for d in model.descriptions if (d.descriptionType or "") == "Abstract"
    ]
    descriptions = abstracts or model.descriptions
    for description in descriptions:
        if (text := clean_text(description.description)) is not None:
            return text
    return None


def _subjects(model: DataCiteDoi) -> tuple[list[str] | None, list[Topic] | None]:
    """``(keywords, topics)``: a subject with a ``subjectScheme`` is a topic
    of that scheme, its id the classification code or the value URI; the
    rest are free keywords, and ``;``-joined lists split."""
    keywords: list[str] = []
    topics: list[Topic] = []
    seen: set[tuple[str, str]] = set()
    for subject in model.subjects:
        name = clean_text(subject.subject)
        if name is None:
            continue
        scheme = (subject.subjectScheme or "").strip().lower()
        if not scheme:
            for keyword in _split_keywords(name):
                if keyword not in keywords:
                    keywords.append(keyword)
            continue
        id_ = clean_text(subject.classificationCode) or clean_text(subject.valueUri)
        key = (scheme, text_key(name))
        if key in seen:
            continue
        seen.add(key)
        topics.append(Topic(name=name, scheme=scheme, id=id_))
    return keywords or None, topics or None


def _split_keywords(name: str) -> list[str]:
    """``;``-joined keyword lists split into their terms; a value without a
    separator stays one keyword."""
    if ";" not in name:
        return [name]
    return [text for part in name.split(";") if (text := part.strip())]


_PDF_URL = re.compile(r"\.pdf(?:[?#].*)?$", re.IGNORECASE)


def _locations(model: DataCiteDoi, license: License | None) -> list[Location] | None:
    """The record's landing page and the files of ``contentUrl`` as
    repository locations; DataCite DOIs are minted by repositories, so the
    landing kind stays ``repository`` even when the publisher hosts the
    page. The record's single license, when there is one, applies to both."""
    locations: dict[str, Location] = {}
    urls = [clean_text(model.url), *(clean_text(raw) for raw in model.contentUrl)]
    for url in urls:
        if url is None:
            continue
        locations.setdefault(
            url_key(url),
            Location(
                url=url,
                pdf=bool(_PDF_URL.search(url)),
                kind=LocationKind.REPOSITORY,
                license=license,
            ),
        )
    return list(locations.values()) or None


_OPEN_RIGHTS = "info:eu-repo/semantics/openaccess"


def _is_open_rights(model: DataCiteDoi) -> bool | None:
    """``True`` when a rights statement carries the open-access marker."""
    for rights in model.rightsList:
        values = (rights.rightsUri, rights.rights, rights.rightsIdentifier)
        if any((value or "").strip().casefold() == _OPEN_RIGHTS for value in values):
            return True
    return None


def _work_refs(model: DataCiteDoi) -> tuple[list[WorkRef] | None, list[WorkRef] | None]:
    """``(references, cited_by)`` from the ``References`` and
    ``IsReferencedBy``/``IsCitedBy`` relations."""
    references: dict[Hashable, WorkRef] = {}
    cited_by: dict[Hashable, WorkRef] = {}
    for related in model.relatedIdentifiers:
        scheme = SCHEMES.get(related.relatedIdentifierType or "")
        pid = Pid.of(scheme, related.relatedIdentifier) if scheme else None
        if pid is None:
            continue
        relation = related.relationType or ""
        if relation in REFERENCE_RELATIONS:
            bucket = references
        elif relation in CITED_BY_RELATIONS:
            bucket = cited_by
        else:
            continue
        ref = WorkRef(doi=pid.value) if pid.scheme == "doi" else WorkRef(ids=[pid])
        key = work_ref_key(ref)
        if key not in bucket:
            bucket[key] = ref
    return list(references.values()) or None, list(cited_by.values()) or None


def to_record(
    model: DataCiteDoi, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one DataCite DOI record to a :class:`SourceRecord`."""
    doi = Pid.of("doi", model.doi or model.id)
    if doi is None:
        raise ValueError(f"DataCite record without a DOI: {model.id}")
    publisher = model.publisher
    publisher_name: str | None = (
        publisher.name if isinstance(publisher, Publisher) else publisher
    )
    container = model.container
    licenses = _licenses(model)
    license = location_license(licenses)
    keywords, topics = _subjects(model)
    references, cited_by = _work_refs(model)
    supplement = _is_supplement_document(model)
    kind = (None, None) if supplement else _kind(model)
    facts = WorkFacts(
        title=clean_text(model.title),
        subtitle=next(
            (
                clean_text(entry.title)
                for entry in model.titles
                if (entry.titleType or "") == "Subtitle"
            ),
            None,
        ),
        # A figshare "Journal contribution" that supplements another work
        # is a document, not an article.
        type=(
            WorkType.OTHER
            if supplement
            else TYPES.get(model.resource_type or "", WorkType.OTHER)
        ),
        source_type=model.resource_type,
        article_kind=kind[0],
        article_kind_approximate=kind[1],
        issued=_issued(model),
        venue=_venue(model),
        volume=container.volume if container is not None else None,
        issue=container.issue if container is not None else None,
        pages=_pages(container.firstPage, container.lastPage)
        if container is not None
        else None,
        publisher=clean_text(publisher_name),
        abstract=_abstract(model),
        language=language_of(model.language),
        authors=[
            person
            for creator in model.creators
            if (person := _author(creator)) is not None
        ]
        or None,
        keywords=keywords,
        topics=topics,
        licenses=licenses,
        funding=_funding(model),
        locations=_locations(model, license),
        is_oa=_is_open_rights(model),
        references=references,
        cited_by=cited_by,
        metrics=SourceMetrics(
            cited_by_count=model.citationCount,
            references_count=model.referenceCount,
        ),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(model),
        fetched_at=fetched_at,
        links=_links(doi, model),
        facts=facts,
        response_id=response_id,
    )
