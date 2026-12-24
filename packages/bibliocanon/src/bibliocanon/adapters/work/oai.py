"""OAI-PMH ``oai_dc`` records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import html
import re
from datetime import datetime
from urllib.parse import urlsplit

from bibliofabric.oai import OaiDublinCore, OaiRecord

from bibliocanon.article_kind import ArticleKind, kind_from_label
from bibliocanon.model import (
    License,
    Link,
    LinkKind,
    PartialDate,
    PersonRef,
    Pid,
    VenueRef,
)
from bibliocanon.record import SourceRecord
from bibliocanon.rules import url_key
from bibliocanon.vocab import (
    clean_text,
    language_of,
    license_of,
    location_license,
    split_name,
)
from bibliocanon.work import (
    Location,
    LocationKind,
    SourceMetrics,
    WorkFacts,
    WorkType,
)

SOURCE = "oai"

#: The dc:identifier schemes that name this record's work itself.
IDENTITY_SCHEMES = frozenset({"doi", "handle", "arxiv", "pmid", "pmcid"})

TYPES: dict[str, WorkType] = {
    # The info:eu-repo/semantics/* vocabulary of DRIVER/OpenAIRE.
    "info:eu-repo/semantics/article": WorkType.ARTICLE,
    "info:eu-repo/semantics/annotation": WorkType.OTHER,
    "info:eu-repo/semantics/bachelorthesis": WorkType.DISSERTATION,
    "info:eu-repo/semantics/book": WorkType.BOOK,
    "info:eu-repo/semantics/bookpart": WorkType.CHAPTER,
    "info:eu-repo/semantics/conferenceobject": WorkType.PROCEEDINGS_ARTICLE,
    "info:eu-repo/semantics/contributiontoperiodical": WorkType.ARTICLE,
    "info:eu-repo/semantics/dataset": WorkType.DATASET,
    "info:eu-repo/semantics/doctoralthesis": WorkType.DISSERTATION,
    "info:eu-repo/semantics/lecture": WorkType.OTHER,
    "info:eu-repo/semantics/masterthesis": WorkType.DISSERTATION,
    "info:eu-repo/semantics/other": WorkType.OTHER,
    "info:eu-repo/semantics/preprint": WorkType.PREPRINT,
    "info:eu-repo/semantics/report": WorkType.REPORT,
    "info:eu-repo/semantics/review": WorkType.PEER_REVIEW,
    "info:eu-repo/semantics/software": WorkType.SOFTWARE,
    "info:eu-repo/semantics/study": WorkType.OTHER,
    "info:eu-repo/semantics/technicaldocumentation": WorkType.REPORT,
    "info:eu-repo/semantics/workingpaper": WorkType.REPORT,
    # The plain HAL labels that often travel next to the info:eu-repo one.
    "journal articles": WorkType.ARTICLE,
    "conference papers": WorkType.PROCEEDINGS_ARTICLE,
    "book sections": WorkType.CHAPTER,
    "books": WorkType.BOOK,
    "preprints": WorkType.PREPRINT,
    "theses": WorkType.DISSERTATION,
    "datasets": WorkType.DATASET,
    "software": WorkType.SOFTWARE,
    "reports": WorkType.REPORT,
    "lectures": WorkType.OTHER,
    "courses": WorkType.OTHER,
    "patents": WorkType.OTHER,
    "other publications": WorkType.OTHER,
}

_OPEN_ACCESS = "info:eu-repo/semantics/openaccess"

_ARXIV_OAI_ID = re.compile(r"^oai:arxiv\.org:(?P<id>\S+)$", re.IGNORECASE)
_ALT_DOI = re.compile(
    r"^info:eu-repo/semantics/altidentifier/doi/(?P<value>\S+)$", re.IGNORECASE
)
_WOS_FORM = re.compile(r"^wos:\s*(?P<value>\S.*)$", re.IGNORECASE)
_DOI_INFO_FORM = re.compile(r"^info:doi/(?P<value>\S+)$", re.IGNORECASE)
_DOI_LABEL_FORM = re.compile(r"^doi:\s*\S", re.IGNORECASE)
_HANDLE_FORM = re.compile(r"^info:hdl/(?P<value>\S.*)$", re.IGNORECASE)
_ARXIV_FORM = re.compile(r"^arxiv:\s*(?P<value>\S.*)$", re.IGNORECASE)
_PMID_FORM = re.compile(r"^(?:pmid|pubmed):\s*(?P<value>\S.*)$", re.IGNORECASE)
_PMCID_FORM = re.compile(r"^pmc(?:id)?:\s*(?P<value>\S.*)$", re.IGNORECASE)
_URN_NBN_FORM = re.compile(r"^urn:nbn:", re.IGNORECASE)
_BARE_DOI_FORM = re.compile(r"^10\.\d{4,9}/\S+$")
_BARE_PMCID_FORM = re.compile(r"^PMC\d+$")
_BARE_ARXIV_FORM = re.compile(r"^\d{4}\.\d{4,5}(?:v\d+)?$")
_HAL_ID_FORM = re.compile(
    r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*-\d{6,8}(?:v\d+)?$", re.IGNORECASE
)
_URL_FORM = re.compile(r"^https?://", re.IGNORECASE)
_PDF_PATH = re.compile(r"\.pdf(?:[?#].*)?$", re.IGNORECASE)
_HAL_FULLTEXT = re.compile(r"/[a-z0-9]+-\d{6,8}(?:v\d+)?/document$", re.IGNORECASE)
_DOI_HOSTS = frozenset({"doi.org", "www.doi.org", "dx.doi.org"})
_HANDLE_HOSTS = frozenset({"hdl.handle.net", "handle.net", "www.handle.net"})
_ARXIV_HOSTS = frozenset({"arxiv.org", "www.arxiv.org", "export.arxiv.org"})
_PUBMED_HOSTS = frozenset({"pubmed.ncbi.nlm.nih.gov"})
_PMC_HOSTS = frozenset({"pmc.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov"})
_GIVEN_COMMAS = re.compile(r",\s*")
_SOURCE_ISSN = re.compile(r"^(?:e)?issn:\s*(?P<value>\S+)$", re.IGNORECASE)
_JOURNAL_CITATION = re.compile(r"^(?P<title>.+),\s*\d{4}(?:\D|$)")
_LEADING_YEAR = re.compile(r"^\d{4}\s+(?P<title>\S.*)$")
_TRAILING_DOI = ".,;)]}>"
_MAX_SOURCE_TITLE = 200
_VERSION_TYPE = re.compile(
    r"^info:eu-repo/semantics/(?P<version>submitted|accepted|published)version$",
    re.IGNORECASE,
)
_LOCATION_CLASSES = frozenset({"url", "pdf"})

#: Prefix forms, tried in order; a form with a ``value`` group classifies the
#: group, one without classifies the whole text.
_PREFIX_FORMS: tuple[tuple[re.Pattern[str], str], ...] = (
    (_WOS_FORM, "wos"),
    (_ALT_DOI, "doi"),
    (_DOI_INFO_FORM, "doi"),
    (_DOI_LABEL_FORM, "doi"),
    (_HANDLE_FORM, "handle"),
    (_ARXIV_FORM, "arxiv"),
    (_PMID_FORM, "pmid"),
    (_PMCID_FORM, "pmcid"),
    (_URN_NBN_FORM, "urn"),
    (_HAL_ID_FORM, "hal"),
)


def _strip_doi(value: str) -> str:
    """Drop punctuation a citation sentence leaves on a DOI; ``10.1234/x.``
    and ``10.1234/x`` are one DOI."""
    return value.rstrip(_TRAILING_DOI)


def classify_identifier(raw: str) -> tuple[str, str] | None:
    """Classify one dc:identifier or dc:relation value into ``(scheme, value)``.

    dc:identifier packs every identifier form a repository knows into one
    element, so each value is classed before any of it becomes a link: the
    identity schemes (``doi``, ``handle``, ``arxiv``, ``pmid``, ``pmcid``),
    identifiers that stay data (``urn`` for ``urn:nbn`` values, ``hal``,
    ``wos``), or plain URLs (``url`` for a landing page, ``pdf`` for a
    full-text file). ``None`` when no form matches.
    """
    text = raw.strip()
    if not text:
        return None
    for pattern, scheme in _PREFIX_FORMS:
        if match := pattern.match(text):
            value = match["value"] if "value" in match.groupdict() else text
            return scheme, _strip_doi(value) if scheme == "doi" else value
    if _BARE_DOI_FORM.match(text):
        return "doi", _strip_doi(text)
    if _BARE_PMCID_FORM.match(text):
        return "pmcid", text
    if _BARE_ARXIV_FORM.match(text):
        return "arxiv", text
    if _URL_FORM.match(text):
        return _classify_url(text)
    return None


def _classify_url(text: str) -> tuple[str, str]:
    parts = urlsplit(text)
    host = parts.hostname or ""
    path = parts.path or ""
    if host in _DOI_HOSTS:
        return "doi", _strip_doi(text)
    if host in _HANDLE_HOSTS:
        return "handle", path.strip("/")
    if host in _ARXIV_HOSTS and path.startswith("/abs/"):
        return "arxiv", text
    if host in _PUBMED_HOSTS or (host in _PMC_HOSTS and path.startswith("/pubmed/")):
        return "pmid", text
    if host in _PMC_HOSTS and path.startswith(("/articles/", "/pmc/articles/")):
        return "pmcid", text
    if _PDF_PATH.search(path) or _HAL_FULLTEXT.search(path):
        return "pdf", text
    return "url", text


def _links(record: OaiRecord, dc: OaiDublinCore) -> list[Link]:
    """dc:identifier values of the identity schemes are ``same``; dc:relation
    values are ``related``, except HAL's ``altIdentifier/doi`` which names
    this record's own published version."""
    links: dict[tuple[str, str, str | None], Link] = {}

    def add(pid: Pid | None, kind: LinkKind) -> None:
        if pid is not None:
            links.setdefault((pid.scheme, pid.value, None), Link(kind=kind, pid=pid))

    header = record.header
    if (
        header is not None
        and header.identifier is not None
        and (match := _ARXIV_OAI_ID.match(header.identifier))
    ):
        arxiv_id = match["id"]
        add(Pid.of("arxiv", arxiv_id), LinkKind.SAME)
        add(Pid.of("doi", f"10.48550/arXiv.{arxiv_id}"), LinkKind.SAME)
    for value in dc.identifier:
        class_ = classify_identifier(value)
        if class_ is not None and class_[0] in IDENTITY_SCHEMES:
            add(Pid.of(*class_), LinkKind.SAME)
    for value in dc.relation:
        text = value.strip()
        alt_doi = _ALT_DOI.match(text)
        class_ = ("doi", alt_doi["value"]) if alt_doi else classify_identifier(text)
        if class_ is not None and class_[0] in IDENTITY_SCHEMES:
            add(Pid.of(*class_), LinkKind.SAME if alt_doi else LinkKind.RELATED)
    return list(links.values())


