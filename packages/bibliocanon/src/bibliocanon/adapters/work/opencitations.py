"""OpenCitations Meta rows as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.opencitations.ids import ParsedIdentifier
from bibliofabric.opencitations.models import Citation, MetadataRecord
from pydantic import BaseModel

from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import (
    Link,
    LinkKind,
    PartialDate,
    PersonRef,
    Pid,
    VenueRef,
)
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text, split_name
from bibliocanon.work import SourceMetrics, WorkFacts, WorkRef, WorkType

SOURCE = "opencitations"

#: Identifier schemes in a row's ``id`` field that name the record itself.
SAME_SCHEMES = frozenset({"doi", "pmid", "pmcid", "omid", "openalex", "isbn"})


class OpenCitationsWork(BaseModel):
    """One Meta row with the Index citation and reference lists of the same DOI.

    The fetcher asks Meta for the record and the Index API for its
    references and citations; this wrapper keeps them together so the
    adapter still sees one object per record. ``requested`` is the DOI the
    fetcher asked for, when it asked by DOI.
    """

    meta: MetadataRecord
    citations: list[Citation] = []
    """Incoming citations: each row's ``citing`` entity cites the record."""
    references: list[Citation] = []
    """Outgoing references: each row's ``cited`` entity is a reference of the record."""
    requested: str | None = None
    """The DOI the lookup asked for, if any; it stays the record's ``same`` DOI."""


TYPES: dict[str, WorkType] = {
    "journal article": WorkType.ARTICLE,
    "book chapter": WorkType.CHAPTER,
    "book": WorkType.BOOK,
    "proceedings article": WorkType.PROCEEDINGS_ARTICLE,
    "proceeding article": WorkType.PROCEEDINGS_ARTICLE,
    "monograph": WorkType.BOOK,
    "dissertation": WorkType.DISSERTATION,
    "thesis": WorkType.DISSERTATION,
    "preprint": WorkType.PREPRINT,
    "dataset": WorkType.DATASET,
    "software": WorkType.SOFTWARE,
    "report": WorkType.REPORT,
    "editorial": WorkType.EDITORIAL,
    "letter": WorkType.LETTER,
    "peer-review": WorkType.PEER_REVIEW,
    "peer review": WorkType.PEER_REVIEW,
    "journal": WorkType.OTHER,
    "series": WorkType.OTHER,
    "web content": WorkType.OTHER,
}

#: Types that carry a role, as ``(kind, declared)``. ``journal article``
#: covers most roles and only implies research. The ``type`` field is
#: documented at https://opencitations.net/meta/api/v1
KINDS: dict[str, tuple[ArticleKind, bool]] = {
    "journal article": (ArticleKind.RESEARCH, False),
    "editorial": (ArticleKind.EDITORIAL, True),
    "letter": (ArticleKind.LETTER, True),
}


def _record_id(identifiers: list[ParsedIdentifier]) -> str:
    """The record's OMID (``br/...``); a DOI when Meta gives no OMID."""
    for identifier in identifiers:
        if identifier.scheme == "omid" and identifier.value.startswith("br/"):
            return identifier.value
    for identifier in identifiers:
        if identifier.scheme == "doi":
            return identifier.value
    raise ValueError(f"OpenCitations row without an omid or doi: {identifiers}")


def _primary_doi(
    identifiers: list[ParsedIdentifier], requested: str | None
) -> Pid | None:
    """The DOI that names this record: the one the lookup asked for, else the
    first the row lists.

    A Meta row folds several works (a preprint, a republication) under one
    OMID; only one DOI can be the record's own.
    """
    if requested is not None:
        asked = Pid.of("doi", requested)
        if asked is not None and any(
            identifier.scheme == "doi" and Pid.of("doi", identifier.value) == asked
            for identifier in identifiers
        ):
            return asked
    for identifier in identifiers:
        if identifier.scheme == "doi":
            return Pid.of("doi", identifier.value)
    return None


def _extra_doi_kind(primary: Pid, extra: Pid) -> LinkKind:
    """How a second DOI of one Meta row relates to the primary one.

    A DOI under the same registration prefix, or one whose suffix names a
    preprint, is another version of the same work; anything else (a
    republication under another journal's prefix) is only related.
    """
    prefix, _, suffix = extra.value.partition("/")
    if prefix == primary.value.partition("/")[0] or "preprint" in suffix.casefold():
        return LinkKind.VERSION
    return LinkKind.RELATED


def _links(
    identifiers: list[ParsedIdentifier], requested: str | None = None
) -> list[Link]:
    primary = _primary_doi(identifiers, requested)
    links: dict[tuple[str, str], Link] = {}
    for identifier in identifiers:
        if identifier.scheme not in SAME_SCHEMES:
            continue
        pid = Pid.of(identifier.scheme, identifier.value)
        if pid is None:
            continue
        kind = LinkKind.SAME
        if pid.scheme == "doi" and primary is not None and pid != primary:
            kind = _extra_doi_kind(primary, pid)
        links.setdefault((pid.scheme, pid.value), Link(kind=kind, pid=pid))
    return list(links.values())


