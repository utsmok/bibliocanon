"""OpenCitations Meta rows as :class:`~bibliocanon.record.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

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
from bibliocanon.work import WorkFacts, WorkType
from bibliofabric.opencitations.ids import ParsedIdentifier
from bibliofabric.opencitations.models import MetadataRecord

SOURCE = "opencitations"

#: Identifier schemes in a row's ``id`` field that name the record itself.
SAME_SCHEMES = frozenset({"doi", "pmid", "pmcid", "omid", "openalex", "isbn"})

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


def _record_id(identifiers: list[ParsedIdentifier]) -> str:
    """The record's OMID (``br/...``); a DOI when Meta gives no OMID."""
    for identifier in identifiers:
        if identifier.scheme == "omid" and identifier.value.startswith("br/"):
            return identifier.value
    for identifier in identifiers:
        if identifier.scheme == "doi":
            return identifier.value
    raise ValueError(f"OpenCitations row without an omid or doi: {identifiers}")


def _links(identifiers: list[ParsedIdentifier]) -> list[Link]:
    links: dict[tuple[str, str], Link] = {}
    for identifier in identifiers:
        if identifier.scheme not in SAME_SCHEMES:
            continue
        pid = Pid.of(identifier.scheme, identifier.value)
        if pid is None:
            continue
        links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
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


def to_record(
    model: MetadataRecord, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenCitations Meta row to a :class:`SourceRecord`."""
    identifiers = model.identifiers
    source_type = model.type or None
    authors = [
        person for entry in model.authors if (person := _person(entry)) is not None
    ]
    facts = WorkFacts(
        title=clean_text(model.title),
        type=TYPES.get(model.type.lower(), WorkType.OTHER),
        source_type=source_type,
        issued=PartialDate.parse(model.pub_date),
        venue=_venue(model),
        volume=model.volume or None,
        issue=model.issue or None,
        pages=model.page or None,
        publisher=clean_text(_before_brackets(model.publisher)),
        authors=authors or None,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=_record_id(identifiers),
        fetched_at=fetched_at,
        links=_links(identifiers),
        facts=facts,
        response_id=response_id,
    )