def _author(raw: str) -> PersonRef | None:
    """One dc:creator as a :class:`~bibliocanon.model.PersonRef`.

    Repositories write ``Family, Given``; HAL repeats the comma inside the
    given names (``Bierkens, Marc, F P``), and a value without a comma is a
    display name in ``Given Family`` order.
    """
    text = raw.strip()
    if not text:
        return None
    if "," in text:
        family_raw, _, given_raw = text.partition(",")
        family = family_raw.strip() or None
        given = _GIVEN_COMMAS.sub(" ", given_raw).strip() or None
    else:
        given, family = split_name(text)
    name = " ".join(part for part in (given, family) if part)
    if not name:
        return None
    return PersonRef(name=name, given=given, family=family)


def _authors(creators: list[str]) -> list[PersonRef] | None:
    authors = [person for raw in creators if (person := _author(raw)) is not None]
    return authors or None


def _issued(dates: list[str]) -> PartialDate | None:
    """The one dc:date as it stands; with several, the earliest year.

    OAI dates carry no date type, so one full date is trusted only when it
    is the only one; the datestamp never counts, because arXiv's is the
    last update rather than the publication date.
    """
    parsed: list[PartialDate] = []
    for raw in dates:
        date = PartialDate.parse(raw)
        if date is not None and date not in parsed:
            parsed.append(date)
    if not parsed:
        return None
    if len(parsed) == 1:
        return parsed[0]
    return PartialDate(year=min(date.year for date in parsed))


