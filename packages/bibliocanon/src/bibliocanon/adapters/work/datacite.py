"""DataCite DOI records as :class:`~bibliocanon.record.SourceRecord`."""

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
from bibliocanon.vocab import (
    award_key,
    clean_text,
    language_of,
    license_of,
    split_name,
)
from bibliocanon.work import SourceMetrics, WorkFacts, WorkType
from bibliofabric.datacite.models.doi import (
    Affiliation,
    Creator,
    DataCiteDoi,
    Publisher,
)

SOURCE = "datacite"

VERSION_RELATIONS = (
    "HasVersion",
    "IsVersionOf",
    "IsNewVersionOf",
    "IsPreviousVersionOf",
)
PART_RELATIONS = ("IsPartOf", "HasPart")
SUPPLEMENT_RELATIONS = ("IsSupplementTo", "IsSupplementedBy")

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
        relation = related.relationType or None
        links.setdefault(
            (pid.scheme, pid.value, relation),
            Link(kind=kind, pid=pid, relation=relation),
        )
    return list(links.values())


def _link_kind(relation: str) -> LinkKind:
    """The kind for one DataCite relation type; unknown types stay ``related``."""
    if relation in VERSION_RELATIONS:
        return LinkKind.VERSION
    if relation in PART_RELATIONS:
        return LinkKind.PART
    if relation in SUPPLEMENT_RELATIONS:
        return LinkKind.SUPPLEMENT
    return LinkKind.RELATED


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
    pages = _pages(container.firstPage, container.lastPage)
    if (
        name is None
        and not issns
        and pages is None
        and container.volume is None
        and container.issue is None
    ):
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
    if not given and not family:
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
        license = license_of(
            rights.rightsIdentifier or rights.rights or rights.rightsUri
        )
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
        type=TYPES.get(model.resource_type or "", WorkType.OTHER),
        source_type=model.resource_type,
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
        licenses=_licenses(model),
        funding=_funding(model),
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