def _before_brackets(value: str) -> str:
    """The display text of a field whose identifiers trail in brackets."""
    index = value.find(" [")
    return value[:index] if index >= 0 else value


def _venue(rec: MetadataRecord) -> VenueRef | None:
    name = clean_text(_before_brackets(rec.venue))
    index = rec.venue.find(" [")
    issns: list[str] = []
    if index >= 0:
        for part in rec.venue[index + 1 :].strip("[]").split():
            scheme, _, value = part.partition(":")
            if scheme.lower() != "issn":
                continue
            pid = Pid.of("issn", value)
            if pid is not None and pid.value not in issns:
                issns.append(pid.value)
    if name is None and not issns:
        return None
    return VenueRef(name=name, issns=issns)


def _person(entry: str) -> PersonRef | None:
    """One ``Family, Given [orcid:... omid:...]`` string; ``None`` when empty.

    Meta packs a person OMID (``omid:ra/...``) in the brackets too; a person
    is not a work, so it is dropped here.
    """
    name_part = _before_brackets(entry).strip()
    if not name_part:
        return None
    orcid: Pid | None = None
    index = entry.find("[")
    if index >= 0:
        for part in entry[index:].strip("[]").split():
            scheme, _, value = part.partition(":")
            if scheme.lower() == "orcid":
                orcid = Pid.of("orcid", value)
    given, family = split_name(name_part)
    display = f"{given} {family}".strip() if given else family or name_part
    return PersonRef(
        name=display,
        given=given,
        family=family,
        orcid=orcid.value if orcid is not None else None,
    )


def _ref_target(identifiers: list[ParsedIdentifier]) -> WorkRef | None:
    """One citing or cited entity of an Index row, as a bare reference.

    The DOI, when the entity carries one, and its OMIDs go in; the entity's
    title and year are not in the row.
    """
    doi: str | None = None
    omids: list[Pid] = []
    for identifier in identifiers:
        if identifier.scheme == "doi" and doi is None:
            pid = Pid.of("doi", identifier.value)
            if pid is not None:
                doi = pid.value
        elif identifier.scheme == "omid":
            pid = Pid.of("omid", identifier.value)
            if pid is not None and pid not in omids:
                omids.append(pid)
    if doi is None and not omids:
        return None
    return WorkRef(doi=doi, ids=omids)


def _entities(rows: list[Citation], *, citing: bool) -> list[WorkRef] | None:
    """One bare reference per distinct entity in the rows' ``citing`` or ``cited`` slot.

    Outgoing reference rows name the referenced work in ``cited``;
    incoming citation rows name the citing work in ``citing``.
    """
    refs: dict[tuple[str, str], WorkRef] = {}
    for row in rows:
        identifiers = row.citing_identifiers if citing else row.cited_identifiers
        ref = _ref_target(identifiers)
        if ref is None:
            continue
        key = ("doi", ref.doi) if ref.doi else ("omid", str(ref.ids[0]))
        refs.setdefault(key, ref)
    return list(refs.values()) or None


def _references(rows: list[Citation]) -> list[WorkRef] | None:
    """The ``cited`` entity of each outgoing reference row."""
    return _entities(rows, citing=False)


def _cited_by(rows: list[Citation]) -> list[WorkRef] | None:
    """The ``citing`` entity of each incoming citation row."""
    return _entities(rows, citing=True)


def to_record(
    model: MetadataRecord | OpenCitationsWork,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    """Map one OpenCitations Meta row to a :class:`SourceRecord`.

    The fetcher wraps the Meta row with the Index citation and reference
    lists; a bare :class:`MetadataRecord` (as in stored fixtures) carries
    neither, and then the record has no citation metrics.
    """
    record = (
        model if isinstance(model, OpenCitationsWork) else OpenCitationsWork(meta=model)
    )
    row = record.meta
    identifiers = row.identifiers
    requested = record.requested
    source_type = row.type or None
    kind = KINDS.get(row.type.lower())
    authors = [
        person for entry in row.authors if (person := _person(entry)) is not None
    ]
    metrics = (
        SourceMetrics(
            cited_by_count=len(record.citations),
            references_count=len(record.references),
        )
        if isinstance(model, OpenCitationsWork)
        else None
    )
    facts = WorkFacts(
        title=clean_text(row.title),
        type=TYPES.get(row.type.lower(), WorkType.OTHER),
        source_type=source_type,
        article_kind=kind[0] if kind else None,
        article_kind_approximate=not kind[1] if kind else None,
        issued=PartialDate.parse(row.pub_date),
        venue=_venue(row),
        volume=row.volume or None,
        issue=row.issue or None,
        pages=row.page or None,
        publisher=clean_text(_before_brackets(row.publisher)),
        authors=authors or None,
        references=_references(record.references),
        cited_by=_cited_by(record.citations),
        metrics=metrics,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(identifiers),
        fetched_at=fetched_at,
        links=_links(identifiers, requested),
        facts=facts,
        response_id=response_id,
    )