def _types(values: list[str]) -> tuple[WorkType | None, str | None]:
    """The first specific type mapping, and the raw label for provenance.

    DRIVER version tags (``acceptedVersion``) say where a location stands,
    not what the work is, so they take no part here.
    """
    labels = [raw for raw in values if not _VERSION_TYPE.match(raw.strip())]
    source_type = next((text for raw in labels if (text := raw.strip())), None)
    if source_type is None:
        return None, None
    for raw in labels:
        work_type = TYPES.get(re.sub(r"\s+", " ", raw.strip()).casefold())
        if work_type is not None and work_type is not WorkType.OTHER:
            return work_type, source_type
    return WorkType.OTHER, source_type


def _kind(values: list[str]) -> tuple[ArticleKind | None, bool | None]:
    """The kind the first ``dc:type`` label names; always inferred, because
    repositories check their labels loosely."""
    kind = next(
        (kind for raw in values if (kind := kind_from_label(raw)) is not None), None
    )
    return kind, True if kind is not None else None


def _version(values: list[str]) -> str | None:
    """``submitted``, ``accepted``, or ``published`` from a DRIVER version tag."""
    for raw in values:
        if match := _VERSION_TYPE.match(raw.strip()):
            return match["version"]
    return None


def _keywords(values: list[str]) -> list[str] | None:
    keywords: list[str] = []
    for raw in values:
        for text in _split_keywords(clean_text(raw) or ""):
            if text and text not in keywords:
                keywords.append(text)
    return keywords or None


