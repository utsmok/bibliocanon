"""OAI-PMH ``oai_cerif_openaire`` records as :class:`~bibliocanon.record.SourceRecord`.

The OpenAIRE CERIF-XML profile is the metadata format of Dutch CRIS
repositories such as Pure. A record payload is one CRIS entity:
publications and products become works, persons become person records,
organisation units become organization records, and projects become
project records.
"""

from __future__ import annotations

from datetime import datetime

from bibliofabric.oai import OaiRecord
from bibliofabric.oai_cerif import (
    CerifEntity,
    CerifFunding,
    CerifOrgUnit,
    CerifPerson,
    CerifProduct,
    CerifProject,
    CerifPublication,
)

from bibliocanon.adapters.project._shared import award_link, dates as project_dates
from bibliocanon.article_kind import kind_from_label
from bibliocanon.model import (
    Affiliation,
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
from bibliocanon.organization import OrganizationFacts
from bibliocanon.person import PersonFacts
from bibliocanon.project import ProjectFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text, language_of, license_of
from bibliocanon.work import (
    Location,
    LocationKind,
    OaStatus,
    SourceMetrics,
    WorkFacts,
    WorkType,
)

from .oai import SOURCE

_COAR = "http://purl.org/coar/resource_type/"

#: COAR resource type codes, keyed by the URI's last segment. A code the
#: table omits maps to :attr:`WorkType.OTHER`; the raw URI stays in
#: ``source_type`` either way.
PUBLICATION_TYPES: dict[str, WorkType] = {
    # Articles.
    "c_6501": WorkType.ARTICLE,  # journal article
    "c_2df8fbb1": WorkType.ARTICLE,  # research article
    "c_beb9": WorkType.ARTICLE,  # data paper
    "c_7bab": WorkType.ARTICLE,  # software paper
    "43KC-T6DC": WorkType.ARTICLE,  # magazine article
    "c_998f": WorkType.ARTICLE,  # newspaper article
    # Reviews and peer review.
    "c_dcae04bc": WorkType.REVIEW,  # review article
    "c_efa0": WorkType.PEER_REVIEW,  # review
    "H9BQ-739P": WorkType.PEER_REVIEW,  # peer review
    # Books and parts.
    "c_2f33": WorkType.BOOK,
    "c_3248": WorkType.CHAPTER,  # book part
    "c_f744": WorkType.PROCEEDINGS,  # conference proceedings
    "c_5794": WorkType.PROCEEDINGS_ARTICLE,  # conference paper
    "c_18cp": WorkType.PROCEEDINGS_ARTICLE,  # conference paper not in proceedings
    "c_c94f": WorkType.PROCEEDINGS_ARTICLE,  # conference output
    "c_816b": WorkType.PREPRINT,
    "c_46ec": WorkType.DISSERTATION,  # thesis
    "c_7a1f": WorkType.DISSERTATION,  # bachelor thesis
    "c_bdcc": WorkType.DISSERTATION,  # master thesis
    "c_db06": WorkType.DISSERTATION,  # doctoral thesis
    "c_545b": WorkType.LETTER,  # letter to the editor
    "c_0857": WorkType.LETTER,
    "c_b239": WorkType.EDITORIAL,
    "c_7acd": WorkType.ERRATUM,  # corrigendum
    # Reports.
    "c_93fc": WorkType.REPORT,
    "c_8042": WorkType.REPORT,  # working paper
    "c_71bd": WorkType.REPORT,  # technical documentation
    "c_18gh": WorkType.REPORT,  # technical report
    "c_18ws": WorkType.REPORT,  # research report
    "c_186u": WorkType.REPORT,  # policy report
    "c_18op": WorkType.REPORT,  # project deliverable
    "c_18wz": WorkType.REPORT,  # memorandum
    "c_7877": WorkType.REPORT,  # clinical study
    "c_ab20": WorkType.REPORT,  # data management plan
    # Everything else the profile allows: journals and magazines are channels,
    # posters and presentations have no canonical type, and patents, media,
    # and miscellany stay OTHER.
    "c_0640": WorkType.OTHER,  # journal
    "c_2cd9": WorkType.OTHER,  # magazine
    "c_2fe3": WorkType.OTHER,  # newspaper
    "QX5C-AR31": WorkType.OTHER,  # other periodical
    "c_6670": WorkType.OTHER,  # conference poster
    "c_18co": WorkType.OTHER,  # conference poster not in proceedings
    "R60J-J5BD": WorkType.OTHER,  # conference presentation
    "c_ba08": WorkType.OTHER,  # book review
    "D97F-VB57": WorkType.OTHER,  # commentary
    "c_18cf": WorkType.OTHER,  # text
    "c_0040": WorkType.OTHER,  # manuscript
    "c_8544": WorkType.OTHER,  # lecture
    "c_86bc": WorkType.OTHER,  # bibliography
    "c_6947": WorkType.OTHER,  # blog post
    "c_1162": WorkType.OTHER,  # annotation
    "c_15cd": WorkType.OTHER,  # patent
    "c_18cc": WorkType.OTHER,  # sound
    "c_18cd": WorkType.OTHER,  # musical composition
    "c_18cw": WorkType.OTHER,  # musical notation
    "c_393c": WorkType.OTHER,  # workflow
    "c_e9a0": WorkType.OTHER,  # interactive resource
    "c_e059": WorkType.OTHER,  # learning object
    "8KJG-QS0Y": WorkType.OTHER,  # research instrument
    "c_baaf": WorkType.OTHER,  # research proposal
    "6NC7-GK9S": WorkType.OTHER,  # transcription
    "c_12cc": WorkType.OTHER,  # cartographic material
    "c_12cd": WorkType.OTHER,  # map
    "c_1843": WorkType.OTHER,  # other
}

PRODUCT_TYPES: dict[str, WorkType] = {
    "c_ddb1": WorkType.DATASET,
    "c_5ce6": WorkType.SOFTWARE,
    "c_c950": WorkType.SOFTWARE,  # research software
    "QH80-2R4E": WorkType.SOFTWARE,  # source code
}

#: COAR access right codes: the label the source states, whether the work is
#: free to read, and the :class:`OaStatus` only where the label decides it.
ACCESS_RIGHTS: dict[str, tuple[str, bool, OaStatus | None]] = {
    "c_abf2": ("open access", True, None),
    "c_16ea": ("restricted access", False, None),
    "c_f1cf": ("embargoed access", False, None),
    "c_14cb": ("closed access", False, OaStatus.CLOSED),
}


def _code(uri: str | None) -> str | None:
    """The last segment of a COAR URI (``c_6501`` from the full ``http://`` form)."""
    if uri is None:
        return None
    return uri.strip().rstrip("/").rpartition("/")[2] or None


def _type(
    uri: str | None, table: dict[str, WorkType]
) -> tuple[WorkType | None, str | None]:
    """The mapped canonical type and the raw URI for ``source_type``."""
    if uri is None or not uri.strip():
        return None, None
    code = _code(uri)
    return table.get(code, WorkType.OTHER) if code is not None else None, uri.strip()


def _text(values: list[str]) -> str | None:
    for raw in values:
        if text := clean_text(raw):
            return text
    return None


def _localized(values: list) -> str | None:
    """The first non-empty localized value of a repeatable element."""
    for item in values:
        if text := clean_text(str(item.value)):
            return text
    return None


def _issued(date: str | None) -> PartialDate | None:
    return PartialDate.parse(date)


def _issns(values: list[str]) -> list[str]:
    issns: list[str] = []
    for raw in values:
        pid = Pid.of("issn", raw)
        if pid is not None and pid.value not in issns:
            issns.append(pid.value)
    return issns


def _venue(publication: CerifPublication) -> VenueRef | None:
    """The journal from ``PublishedIn``, or the book or proceedings from ``PartOf``.

    The ISSNs the record itself carries name the journal, so they fill in
    when the container states none.
    """
    container = publication.published_in or publication.part_of
    name = _localized(container.titles) if container is not None else None
    issns = _issns(publication.issns) or (
        _issns(container.issns) if container is not None else []
    )
    if name is None and not issns:
        return None
    return VenueRef(name=name, issns=issns)


def _pages(publication: CerifPublication) -> str | None:
    if publication.start_page and publication.end_page:
        return f"{publication.start_page}-{publication.end_page}"
    return publication.start_page or publication.end_page


def _org_ref(unit: CerifOrgUnit) -> OrgRef:
    ror = Pid.of("ror", unit.ror_id)
    return OrgRef(
        name=_localized(unit.names), ror=ror.value if ror is not None else None
    )


def _person_ref(
    person: CerifPerson | None, display_name: str | None
) -> PersonRef | None:
    """One contributor as a :class:`~bibliocanon.model.PersonRef`."""
    orcid = Pid.of("orcid", person.orcid if person is not None else None)
    if person is not None and person.name is not None:
        given = " ".join(
            part for part in (person.name.first_names, person.name.other_names) if part
        )
        family = person.name.family_names or None
        name = " ".join(part for part in (given, family) if part)
    elif display_name and clean_text(display_name):
        name = clean_text(display_name) or ""
        given, family = (None, None)
    else:
        return None
    return PersonRef(
        name=name,
        given=given or None,
        family=family,
        orcid=orcid.value if orcid is not None else None,
    )


def _authors(contributors: list) -> list[PersonRef] | None:
    """Contributors of one role as authors, with their affiliations.

    An organisation contributor (a corporate author) keeps its name.
    """
    authors: list[PersonRef] = []
    for contributor in contributors:
        person = _person_ref(contributor.person, contributor.display_name)
        if person is None and contributor.org_unit is not None:
            unit = contributor.org_unit
            name = _localized(unit.names)
            if not name:
                continue
            person = PersonRef(name=name)
        if person is None:
            continue
        affiliations = [
            *contributor.affiliations,
            *(contributor.person.affiliations if contributor.person else []),
        ]
        person = person.model_copy(
            update={
                "affiliations": [
                    _org_ref(unit) for unit in affiliations if _localized(unit.names)
                ]
            }
        )
        authors.append(person)
    return authors or None


def _publisher(contributors: list) -> str | None:
    for contributor in contributors:
        name = (
            _localized(contributor.org_unit.names)
            if contributor.org_unit is not None
            else None
        ) or (
            clean_text(contributor.display_name) if contributor.display_name else None
        )
        if name:
            return name
    return None


def _identifier_links(**pids: str | None) -> list[Link]:
    """The identifiers that name the work itself as ``same`` links."""
    links: list[Link] = []
    for scheme, raw in pids.items():
        pid = Pid.of(scheme, raw)
        if pid is not None:
            links.append(Link(kind=LinkKind.SAME, pid=pid))
    return links


def _licenses(values: list[str]) -> list[License] | None:
    licenses: dict[str, License] = {}
    for raw in values:
        license = license_of(raw)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _access(uri: str | None) -> tuple[bool | None, SourceMetrics | None]:
    """``(is_oa, metrics)`` from the COAR access right URI."""
    code = _code(uri)
    if code is None:
        return None, None
    label, is_oa, status = ACCESS_RIGHTS.get(code, (uri or code, None, None))
    return is_oa, SourceMetrics(
        access_right=label, oa_status=status.value if status else None
    )


def _keywords(subjects: list[str], keywords: list) -> list[str] | None:
    keywords_out: list[str] = []
    for raw in [*subjects, *(str(item.value) for item in keywords)]:
        if (text := clean_text(raw)) and text not in keywords_out:
            keywords_out.append(text)
    return keywords_out or None


def _funding_entry(name: str | None, identifiers: list) -> Funding:
    funder_ids: list[Pid] = []
    for identifier in identifiers:
        type_ = (identifier.type or "").lower()
        if "fundref" in type_ or "doi" in type_:
            pid = Pid.of("doi", identifier.value)
        elif "ror" in type_:
            pid = Pid.of("ror", identifier.value)
        else:
            pid = None
        if pid is not None and pid not in funder_ids:
            funder_ids.append(pid)
    return Funding(funder_name=name, funder_ids=funder_ids)


def _funding(entries: list) -> list[Funding] | None:
    """Projects and funding streams of ``OriginatesFrom`` as funding entries.

    A CRIS project is not a funder, but bibliocanon keeps one ``funding``
    list, so a project lands there under its title or acronym, the way the
    OpenAIRE adapter keeps grant data.
    """
    funding: dict[tuple[str | None, str | None], Funding] = {}
    for entry in entries:
        if isinstance(entry, CerifProject):
            name = _localized(entry.titles) or entry.acronym
            item = _funding_entry(clean_text(name) if name else None, entry.identifiers)
        elif isinstance(entry, CerifFunding):
            name = _localized(entry.names) or entry.acronym
            item = _funding_entry(clean_text(name) if name else None, entry.identifiers)
        else:  # pragma: no cover - the union has no other members today
            continue
        if item.funder_name is None and not item.funder_ids:
            continue  # "no specific grant" placeholders and other empty streams
        funding.setdefault((item.funder_name, item.award), item)
    return list(funding.values()) or None


def _location(url: str | None, repository: str | None) -> Location | None:
    """The repository landing page as one location; identifiers are links, not copies."""
    text = url.strip() if url else ""
    if not text.startswith("http"):
        return None
    return Location(
        url=text,
        pdf=text.lower().split("?")[0].endswith(".pdf"),
        kind=LocationKind.REPOSITORY,
        host=repository,
    )


def _record_id(record: OaiRecord) -> str:
    header = record.header
    identifier = header.identifier if header is not None else None
    if identifier is None or not identifier.strip():
        raise ValueError("OAI record without a header identifier")
    return identifier.strip()


def _publication_work(
    record: OaiRecord,
    publication: CerifPublication,
    *,
    fetched_at: datetime,
    repository: str | None,
    response_id: int | None,
) -> SourceRecord:
    """One CERIF publication as a work record."""
    work_type, source_type = _type(publication.type, PUBLICATION_TYPES)
    kind = kind_from_label(publication.type)
    is_oa, metrics = _access(publication.access_right)
    licenses = _licenses(publication.licenses)
    venue = _venue(publication)
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(record),
        fetched_at=fetched_at,
        response_id=response_id,
        links=_identifier_links(
            doi=publication.doi, handle=publication.handle, pmcid=publication.pmcid
        ),
        facts=WorkFacts(
            title=_localized(publication.titles),
            subtitle=_localized(publication.subtitles),
            type=work_type,
            source_type=source_type,
            article_kind=kind,
            article_kind_approximate=True if kind is not None else None,
            issued=_issued(publication.publication_date),
            venue=venue,
            volume=publication.volume or None,
            issue=publication.issue or None,
            pages=_pages(publication),
            publisher=_publisher(publication.publishers),
            abstract=_localized(publication.abstracts),
            language=language_of(publication.language),
            authors=_authors(publication.authors),
            licenses=licenses,
            funding=_funding(publication.originates_from),
            keywords=_keywords(publication.subjects, publication.keywords),
            locations=[location]
            if (location := _location(publication.url, repository)) is not None
            else None,
            is_oa=is_oa,
            metrics=metrics,
        ),
    )


