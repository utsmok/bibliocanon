"""Write a fused :class:`~bibliocanon.model.Work` as CSL-JSON or BibTeX.

Both formats are lossy: they drop provenance, funding, metrics, links, and
every location but one.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .model import PartialDate
from .work import Work, WorkType

_CSL_TYPES: dict[WorkType, str] = {
    WorkType.ARTICLE: "article-journal",
    WorkType.REVIEW: "article-journal",
    WorkType.EDITORIAL: "article-journal",
    WorkType.LETTER: "article-journal",
    WorkType.ERRATUM: "article-journal",
    WorkType.PREPRINT: "article",
    WorkType.BOOK: "book",
    WorkType.CHAPTER: "chapter",
    WorkType.PROCEEDINGS: "book",
    WorkType.PROCEEDINGS_ARTICLE: "paper-conference",
    WorkType.DISSERTATION: "thesis",
    WorkType.REPORT: "report",
    WorkType.DATASET: "dataset",
    WorkType.SOFTWARE: "software",
    WorkType.PEER_REVIEW: "review",
    WorkType.OTHER: "document",
}

_BIBTEX_TYPES: dict[WorkType, str] = {
    WorkType.ARTICLE: "article",
    WorkType.REVIEW: "article",
    WorkType.EDITORIAL: "article",
    WorkType.LETTER: "article",
    WorkType.ERRATUM: "article",
    WorkType.BOOK: "book",
    WorkType.CHAPTER: "incollection",
    WorkType.PROCEEDINGS: "proceedings",
    WorkType.PROCEEDINGS_ARTICLE: "inproceedings",
    WorkType.DISSERTATION: "phdthesis",
    WorkType.REPORT: "techreport",
}


def _date_parts(date: PartialDate) -> dict[str, list[list[int]]]:
    parts = [date.year]
    if date.month is not None:
        parts.append(date.month)
        if date.day is not None:
            parts.append(date.day)
    return {"date-parts": [parts]}


def _full_title(work: Work) -> str | None:
    if work.title and work.subtitle:
        return f"{work.title}: {work.subtitle}"
    return work.title


def _url(work: Work) -> str | None:
    """The primary location's URL, else the best free-to-read one, else the first."""
    locations = work.locations or []
    for location in locations:
        if location.primary:
            return location.url
    for location in locations:
        if location.best_oa:
            return location.url
    return locations[0].url if locations else None


def to_csl_json(work: Work) -> dict[str, Any]:
    """Return the work as one CSL-JSON item."""
    item: dict[str, Any] = {
        "id": work.canonical_id,
        "type": _CSL_TYPES.get(work.type or WorkType.OTHER, "document"),
    }
    optional: dict[str, Any] = {
        "title": _full_title(work),
        "container-title": work.venue.name if work.venue else None,
        "ISSN": work.venue.issns[0] if work.venue and work.venue.issns else None,
        "volume": work.volume,
        "issue": work.issue,
        "page": work.pages,
        "publisher": work.publisher,
        "abstract": work.abstract,
        "language": work.language,
        "DOI": work.pid("doi"),
        "PMID": work.pid("pmid"),
        "PMCID": work.pid("pmcid"),
        "URL": _url(work),
        "keyword": ", ".join(work.keywords) if work.keywords else None,
    }
    item.update({key: value for key, value in optional.items() if value})
    issued = work.issued or work.published_online or work.published_print
    if issued is not None:
        item["issued"] = _date_parts(issued)
    if work.authors:
        item["author"] = [
            {
                "family": person.family,
                **({"given": person.given} if person.given else {}),
            }
            if person.family
            else {"literal": person.name}
            for person in work.authors
        ]
    return item


def _bibtex_escape(value: str) -> str:
    return re.sub(r"([&%$#_{}])", r"\\\1", value)


#: Fields BibTeX and biblatex read verbatim; escaping their contents breaks
#: the identifier or the link.
_VERBATIM_FIELDS = frozenset({"doi", "url"})


def _bibtex_pages(pages: str) -> str:
    """A page range with one doubled dash, keeping ranges already written so."""
    return re.sub(r"-+", "-", pages).replace("-", "--")


def _cite_key(work: Work) -> str:
    family = work.authors[0].family or work.authors[0].name if work.authors else "anon"
    ascii_family = (
        unicodedata.normalize("NFKD", family).encode("ascii", "ignore").decode()
    )
    stem = re.sub(r"[^A-Za-z]", "", ascii_family).lower() or "anon"
    word = next(
        (w for w in re.findall(r"[A-Za-z]+", work.title or "") if len(w) > 3),  # noqa: PLR2004
        "",
    ).lower()
    return f"{stem}{work.year or ''}{word}"


def to_bibtex(work: Work) -> str:
    """Return the work as one BibTeX entry; the key is family name, year, and first title word."""
    entry_type = _BIBTEX_TYPES.get(work.type or WorkType.OTHER, "misc")
    venue = work.venue.name if work.venue else None
    venue_field = {
        "article": "journal",
        "incollection": "booktitle",
        "inproceedings": "booktitle",
    }.get(entry_type, "howpublished")
    fields: dict[str, str | None] = {
        "title": _full_title(work),
        "author": " and ".join(
            f"{person.family}, {person.given}"
            if person.family and person.given
            else person.name
            for person in work.authors or []
        )
        or None,
        venue_field: venue,
        "year": str(work.year) if work.year else None,
        "volume": work.volume,
        "number": work.issue,
        "pages": _bibtex_pages(work.pages) if work.pages else None,
        "publisher": work.publisher,
        "doi": work.pid("doi"),
        "issn": work.venue.issn_l if work.venue else None,
        "url": _url(work),
        "keywords": ", ".join(work.keywords) if work.keywords else None,
    }
    body = ",\n".join(
        f"  {name} = {{{value if name in _VERBATIM_FIELDS else _bibtex_escape(value)}}}"
        for name, value in fields.items()
        if value
    )
    return f"@{entry_type}{{{_cite_key(work)},\n{body}\n}}\n"


__all__ = ["to_bibtex", "to_csl_json"]