def _split_keywords(name: str) -> list[str]:
    """``;``-joined keyword lists split into their terms; a value without a
    separator stays one keyword."""
    cleaned = name.strip()
    if not cleaned:
        return []
    if ";" not in cleaned:
        return [cleaned]
    return [text for part in cleaned.split(";") if (text := part.strip())]


def _locations(
    identifiers: list[str],
    repository: str | None,
    version: str | None,
    license: License | None,
    *,
    is_oa: bool | None = None,
) -> list[Location] | None:
    """The plain landing and full-text URLs as repository locations.

    Identifier URLs (doi.org, handles, arXiv abs pages) name the work;
    they do not serve it, so only the ``url`` and ``pdf`` classes count.
    The repository's license, when the record states exactly one, applies
    to every location it serves.
    """
    locations: dict[str, Location] = {}
    for raw in identifiers:
        class_ = classify_identifier(raw)
        if class_ is None or class_[0] not in _LOCATION_CLASSES:
            continue
        location = Location(
            url=class_[1],
            pdf=class_[0] == "pdf",
            kind=LocationKind.REPOSITORY,
            host=repository,
            version=version,
            license=license,
            is_oa=is_oa,
        )
        locations.setdefault(url_key(location.url), location)
    return list(locations.values()) or None


def _licenses(rights: list[str]) -> list[License] | None:
    licenses: dict[str, License] = {}
    for raw in rights:
        text = raw.strip()
        if not text or text.casefold().startswith("info:eu-repo/semantics/"):
            continue
        license = license_of(text)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _oa_status(rights: list[str]) -> str | None:
    return (
        "openaccess"
        if any(raw.strip().casefold() == _OPEN_ACCESS for raw in rights)
        else None
    )


def _abstract(descriptions: list[str]) -> str | None:
    """The longest dc:description, HTML-unescaped and stripped of tags.

    Zenodo HTML-escapes its abstract (``&lt;p&gt;``), so the unescape runs
    before the tag strip, and the longest description wins because
    repositories also pack affiliation and language notes into the element.
    """
    cleaned = [
        text
        for raw in descriptions
        if (text := clean_text(html.unescape(raw))) is not None
    ]
    return max(cleaned, key=len) if cleaned else None