def _product_work(
    record: OaiRecord,
    product: CerifProduct,
    *,
    fetched_at: datetime,
    repository: str | None,
    response_id: int | None,
) -> SourceRecord:
    """One CERIF product (dataset, software, or other output) as a work record."""
    work_type, source_type = _type(product.type, PRODUCT_TYPES)
    is_oa, metrics = _access(product.access_right)
    language = language_of(_text(product.languages))
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(record),
        fetched_at=fetched_at,
        response_id=response_id,
        links=_identifier_links(
            doi=product.doi,
            handle=product.handle,
            ark=product.ark,
        ),
        facts=WorkFacts(
            title=_localized(product.names),
            type=work_type,
            source_type=source_type,
            language=language,
            authors=_authors(product.creators),
            publisher=_publisher(product.publishers),
            abstract=_localized(product.descriptions),
            licenses=_licenses(product.licenses),
            funding=_funding(product.originates_from),
            keywords=_keywords(product.subjects, product.keywords),
            locations=[location]
            if (location := _location(product.url, repository)) is not None
            else None,
            is_oa=is_oa,
            metrics=metrics,
        ),
    )


def _person_record(
    record: OaiRecord,
    person: CerifPerson,
    *,
    fetched_at: datetime,
    response_id: int | None,
) -> SourceRecord:
    """One CERIF person record as a person record."""
    ref = _person_ref(person, None)
    if ref is None:
        raise ValueError(f"CERIF person {_record_id(record)} carries no name")
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(record),
        fetched_at=fetched_at,
        response_id=response_id,
        links=_identifier_links(orcid=person.orcid, isni=person.isni),
        facts=PersonFacts(
            name=ref.name,
            given=ref.given,
            family=ref.family,
            affiliations=[
                Affiliation(org=_org_ref(unit))
                for unit in person.affiliations
                if _localized(unit.names)
            ]
            or None,
        ),
    )


