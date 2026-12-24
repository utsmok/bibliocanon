"""OpenAIRE research-product records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from datetime import datetime

from bibliofabric.openaire.models.base import Pid as OpenAirePid
from bibliofabric.openaire.models.research_product import (
    AccessRight,
    BestAccessRight,
    Instance,
    ResearchProduct,
)

from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import (
    Funding,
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
from bibliocanon.rules import url_key
from bibliocanon.vocab import (
    award_key,
    clean_text,
    language_of,
    license_of,
    split_name,
    text_key,
)
from bibliocanon.work import (
    Location,
    LocationKind,
    OaStatus,
    SourceMetrics,
    WorkFacts,
    WorkType,
)

SOURCE = "openaire"

#: Instance types that name another version of the folded product family, not
#: the version of record; the primary-DOI search skips them.
PREPRINT_INSTANCE_TYPES = frozenset({"preprint", "research"})

#: OpenAIRE pid schemes mapped to bibliocanon schemes; other schemes (``oai``,
#: ``urn``, ...) name no persistent identifier bibliocanon keeps.
SCHEMES: dict[str, str] = {
    "doi": "doi",
    "pmid": "pmid",
    "pmc": "pmcid",
    "pmcid": "pmcid",
    "arxiv": "arxiv",
    "handle": "handle",
    "isbn": "isbn",
    "mag_id": "mag",
    "openalex": "openalex",
}

TYPES: dict[str, WorkType] = {
    "Article": WorkType.ARTICLE,
    "Preprint": WorkType.PREPRINT,
    "Part of book or chapter of book": WorkType.CHAPTER,
    "Book": WorkType.BOOK,
    "Book chapter": WorkType.CHAPTER,
    "Conference object": WorkType.PROCEEDINGS_ARTICLE,
    "Report": WorkType.REPORT,
    "Thesis": WorkType.DISSERTATION,
    "Dataset": WorkType.DATASET,
    "Software": WorkType.SOFTWARE,
    "Other literature type": WorkType.OTHER,
    "Lecture": WorkType.OTHER,
    "Review": WorkType.REVIEW,
    "Data paper": WorkType.ARTICLE,
    "Technical documentation": WorkType.REPORT,
    "publication": WorkType.ARTICLE,
    "dataset": WorkType.DATASET,
    "software": WorkType.SOFTWARE,
    "other": WorkType.OTHER,
}

#: Instance types that carry a role, as ``(kind, declared)``. ``Article`` and
#: ``Preprint`` cover most roles and only imply research; ``Review`` states
#: the role. OpenAIRE takes the labels from the COAR resource types,
#: https://vocabularies.coar-repositories.org/resource_types/
KINDS: dict[str, tuple[ArticleKind, bool]] = {
    "Article": (ArticleKind.RESEARCH, False),
    "Preprint": (ArticleKind.RESEARCH, False),
    "Review": (ArticleKind.REVIEW, True),
}


def _pid(scheme: str, raw: str | None) -> Pid | None:
    """Normalize one OpenAIRE pid; ``None`` for schemes bibliocanon skips."""
    canonical = SCHEMES.get(scheme.lower())
    if canonical is None:
        return None
    return Pid.of(canonical, raw)


def _pids(entries: list[OpenAirePid]) -> list[Pid]:
    return [
        pid
        for entry in entries
        if (pid := _pid(entry.scheme or "", entry.value)) is not None
    ]


def _primary_doi(model: ResearchProduct) -> Pid | None:
    """The DOI that names the product: the single top-level DOI, else the DOI
    of the first instance whose type is not a preprint."""
    top_level = [pid for pid in _pids(model.pids) if pid.scheme == "doi"]
    if len(top_level) == 1:
        return top_level[0]
    for instance in model.instances:
        label = (instance.type or "").strip().lower()
        if label in PREPRINT_INSTANCE_TYPES:
            continue
        for pid in _pids(instance.pids):
            if pid.scheme == "doi":
                return pid
    return None


def _links(model: ResearchProduct) -> list[Link]:
    """``openaire:<id>`` and the primary DOI are ``same``; every other
    identifier of the folded product family names another version."""
    links: dict[tuple[str, str], Link] = {}
    openaire = Pid.of("openaire", model.id)
    if openaire is not None:
        links[("openaire", openaire.value)] = Link(kind=LinkKind.SAME, pid=openaire)
    primary = _primary_doi(model)
    if primary is not None:
        links.setdefault(("doi", primary.value), Link(kind=LinkKind.SAME, pid=primary))
    versions = [*_pids(model.pids)]
    for instance in model.instances:
        versions.extend(_pids(instance.pids))
        versions.extend(_pids(instance.alternate_identifiers))
    for pid in versions:
        if pid.scheme == "doi" and primary is not None and pid.value == primary.value:
            continue
        links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.VERSION, pid=pid))
    return list(links.values())


def _record_id(model: ResearchProduct) -> str:
    if not model.id:
        raise ValueError(f"OpenAIRE product without an id: {model.main_title}")
    return model.id


def _primary_instance(model: ResearchProduct) -> Instance | None:
    """The instance the primary DOI comes from, else the first non-preprint."""
    primary = _primary_doi(model)
    fallback = None
    for instance in model.instances:
        label = (instance.type or "").strip().lower()
        if label in PREPRINT_INSTANCE_TYPES:
            continue
        if fallback is None:
            fallback = instance
        if primary is not None and any(
            pid.scheme == "doi" and pid.value == primary.value
            for pid in _pids(instance.pids)
        ):
            return instance
    return fallback


def _venue(model: ResearchProduct) -> VenueRef | None:
    container = model.container
    name = clean_text(container.name)
    issns = [
        pid.value
        for raw in (container.issn_printed, container.issn_online)
        if (pid := Pid.of("issn", raw)) is not None
    ]
    issn_l = Pid.of("issn", container.issn_linking)
    if name is None and not issns and issn_l is None:
        return None
    return VenueRef(
        name=name,
        issns=issns,
        issn_l=issn_l.value if issn_l is not None else None,
    )


def _pages(model: ResearchProduct) -> str | None:
    container = model.container
    return (
        f"{container.sp}-{container.ep}"
        if container.sp and container.ep
        else container.sp or container.ep
    )


def _authors(model: ResearchProduct) -> list[PersonRef] | None:
    authors: list[PersonRef] = []
    for author in model.authors:
        full_name = clean_text(author.full_name)
        if full_name is None:
            continue
        given = clean_text(author.name)
        family = clean_text(author.surname)
        if given is None and family is None:
            given, family = split_name(full_name)
        orcid_pending = False
        orcid: Pid | None = None
        if author.pid is not None and author.pid.id is not None:
            scheme = (author.pid.id.scheme or "").lower()
            if scheme == "orcid":
                orcid = Pid.of("orcid", author.pid.id.value)
            elif scheme == "orcid_pending":
                orcid = Pid.of("orcid", author.pid.id.value)
                orcid_pending = orcid is not None
        name = " ".join(part for part in (given, family) if part) or full_name
        authors.append(
            PersonRef(
                name=name,
                given=given,
                family=family,
                orcid=orcid.value if orcid is not None else None,
                orcid_pending=orcid_pending,
            )
        )
    return authors or None


def _licenses(model: ResearchProduct) -> list[License] | None:
    licenses: dict[str, License] = {}
    for instance in model.instances:
        license = license_of(instance.license)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _funding(model: ResearchProduct) -> list[Funding] | None:
    if not model.projects:
        return None
    funding: dict[tuple[str | None, str | None], Funding] = {}
    for project in model.projects:
        award = project.code
        if award is not None and award_key(award) is None:
            award = None
        # Some records name the grant only by its acronym; that beats nothing.
        name = clean_text(project.funder) or clean_text(project.acronym)
        key = (name, award)
        funding.setdefault(key, Funding(funder_name=key[0], funder_ids=[], award=award))
    return list(funding.values()) or None


def _abstract(model: ResearchProduct) -> str | None:
    for description in model.descriptions:
        if (text := clean_text(description)) is not None:
            return text
    return None


#: ``subjects[].subject.scheme`` values that name a controlled scheme;
#: everything else (``keyword`` and friends) is a free keyword.
TOPIC_SCHEMES: dict[str, str] = {"fos": "fos", "sdg": "sdg", "mesh": "mesh"}

_SCHEME_LABEL = re.compile(
    r"^(?P<label>FOS|SDG|MeSH):\s*(?P<rest>\S.*)$", re.IGNORECASE
)


def _subjects(model: ResearchProduct) -> tuple[list[str] | None, list[Topic] | None]:
    """``(keywords, topics)``: scheme-carrying subjects become topics, and
    Zenodo-style ``FOS: ...`` labels move to their scheme too. Some records
    pack several keywords into one ``;``-joined value; those split."""
    keywords: list[str] = []
    topics: list[Topic] = []
    seen_topics: set[tuple[str, str]] = set()
    for subject in model.subjects:
        entry = subject.subject
        if entry is None:
            continue
        name = clean_text(entry.value)
        if name is None:
            continue
        scheme = TOPIC_SCHEMES.get((entry.scheme or "").strip().lower())
        if scheme is None and (label := _SCHEME_LABEL.match(name)):
            scheme = TOPIC_SCHEMES.get(label["label"].lower())
            name = label["rest"].strip()
        if scheme is None:
            for keyword in _split_keywords(name):
                if keyword not in keywords:
                    keywords.append(keyword)
            continue
        key = (scheme, text_key(name))
        if key not in seen_topics:
            seen_topics.add(key)
            topics.append(Topic(name=name, scheme=scheme))
    return keywords or None, topics or None


def _split_keywords(name: str) -> list[str]:
    """``;``-joined keyword lists split into their terms; a value without a
    separator stays one keyword."""
    if ";" not in name:
        return [name]
    return [text for part in name.split(";") if (text := part.strip())]


_PDF_URL = re.compile(r"\.pdf(?:[?#].*)?$", re.IGNORECASE)

_OPEN_ACCESS_RIGHTS = frozenset({"open"})
_CLOSED_ACCESS_RIGHTS = frozenset({"closed", "restricted", "embargo"})


def _instance_is_oa(access_right: AccessRight | BestAccessRight) -> bool | None:
    label = (access_right.label or "").strip().casefold()
    if label in _OPEN_ACCESS_RIGHTS:
        return True
    if label in _CLOSED_ACCESS_RIGHTS:
        return False
    return None


def _location_kind(
    instance: Instance, host: str | None, venue: str | None
) -> LocationKind:
    """A preprint instance sits on a preprint server; a host that is the
    venue itself is the publisher; everything else is a repository."""
    if (instance.type or "").strip().casefold() == "preprint":
        return LocationKind.PREPRINT
    if host is not None and venue is not None and text_key(host) == text_key(venue):
        return LocationKind.PUBLISHER
    return LocationKind.REPOSITORY


def _locations(model: ResearchProduct) -> list[Location] | None:
    """One Location per instance URL: the full text wins no role here, the
    URL shape decides between a landing page and a PDF."""
    venue = clean_text(model.container.name)
    locations: dict[str, Location] = {}
    for instance in model.instances:
        host = clean_text(instance.hosted_by.value)
        kind = _location_kind(instance, host, venue)
        license = license_of(instance.license)
        is_oa = _instance_is_oa(instance.access_right)
        for raw in instance.urls:
            url = raw.strip()
            if not url:
                continue
            locations.setdefault(
                url_key(url),
                Location(
                    url=url,
                    pdf=bool(_PDF_URL.search(url)),
                    kind=kind,
                    host=host,
                    license=license,
                    is_oa=is_oa,
                ),
            )
    return list(locations.values()) or None


def _oa_status(model: ResearchProduct) -> OaStatus | None:
    """The open access color under the open gate: the color counts only
    when the work is open, and a diamond journal outranks it. A closed or
    restricted access right maps to ``closed``; an unknown one (``UNKNOWN``,
    ``UNDETERMINED``, ``NOT AVAILABLE``) maps to ``None``."""
    label = (model.best_access_right.label or "").strip().casefold()
    if not label:
        return None
    if label in _CLOSED_ACCESS_RIGHTS:
        return OaStatus.CLOSED
    if label not in _OPEN_ACCESS_RIGHTS:
        return None
    if model.is_in_diamond_journal or model.in_diamond_journal:
        return OaStatus.DIAMOND
    color = (model.open_access_color or "").strip().casefold()
    try:
        return OaStatus(color)
    except ValueError:
        return None


def to_record(
    model: ResearchProduct, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAIRE research product to a :class:`SourceRecord`."""
    instance = _primary_instance(model)
    source_type = (instance.type if instance is not None else "") or model.type or None
    kind = KINDS.get(source_type or "")
    work_type = TYPES.get(
        source_type or "", TYPES.get(model.type or "", WorkType.OTHER)
    )
    citation_count = model.indicators.citation_impact.citation_count
    keywords, topics = _subjects(model)
    access_right = (model.best_access_right.label or "").strip().casefold() or None
    facts = WorkFacts(
        title=clean_text(model.main_title),
        subtitle=clean_text(model.sub_title),
        type=work_type,
        source_type=source_type,
        article_kind=kind[0] if kind else None,
        article_kind_approximate=not kind[1] if kind else None,
        issued=PartialDate.parse(model.publication_date),
        venue=_venue(model),
        volume=model.container.vol,
        issue=model.container.iss,
        pages=_pages(model),
        publisher=clean_text(model.publisher),
        abstract=_abstract(model),
        language=language_of(model.language.code),
        authors=_authors(model),
        keywords=keywords,
        topics=topics,
        licenses=_licenses(model),
        funding=_funding(model),
        locations=_locations(model),
        is_oa=_instance_is_oa(model.best_access_right),
        oa_status=_oa_status(model),
        metrics=SourceMetrics(
            cited_by_count=int(citation_count) if citation_count is not None else None,
            oa_status=(model.open_access_color or "").strip().lower() or None,
            access_right=access_right,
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
