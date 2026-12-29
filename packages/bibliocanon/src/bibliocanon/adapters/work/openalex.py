"""OpenAlex work records as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from bibliofabric.openalex.models import Work
from bibliofabric.openalex.models.common import (
    DehydratedTopic,
    Location as OpenAlexLocation,
    YearCountBasic,
)
from bibliofabric.openalex.models.dehydrated import DehydratedSource
from bibliofabric.references import parse_citation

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
    text_key,
)
from bibliocanon.work import (
    Location,
    LocationKind,
    OaStatus,
    SourceMetrics,
    WorkFacts,
    WorkRef,
    WorkType,
)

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
    "conference-paper": WorkType.PROCEEDINGS_ARTICLE,
    "reference-entry": WorkType.CHAPTER,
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

#: Work types that carry a role, as ``(kind, declared)``. ``article``,
#: ``preprint``, and ``proceedings-article`` cover most roles and only imply
#: research; the other types state the role.
#: https://help.openalex.org/data/work-types/
KINDS: dict[str, tuple[ArticleKind, bool]] = {
    "article": (ArticleKind.RESEARCH, False),
    "preprint": (ArticleKind.RESEARCH, False),
    "proceedings-article": (ArticleKind.RESEARCH, False),
    "review": (ArticleKind.REVIEW, True),
    "editorial": (ArticleKind.EDITORIAL, True),
    "letter": (ArticleKind.LETTER, True),
    "erratum": (ArticleKind.CORRECTION, True),
    "retraction": (ArticleKind.CORRECTION, True),
}

OA_STATUS: dict[str, OaStatus] = {
    "diamond": OaStatus.DIAMOND,
    "gold": OaStatus.GOLD,
    "hybrid": OaStatus.HYBRID,
    "bronze": OaStatus.BRONZE,
    "green": OaStatus.GREEN,
    "closed": OaStatus.CLOSED,
}

LOCATION_KINDS: dict[str, LocationKind] = {
    "journal": LocationKind.PUBLISHER,
    "conference": LocationKind.PUBLISHER,
    "ebook platform": LocationKind.PUBLISHER,
    "repository": LocationKind.REPOSITORY,
    "preprint": LocationKind.PREPRINT,
}


def _links(work: Work) -> list[Link]:
    """Every identifier of the work: its own ids are ``same``, its
    ``related_works`` are ``related``."""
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
    for raw in work.related_works:
        if (pid := Pid.of("openalex", raw)) is not None:
            links.setdefault(
                ("openalex", pid.value),
                Link(kind=LinkKind.RELATED, pid=pid, relation="related_works"),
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
    """The venue a location names: a repository host keeps its ISSNs but not
    its name, because "Zenodo" or "arXiv" is where the copy sits, not where
    the work was published."""
    if location is None or location.source is None:
        return None
    source = location.source
    name = None if source.type == "repository" else clean_text(source.display_name)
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


def _publisher(location: OpenAlexLocation | None) -> str | None:
    """The top-level publisher: the last name of the host organization lineage.

    OpenAlex lists the lineage from the imprint up (``Cell Press``, then
    ``Elsevier BV``). A repository source, or a lineage whose root is an
    institution (an ``I`` id) rather than a publisher (a ``P`` id), names a
    host, not a publisher.
    """
    if location is None or location.source is None:
        return None
    source = location.source
    if source.type == "repository":
        return None
    lineage = source.host_organization_lineage or (
        [source.host_organization] if source.host_organization else []
    )
    names = [
        name
        for raw in source.host_organization_lineage_names
        if (name := clean_text(raw)) is not None
    ] or [
        name for name in [clean_text(source.host_organization_name)] if name is not None
    ]
    if lineage and not lineage[-1].rstrip("/").rsplit("/", 1)[-1].startswith("P"):
        return None
    return names[-1] if names else None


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
            if (
                org := _org(
                    clean_text(institution.display_name),
                    institution.ror,
                    institution.country_code,
                )
            )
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


def _org(
    name: str | None, ror: str | None, country: str | None = None
) -> OrgRef | None:
    ror_pid = Pid.of("ror", ror)
    code = country.strip().upper() if country and country.strip() else None
    if name is None and ror_pid is None:
        return None
    return OrgRef(
        name=name, ror=ror_pid.value if ror_pid is not None else None, country=code
    )


def _licenses(work: Work) -> list[License] | None:
    """The licenses of every location, deduplicated by license family."""
    entries = [work.primary_location, work.best_oa_location, *work.locations]
    licenses: dict[str, License] = {}
    for entry in entries:
        if entry is None:
            continue
        license = license_of(entry.license)
        if license is not None:
            licenses.setdefault(license.key, license)
    return list(licenses.values()) or None


def _funding(work: Work) -> list[Funding] | None:
    """One funding per funder award; funders without an award still count.

    A dataset can list its funders but no award ids; dropping the funders
    because ``awards`` is empty would lose them.
    """
    rors: dict[str, str | None] = {
        funder.id or "": funder.ror for funder in work.funders
    }
    funding: list[Funding] = []
    seen: set[tuple[str | None, str]] = set()
    attached: set[str] = set()
    for award in work.awards:
        key = award_key(award.funder_award_id)
        funder = (key, award.funder_id or "")
        if funder in seen:
            continue
        seen.add(funder)
        ror_value = rors.get(award.funder_id or "")
        ror = Pid.of("ror", ror_value) if ror_value else None
        if ror is not None:
            attached.add(str(ror))
        funding.append(
            Funding(
                funder_name=clean_text(award.funder_display_name),
                funder_ids=[ror] if ror is not None else [],
                award=award.funder_award_id if key is not None else None,
            )
        )
    for funder in work.funders:
        pid = Pid.of("ror", funder.ror)
        if pid is None or str(pid) in attached:
            continue
        attached.add(str(pid))
        funding.append(Funding(funder_ids=[pid]))
    return funding or None


VERSIONS: dict[str, str] = {
    "submittedVersion": "submitted",
    "acceptedVersion": "accepted",
    "publishedVersion": "published",
}


def _host_id(source: DehydratedSource | None) -> Pid | None:
    """The host source's identifier: its ISSN-L, else its OpenAlex id."""
    if source is None:
        return None
    issn_l = Pid.of("issnl", source.issn_l)
    if issn_l is not None:
        return issn_l
    return Pid.of("openalex", source.id)