def _publisher(values: list[str]) -> str | None:
    """The last dc:publisher; HAL names the CCSD infrastructure first and
    the real publisher last."""
    for raw in reversed(values):
        if text := clean_text(raw):
            return text
    return None


def _language(values: list[str]) -> str | None:
    for raw in values:
        if code := language_of(raw):
            return code
    return None


def _journal_venue(sources: list[str]) -> tuple[str | None, list[str]]:
    """The journal name and ISSNs a dc:source block carries, HAL-style.

    A value is journal data only when it is an ``ISSN:``/``EISSN:`` line or
    a citation of the shape ``Title, YEAR, ...``; the bare journal title
    HAL adds counts only next to such lines.
    """
    issns: list[str] = []
    citation: str | None = None
    bare: str | None = None
    for raw in sources:
        text = html.unescape(raw).strip()
        if not text or _URL_FORM.match(text):
            continue
        if match := _SOURCE_ISSN.match(text):
            pid = Pid.of("issn", match["value"])
            if pid is not None and pid.value not in issns:
                issns.append(pid.value)
        elif citation is None and (found := _journal_citation(text)) is not None:
            citation = found
        elif bare is None and len(text) <= _MAX_SOURCE_TITLE:
            bare = text
    name = citation if citation is not None else (bare if issns else None)
    return name, issns


def _journal_citation(text: str) -> str | None:
    """The journal title from a citation, with its year stripped: either the
    ``Title, YEAR, ...`` form or a bare leading ``YEAR Title``."""
    if match := _JOURNAL_CITATION.match(text):
        return match["title"].strip()
    if match := _LEADING_YEAR.match(text):
        title = match["title"].strip()
        return title or None
    return None


def oai_work(
    record: OaiRecord,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
    repository: str | None = None,
) -> SourceRecord:
    """Map one OAI-PMH ``oai_dc`` record to a :class:`~bibliocanon.record.SourceRecord`.

    The record id is the OAI identifier (``oai:HAL:hal-02280747v1``). A
    dc:identifier names the work only in the schemes of
    :data:`IDENTITY_SCHEMES`; every other form (HAL ids, Web of Science
    numbers, landing and PDF URLs) stays unlinked. ``repository`` is the
    harvest source's name (``HAL``); it labels the locations' host, never
    the venue: a repository is where a copy sits, not where the work was
    published.
    """
    header = record.header
    identifier = header.identifier if header is not None else None
    dc = record.dublin_core
    if identifier is None or not identifier.strip():
        raise ValueError("OAI record without a header identifier")
    if dc is None:
        raise ValueError(f"OAI record {identifier} carries no typed oai_dc payload")
    name, issns = _journal_venue(dc.source)
    work_type, source_type = _types(dc.type)
    kind = _kind(dc.type)
    version = _version(dc.type)
    has_venue = name is not None or bool(issns)
    licenses = _licenses(dc.rights)
    license = location_license(licenses)
    oa_status = _oa_status(dc.rights)
    is_oa = True if oa_status is not None else None
    facts = WorkFacts(
        title=clean_text(dc.title[0]) if dc.title else None,
        type=work_type,
        source_type=source_type,
        article_kind=kind[0],
        article_kind_approximate=kind[1],
        issued=_issued(dc.date),
        venue=VenueRef(name=name, issns=issns) if has_venue else None,
        publisher=_publisher(dc.publisher),
        abstract=_abstract(dc.description),
        language=_language(dc.language),
        authors=_authors(dc.creator),
        keywords=_keywords(dc.subject),
        licenses=licenses,
        locations=_locations(dc.identifier, repository, version, license, is_oa=is_oa),
        is_oa=is_oa,
        metrics=SourceMetrics(oa_status=oa_status),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=identifier.strip(),
        fetched_at=fetched_at,
        links=_links(record, dc),
        facts=facts,
        response_id=response_id,
    )