def _orgunit_record(
    record: OaiRecord,
    unit: CerifOrgUnit,
    *,
    fetched_at: datetime,
    response_id: int | None,
) -> SourceRecord:
    """One CERIF organisation unit as an organization record."""
    name = _localized(unit.names)
    if name is None:
        raise ValueError(f"CERIF orgunit {_record_id(record)} carries no name")
    fundref = next(
        (
            Pid.of("doi", identifier.value)
            for identifier in unit.identifiers
            if "fundref" in (identifier.type or "").lower()
        ),
        None,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(record),
        fetched_at=fetched_at,
        response_id=response_id,
        links=_identifier_links(ror=unit.ror_id, isni=unit.isni)
        + ([Link(kind=LinkKind.SAME, pid=fundref)] if fundref is not None else []),
        facts=OrganizationFacts(
            name=name,
            other_names=[
                text for item in unit.names[1:] if (text := clean_text(str(item.value)))
            ]
            or None,
            acronyms=[unit.acronym] if unit.acronym else None,
        ),
    )


def _project_record(
    record: OaiRecord,
    project: CerifProject,
    *,
    fetched_at: datetime,
    response_id: int | None,
) -> SourceRecord:
    """Map one ``cerif:Project`` record to :class:`ProjectFacts` (BC-73)."""
    links: dict[tuple[str, str], Link] = {}

    def add_link(link: Link | None) -> None:
        if link is not None:
            links.setdefault((link.pid.scheme, link.pid.value), link)

    code: str | None = None
    for identifier in project.identifiers:
        id_type = (identifier.type or "").lower()
        value = clean_text(identifier.value)
        if not value:
            continue
        if "raid" in id_type:
            add_link(
                Link(kind=LinkKind.SAME, pid=pid)
                if (pid := Pid.of("raid", value))
                else None
            )
        elif "doi" in id_type:
            add_link(
                Link(kind=LinkKind.SAME, pid=pid)
                if (pid := Pid.of("doi", value))
                else None
            )
        elif "openaire" in id_type:
            add_link(
                Link(kind=LinkKind.SAME, pid=pid)
                if (pid := Pid.of("openaire", value))
                else None
            )
        elif code is None and any(
            token in id_type for token in ("grant", "award", "contract", "code")
        ):
            code = value

    funder: OrgRef | None = None
    funder_doi: str | None = None
    programme: str | None = None
    for entry in project.funded_by:
        entry_name = _localized(entry.names) or clean_text(entry.acronym)
        entry_ror: str | None = None
        entry_fundref: str | None = None
        for identifier in entry.identifiers:
            id_type = (identifier.type or "").lower()
            if "ror" in id_type and entry_ror is None:
                ror_pid = Pid.of("ror", identifier.value)
                entry_ror = ror_pid.value if ror_pid is not None else None
            elif ("fundref" in id_type or "doi" in id_type) and entry_fundref is None:
                doi_pid = Pid.of("doi", identifier.value)
                entry_fundref = doi_pid.value if doi_pid is not None else None
        if funder is None and (entry_name or entry_ror):
            funder = OrgRef(name=entry_name, ror=entry_ror)
            funder_doi = entry_fundref
        if programme is None and entry.acronym:
            cleaned_acronym = clean_text(entry.acronym)
            if cleaned_acronym and cleaned_acronym != entry_name:
                programme = cleaned_acronym

    if code is not None:
        add_link(
            award_link(
                fundref=funder_doi,
                ror=funder.ror if funder is not None else None,
                name=funder.name if funder is not None else None,
                code=code,
            )
        )

    participants: list[OrgRef] = []
    seen_participants: set[tuple[str | None, str | None]] = set()
    for contributor in project.consortium:
        org_ref: OrgRef | None = None
        if contributor.org_unit is not None and _localized(contributor.org_unit.names):
            org_ref = _org_ref(contributor.org_unit)
        elif contributor.display_name and (
            name := clean_text(contributor.display_name)
        ):
            org_ref = OrgRef(name=name)
        if org_ref is not None:
            key = (org_ref.ror, org_ref.name)
            if key not in seen_participants:
                seen_participants.add(key)
                participants.append(org_ref)

    start, end = project_dates(
        PartialDate.parse(project.start_date),
        PartialDate.parse(project.end_date),
    )
    facts = ProjectFacts(
        title=_localized(project.titles),
        acronym=clean_text(project.acronym),
        code=code,
        funder=funder,
        programme=programme,
        start=start,
        end=end,
        investigators=_authors(project.team),
        participants=participants or None,
        abstract=_localized(project.abstracts),
        keywords=_keywords(project.subjects, project.keywords),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(record),
        fetched_at=fetched_at,
        response_id=response_id,
        links=list(links.values()),
        facts=facts,
    )


def oai_cerif_record(
    record: OaiRecord,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
    repository: str | None = None,
) -> SourceRecord:
    """Map one ``oai_cerif_openaire`` record to a source record.

    Publications and products become works, persons become person
    records, organisation units become organization records, and
    projects become project records.
    """
    entity: CerifEntity | None = record.cerif
    if entity is None:
        raise ValueError(
            f"OAI record {_record_id(record)} carries no typed CERIF payload"
        )
    if isinstance(entity, CerifPublication):
        return _publication_work(
            record,
            entity,
            fetched_at=fetched_at,
            repository=repository,
            response_id=response_id,
        )
    if isinstance(entity, CerifProduct):
        return _product_work(
            record,
            entity,
            fetched_at=fetched_at,
            repository=repository,
            response_id=response_id,
        )
    if isinstance(entity, CerifPerson):
        return _person_record(
            record, entity, fetched_at=fetched_at, response_id=response_id
        )
    if isinstance(entity, CerifOrgUnit):
        return _orgunit_record(
            record, entity, fetched_at=fetched_at, response_id=response_id
        )
    return _project_record(
        record, entity, fetched_at=fetched_at, response_id=response_id
    )


__all__ = ["oai_cerif_record"]