def _host_org(source: DehydratedSource | None) -> OrgRef | None:
    """The organization behind the host: the lineage root, else the host name.

    ``host_organization_lineage_names`` runs from the imprint up, so the
    root publisher is the last name. OpenAlex serves no ROR id on the
    dehydrated source, so :attr:`OrgRef.ror` stays empty here.
    """
    if source is None:
        return None
    names = [
        name
        for raw in source.host_organization_lineage_names
        if (name := clean_text(raw)) is not None
    ] or [
        name for name in [clean_text(source.host_organization_name)] if name is not None
    ]
    name = names[-1] if names else None
    if name is None:
        return None
    return OrgRef(name=name)


def _locations(work: Work) -> list[Location] | None:
    """Every landing page and full text the work's locations carry, one
    URL each; when one URL serves both roles, the full text wins.

    The primary and the best open access location carry their flags even
    when their URLs repeat a plain ``locations`` entry.
    """
    entries: list[tuple[OpenAlexLocation, bool, bool]] = []
    if work.primary_location is not None:
        entries.append((work.primary_location, True, False))
    if work.best_oa_location is not None:
        entries.append((work.best_oa_location, False, True))
    entries.extend((entry, False, False) for entry in work.locations)

    locations: dict[str, Location] = {}
    for entry, primary, best_oa in entries:
        source = entry.source
        kind = LOCATION_KINDS.get(source.type or "") if source is not None else None
        host = clean_text(source.display_name) if source is not None else None
        host_id = _host_id(source)
        host_org = _host_org(source)
        version = VERSIONS.get(entry.version or "")
        license = license_of(entry.license)
        for url, pdf in ((entry.pdf_url, True), (entry.landing_page_url, False)):
            if not url:
                continue
            key = url_key(url)
            found = locations.get(key)
            if found is None:
                locations[key] = Location(
                    url=url,
                    pdf=pdf,
                    kind=kind,
                    host=host,
                    host_id=host_id,
                    host_org=host_org,
                    version=version,
                    license=license,
                    is_oa=entry.is_oa,
                    primary=primary or None,
                    best_oa=best_oa or None,
                )
            else:
                if primary:
                    found.primary = True
                if best_oa:
                    found.best_oa = True
                if pdf:
                    found.pdf = True
    return list(locations.values()) or None


def _openalex_id(raw: str | None) -> str | None:
    """The bare id at the end of an OpenAlex or SDG URL (``T11190``)."""
    if raw is None or not raw.strip():
        return None
    return raw.strip().rsplit("/", 1)[-1] or None


def _topics(work: Work) -> list[Topic] | None:
    """The controlled terms of the record, deduplicated per scheme.

    A topic carries its subfield, field, and domain as terms of their own
    schemes; the primary topic repeats ``topics[0]`` and deduplicates away.
    """
    topics: dict[tuple[str, str], Topic] = {}

    def add(name: str | None, scheme: str, id: str | None, score: float | None) -> None:
        text = clean_text(name)
        if text is None:
            return
        key = (scheme, text_key(text))
        if key not in topics:
            topics[key] = Topic(name=text, scheme=scheme, id=id, score=score)

    def add_topic(topic: DehydratedTopic) -> None:
        add(topic.display_name, "openalex-topic", _openalex_id(topic.id), topic.score)
        for part, scheme in (
            (topic.subfield, "openalex-subfield"),
            (topic.field, "openalex-field"),
            (topic.domain, "openalex-domain"),
        ):
            if part is not None:
                add(part.display_name, scheme, _openalex_id(part.id), None)

    for topic in work.topics:
        add_topic(topic)
    if work.primary_topic is not None:
        add_topic(work.primary_topic)
    for concept in work.concepts:
        add(
            concept.display_name,
            "openalex-concept",
            _openalex_id(concept.id),
            concept.score,
        )
    for term in work.mesh:
        add(term.descriptor_name, "mesh", term.descriptor_ui or None, None)
    for goal in work.sustainable_development_goals:
        add(goal.display_name, "sdg", _openalex_id(goal.id), goal.score)
    return list(topics.values()) or None


def _keywords(work: Work) -> list[str] | None:
    keywords = [
        name for keyword in work.keywords if (name := clean_text(keyword.display_name))
    ]
    return list(dict.fromkeys(keywords)) or None


def _references(work: Work) -> list[WorkRef] | None:
    """``referenced_works`` as bare references, identified by their OpenAlex id."""
    refs = [
        WorkRef(ids=[pid])
        for raw in work.referenced_works
        if (pid := Pid.of("openalex", raw)) is not None
    ]
    return refs or None


def _cited_by_year(counts: list[YearCountBasic]) -> dict[int, int] | None:
    years = {
        entry.year: entry.cited_by_count or 0
        for entry in counts
        if entry.year is not None
    }
    return years or None


def to_record(
    model: Work, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex work to a :class:`SourceRecord`."""
    issued, published_online = _dates(model)
    source_type = model.type or None
    kind = KINDS.get(model.type or "")
    oa = model.open_access
    facts = WorkFacts(
        title=clean_text(model.title) or clean_text(model.display_name),
        type=TYPES.get(model.type or "", WorkType.OTHER),
        source_type=source_type,
        article_kind=kind[0] if kind else None,
        article_kind_approximate=not kind[1] if kind else None,
        is_paratext=True if model.type == "paratext" else None,
        issued=issued,
        published_online=published_online,
        venue=_venue(model.primary_location),
        volume=model.biblio.volume if model.biblio is not None else None,
        issue=model.biblio.issue if model.biblio is not None else None,
        pages=_pages(model),
        publisher=_publisher(model.primary_location),
        abstract=clean_text(model.reconstructed_abstract),
        language=language_of(model.language),
        authors=_authors(model),
        keywords=_keywords(model),
        topics=_topics(model),
        licenses=_licenses(model),
        funding=_funding(model),
        locations=_locations(model),
        is_oa=oa.is_oa if oa is not None else None,
        oa_status=OA_STATUS.get((oa.oa_status or "").lower())
        if oa is not None
        else None,
        references=_references(model),
        retracted=model.is_retracted,
        metrics=(
            SourceMetrics(
                cited_by_count=model.cited_by_count,
                references_count=model.referenced_works_count,
                oa_status=oa.oa_status if oa is not None else None,
                fwci=model.fwci,
                citation_percentile=(
                    model.citation_normalized_percentile.value
                    if model.citation_normalized_percentile is not None
                    else None
                ),
                cited_by_count_by_year=_cited_by_year(model.counts_by_year),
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


OPENALEX_URL_PREFIX = "https://openalex.org/"

_BATCH_SIZE = 100
"""OpenAlex accepts 100 OR values per filter call (bibliofabric MAX_OR_VALUES)."""


def bare_openalex_id(value: Any) -> str | None:
    """``https://openalex.org/W123`` or ``W123`` -> ``W123``; else None."""
    text = str(value).strip().removeprefix(OPENALEX_URL_PREFIX)
    return text if text.startswith("W") and text[1:].isdigit() else None


def _bare_doi(work: Any) -> str | None:
    """The lowercase bare DOI of one OpenAlex work model, or None."""
    doi = getattr(work, "doi", None)
    if not doi:
        return None
    text = str(doi).strip().lower()
    text = text.removeprefix("https://doi.org/")
    return text or None


async def doi_map(
    client: Any,
    openalex_ids: Iterable[str],
    *,
    batch_size: int = _BATCH_SIZE,
) -> dict[str, str | None]:
    """Map OpenAlex work ids to bare DOIs in batches of one filter call.

    Returns one entry per id OpenAlex answered: the lowercase bare DOI,
    or None when OpenAlex names no DOI for the work. Ids OpenAlex does
    not know are absent from the result. ``client`` is a bibliofabric
    :class:`~bibliofabric.openalex.OpenAlexClient` or anything whose
    ``works.batch_get`` is keyed by the normalized requested id.
    """
    ids = list(
        dict.fromkeys(bare for bare in map(bare_openalex_id, openalex_ids) if bare)
    )
    if not ids:
        return {}
    works = await client.works.batch_get(
        ids, select=["id", "doi"], batch_size=batch_size
    )
    return {
        bare_openalex_id(key) or key: _bare_doi(work) for key, work in works.items()
    }


_ET_AL = re.compile(r"\s*\bet al\.?")
"""The author-list ellipsis, removed before parsing so it does not end the author block."""
_NOT_A_TITLE = re.compile(r"[\d,]")
"""A digit or comma, as a volume, a page range, or an author list has; a title has none."""
_TITLE_WORD = re.compile(r"[A-Za-z]{5}")
"""A word of five letters or more, which a string of abbreviated journal words lacks."""
_MIN_TITLE_WORDS = 2
_MAX_TITLE_LENGTH = 240


def _parse_reference(raw: str | None) -> tuple[int | None, str | None]:
    """The year and the title of a printed reference line, read by
    :func:`bibliofabric.references.parse_citation`; either is ``None`` when
    the line does not show it. The title is kept only when it reads as one:
    the parser also returns a fragment of an abbreviated journal name, as
    ``US Nat`` in ``Proc. US Nat. Acad. Sci.``, for a line that carries no title."""
    if not raw:
        return None, None
    try:
        parsed = parse_citation(_ET_AL.sub("", raw))
    except ValueError:
        return None, None
    title = clean_text(parsed.title or "")
    if (
        title is None
        or len(title.split()) < _MIN_TITLE_WORDS
        or _NOT_A_TITLE.search(title)
        or not _TITLE_WORD.search(title)
        or len(title) > _MAX_TITLE_LENGTH
    ):
        title = None
    return parsed.year, title


async def enrich_references_from_lines(
    client: Any,
    work_id: str,
    references: Iterable[WorkRef] | None = None,
) -> list[WorkRef]:
    """Enrich ``references`` with OpenAlex ``reference_lines`` (BC-72).

    Fills missing ``doi``, ``raw``, ``year``, and conservative ``title``
    values on existing W-id-only :class:`WorkRef` entries and appends lines
    not already present. Input references are never mutated.
    """
    lines = await client.works.reference_lines(work_id)
    out = [ref.model_copy(deep=True) for ref in (references or ())]
    by_openalex: dict[str, int] = {}
    by_doi: dict[str, int] = {}
    for index, ref in enumerate(out):
        if ref.doi:
            by_doi.setdefault(ref.doi.lower(), index)
        for pid in ref.ids:
            if pid.scheme == "openalex":
                bare = bare_openalex_id(pid.value)
                if bare:
                    by_openalex.setdefault(bare, index)

    for line in lines:
        line_wid = bare_openalex_id(line.work_id) if line.work_id else None
        doi_pid = Pid.of("doi", line.raw_doi) if line.raw_doi else None
        line_doi = doi_pid.value.lower() if doi_pid is not None else None
        raw_str = clean_text(line.raw_reference_string)
        year, title = _parse_reference(raw_str)

        target_index: int | None = None
        if line_wid and line_wid in by_openalex:
            target_index = by_openalex[line_wid]
        elif line_doi and line_doi in by_doi:
            target_index = by_doi[line_doi]

        if target_index is None:
            ids = (
                [pid]
                if line_wid and (pid := Pid.of("openalex", line_wid)) is not None
                else []
            )
            created = WorkRef(
                doi=doi_pid.value if doi_pid is not None else None,
                ids=ids,
                raw=raw_str,
                year=year,
                title=title,
            )
            target_index = len(out)
            out.append(created)
            if line_wid:
                by_openalex.setdefault(line_wid, target_index)
            if line_doi:
                by_doi.setdefault(line_doi, target_index)
            continue

        ref = out[target_index]
        updates: dict[str, Any] = {}
        if ref.doi is None and doi_pid is not None:
            updates["doi"] = doi_pid.value
            by_doi.setdefault(line_doi or doi_pid.value.lower(), target_index)
        if ref.raw is None and raw_str is not None:
            updates["raw"] = raw_str
        if ref.year is None and year is not None:
            updates["year"] = year
        if ref.title is None and title is not None:
            updates["title"] = title
        if line_wid and not any(
            pid.scheme == "openalex" and bare_openalex_id(pid.value) == line_wid
            for pid in ref.ids
        ):
            wid_pid = Pid.of("openalex", line_wid)
            if wid_pid is not None:
                updates["ids"] = [*ref.ids, wid_pid]
                by_openalex.setdefault(line_wid, target_index)
        if updates:
            out[target_index] = ref.model_copy(update=updates)

    return out


async def classify_text_aboutness(
    client: Any,
    title: str,
    abstract: str | None = None,
    *,
    opt_in: bool = False,
) -> list[Topic]:
    """Classify text with OpenAlex ``/text`` aboutness (strictly opt-in, BC-72).

    Raises :class:`ValueError` unless ``opt_in=True`` because OpenAlex bills
    ``/text`` calls ($0.01/call).
    """
    if not opt_in:
        msg = "OpenAlex /text aboutness is billed ($0.01/call); pass opt_in=True to run"
        raise ValueError(msg)
    result = await client.text(title, abstract)
    topics: dict[tuple[str, str], Topic] = {}

    def add(name: str | None, scheme: str, id: str | None, score: float | None) -> None:
        text = clean_text(name)
        if text is None:
            return
        key = (scheme, text_key(text))
        topics.setdefault(key, Topic(name=text, scheme=scheme, id=id, score=score))

    for topic in getattr(result, "topics", ()) or ():
        add(topic.display_name, "openalex-topic", _openalex_id(topic.id), topic.score)
        for part, scheme in (
            (topic.subfield, "openalex-subfield"),
            (topic.field, "openalex-field"),
            (topic.domain, "openalex-domain"),
        ):
            if part is not None:
                add(part.display_name, scheme, _openalex_id(part.id), None)
    primary = getattr(result, "primary_topic", None)
    if primary is not None:
        add(
            primary.display_name,
            "openalex-topic",
            _openalex_id(primary.id),
            primary.score,
        )
    for concept in getattr(result, "concepts", ()) or ():
        add(
            concept.display_name,
            "openalex-concept",
            _openalex_id(concept.id),
            concept.score,
        )
    return list(topics.values())
