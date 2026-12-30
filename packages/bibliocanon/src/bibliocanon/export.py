"""Write a fused :class:`~bibliocanon.model.Work` as CSL-JSON or BibTeX, and
every entity kind as an RDA SKG-IF JSON-LD document or an Apache Parquet file.

The citation formats are lossy: they drop provenance, funding, metrics,
links, and every location but one. The SKG-IF document keeps the fields
bibliocanon has, with ``local_identifier`` set to the entity's canonical id;
the Parquet file keeps one row per entity, with the full entity as a JSON
payload column.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from bibliofabric.export import (
    ExportAuthor,
    ExportRecord,
    ExportVenue,
    WorkType as ExportWorkType,
    as_record,
    as_venue,
)

from .model import Canonical, EntityKind, PartialDate, PersonRef
from .project import Project
from .record import AnyEntity
from .venue import Venue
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


_BIBTEX_ESCAPE_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "^": r"\^{}",
    "~": r"\textasciitilde{}",
}
_BIBTEX_ESCAPE_RE = re.compile(r"[\\{}&%$#_^~]")


def _bibtex_escape(value: str) -> str:
    return _BIBTEX_ESCAPE_RE.sub(
        lambda match: _BIBTEX_ESCAPE_MAP[match.group(0)], value
    )


_BIBTEX_VERBATIM_ESCAPE_MAP: dict[str, str] = {
    "{": "%7B",
    "}": "%7D",
    "\\": "%5C",
    " ": "%20",
}
_BIBTEX_VERBATIM_ESCAPE_RE = re.compile(r"[\x00-\x1f\x7f{}\\\x20]")


def _bibtex_verbatim_escape(value: str) -> str:
    """Keep verbatim BibTeX fields inside their delimiters without escaping URL/DOI syntax."""
    return _BIBTEX_VERBATIM_ESCAPE_RE.sub(
        lambda match: _BIBTEX_VERBATIM_ESCAPE_MAP.get(match.group(0), ""), value
    )


def _format_bibtex_field(name: str, value: str) -> str:
    if name in _VERBATIM_FIELDS:
        return _bibtex_verbatim_escape(value)
    if name in _PREESCAPED_FIELDS:
        return value
    return _bibtex_escape(value)


#: Fields BibTeX and biblatex read verbatim; escaping their contents breaks
#: the identifier or the link.
_VERBATIM_FIELDS = frozenset({"doi", "url"})

#: Fields formatted with their own escaping (such as braced corporate authors).
_PREESCAPED_FIELDS = frozenset({"author"})


def _bibtex_pages(pages: str) -> str:
    """A page range with one doubled dash, keeping ranges already written so."""
    normalized = pages.replace("\u2013", "-")
    return re.sub(r"-+", "-", normalized).replace("-", "--")


def _cite_key(work: Work) -> str:
    family = work.authors[0].family or work.authors[0].name if work.authors else "anon"
    ascii_family = (
        unicodedata.normalize("NFKD", family).encode("ascii", "ignore").decode()
    )
    stem = re.sub(r"[^A-Za-z]", "", ascii_family).lower() or "anon"
    ascii_title = (
        unicodedata.normalize("NFKD", work.title or "")
        .encode("ascii", "ignore")
        .decode()
    )
    words = re.findall(r"[A-Za-z]+", ascii_title)
    word = next((w for w in words if len(w) > 3), words[0] if words else "").lower()  # noqa: PLR2004
    return f"{stem}{work.year or ''}{word}"


def _bijective_suffix(index: int) -> str:
    """Return a bijective base-26 suffix: 0 -> 'a', 25 -> 'z', 26 -> 'aa'."""
    chars: list[str] = []
    n = index + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(ord("a") + rem))
    return "".join(reversed(chars))


def _dedupe_cite_key(key: str, used: set[str]) -> str:
    if key not in used:
        used.add(key)
        return key
    index = 0
    while (candidate := f"{key}{_bijective_suffix(index)}") in used:
        index += 1
    used.add(candidate)
    return candidate


def _format_bibtex_author(person: PersonRef) -> str:
    if person.family and person.given:
        return _bibtex_escape(f"{person.family}, {person.given}")
    if person.family:
        return _bibtex_escape(person.family)
    return f"{{{_bibtex_escape(person.name)}}}"


def _render_bibtex(work: Work, cite_key: str) -> str:
    entry_type = _BIBTEX_TYPES.get(work.type or WorkType.OTHER, "misc")
    venue = work.venue.name if work.venue else None
    venue_field = {
        "article": "journal",
        "incollection": "booktitle",
        "inproceedings": "booktitle",
    }.get(entry_type, "howpublished")
    issn = (
        work.venue.issn_l or (work.venue.issns[0] if work.venue.issns else None)
        if work.venue
        else None
    )
    fields: dict[str, str | None] = {
        "title": _full_title(work),
        "author": " and ".join(
            _format_bibtex_author(person) for person in work.authors or []
        )
        or None,
        venue_field: venue,
        "year": str(work.year) if work.year else None,
        "volume": work.volume,
        "number": work.issue,
        "pages": _bibtex_pages(work.pages) if work.pages else None,
        "publisher": work.publisher,
        "doi": work.pid("doi"),
        "issn": issn,
        "url": _url(work),
        "keywords": ", ".join(work.keywords) if work.keywords else None,
    }
    body = ",\n".join(
        f"  {name} = {{{formatted}}}"
        for name, value in fields.items()
        if value and (formatted := _format_bibtex_field(name, value))
    )
    return f"@{entry_type}{{{cite_key},\n{body}\n}}"


def to_bibtex(work: Work) -> str:
    """Return the work as one BibTeX entry; the key is family name, year, and first title word."""
    return f"{_render_bibtex(work, _cite_key(work))}\n"


def to_bibtex_many(works: Iterable[Work]) -> str:
    """Return the works as BibTeX entries, deduplicating colliding citation keys."""
    used: set[str] = set()
    entries = [
        _render_bibtex(work, _dedupe_cite_key(_cite_key(work), used)) for work in works
    ]
    return "\n\n".join(entries) + ("\n" if entries else "")


_EXPORT_TYPES: dict[WorkType, ExportWorkType] = {
    WorkType.ARTICLE: "article",
    WorkType.REVIEW: "article",
    WorkType.EDITORIAL: "article",
    WorkType.LETTER: "article",
    WorkType.ERRATUM: "article",
    WorkType.PREPRINT: "preprint",
    WorkType.BOOK: "book",
    WorkType.CHAPTER: "chapter",
    WorkType.PROCEEDINGS: "book",
    WorkType.PROCEEDINGS_ARTICLE: "conference-paper",
    WorkType.DISSERTATION: "thesis",
    WorkType.REPORT: "report",
    WorkType.DATASET: "dataset",
    WorkType.SOFTWARE: "software",
    WorkType.PEER_REVIEW: "other",
    WorkType.OTHER: "other",
}


def _split_export_pages(pages: str | None) -> tuple[str | None, str | None]:
    if not pages:
        return None, None
    normalized = re.sub(r"-+", "-", pages.replace("\u2013", "-").replace("\u2014", "-"))
    first, sep, last = normalized.strip().partition("-")
    if not sep:
        return first.strip() or None, None
    return first.strip() or None, last.strip() or None


def _export_license(work: Work) -> str | None:
    for location in work.locations or ():
        if location.license is not None:
            return location.license.spdx or location.license.raw
    for license_item in work.licenses or ():
        return license_item.spdx or license_item.raw
    return None


def _work_issns(work: Work) -> tuple[str, ...]:
    if work.venue is None:
        return ()
    seen: dict[str, None] = {}
    for issn in (work.venue.issn_l, *(work.venue.issns or ())):
        if issn:
            seen[issn] = None
    return tuple(seen)


@as_record.register(Work)
def _work_as_export_record(work: Work) -> ExportRecord:
    first_page, last_page = _split_export_pages(work.pages)
    issued = work.issued or work.published_online or work.published_print
    authors = tuple(
        ExportAuthor(
            name=person.name,
            family=person.family,
            given=person.given,
            orcid=person.orcid,
            affiliations=tuple(org.name for org in person.affiliations if org.name),
        )
        for person in work.authors or ()
    )
    references = tuple(
        value
        for ref in work.references or ()
        if (value := ref.doi or ref.title or ref.raw) is not None
    )
    funders = tuple(
        dict.fromkeys(
            funding.funder_name for funding in work.funding or () if funding.funder_name
        )
    )
    return ExportRecord(
        title=_full_title(work),
        type=_EXPORT_TYPES.get(work.type or WorkType.OTHER, "other"),
        authors=authors,
        year=work.year,
        date=str(issued) if issued is not None else None,
        venue=work.venue.name if work.venue else None,
        volume=work.volume,
        issue=work.issue,
        first_page=first_page,
        last_page=last_page,
        publisher=work.publisher,
        doi=work.pid("doi"),
        url=_url(work),
        issns=_work_issns(work),
        pmid=work.pid("pmid"),
        arxiv_id=work.pid("arxiv"),
        abstract=work.abstract,
        keywords=tuple(work.keywords or ()),
        language=work.language,
        license=_export_license(work),
        references=references,
        funders=funders,
        source="bibliocanon",
        source_id=work.canonical_id,
    )


@as_venue.register(Venue)
def _venue_as_export_venue(venue: Venue) -> ExportVenue:
    return ExportVenue(
        title=venue.name or venue.canonical_id,
        issn_l=venue.issn_l,
        issns=tuple(venue.issns or ()),
        publisher=venue.publisher,
        url=venue.homepage,
    )


def to_csl_json_many(works: Iterable[Work]) -> list[dict[str, Any]]:
    """Return the works as a list of CSL-JSON items."""
    return [to_csl_json(work) for work in works]


SKG_IF_CONTEXT = "https://w3id.org/skg-if/context/1.1.0/skg-if.json"
"""The context URL every SKG-IF JSON-LD document names in ``@context``."""

_PRODUCT_TYPES: dict[WorkType, str] = {
    WorkType.DATASET: "research data",
    WorkType.SOFTWARE: "research software",
}
"""The SKG-IF product types; every other work type is research literature."""

_VENUE_TYPES: dict[str, str] = {
    "journal": "journal",
    "book-series": "book",
    "conference": "conference",
    "repository": "repository",
    "platform": "other",
    "other": "other",
}

_ORG_TYPES: dict[str, str] = {"other": "unspecified"}
"""ROR type names the SKG-IF vocabulary spells differently; the rest are the same."""


def _slug(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return slug or "unnamed"


def _agent_id(kind: str, scheme: str, value: str) -> str:
    """The local identifier of a person or organisation reference.

    Entities of that kind carry the same string as their ``local_identifier``,
    so references name the exported object when it is in the graph.
    """
    return f"urn:biblio:{kind}:{scheme}:{value}"


def _person_ref_id(person: Any) -> str:
    if person.orcid:
        return _agent_id("person", "orcid", person.orcid)
    return _agent_id("person", "name", _slug(person.name))


def _org_ref_id(org: Any) -> str:
    if org.ror:
        return _agent_id("organisation", "ror", org.ror)
    return _agent_id("organisation", "name", _slug(org.name or "unnamed"))


def _lang_dict(*values: str | None) -> dict[str, list[str]] | None:
    """The SKG-IF multilingual object, under the language-unavailable key."""
    texts = [value for value in values if value]
    return {"none": texts} if texts else None


def _date(date: PartialDate | None) -> str | None:
    return str(date) if date is not None else None


def _identifiers(entity: Canonical) -> list[dict[str, str]]:
    return [{"scheme": pid.scheme, "value": pid.value} for pid in entity.identifiers]


def _clean(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if value is not None}


def _skg_if_product(work: Work) -> dict[str, Any]:
    titles = _lang_dict(work.title, work.subtitle)
    abstracts = _lang_dict(work.abstract)
    contributions = [
        _clean(
            {
                "by": _person_ref_id(person),
                "rank": position,
                "role": "author",
                "declared_affiliations": [
                    _org_ref_id(org) for org in person.affiliations if org.ror
                ]
                or None,
            }
        )
        for position, person in enumerate(work.authors or [], start=1)
    ]
    manifestations = [
        _clean(
            {
                "identifiers": [{"scheme": "url", "value": location.url}],
                "version": location.version,
                "licence": location.license.raw
                if location.license and location.license.raw.startswith("http")
                else None,
            }
        )
        for location in work.locations or []
    ]
    issued = work.issued or work.published_online or work.published_print
    return _clean(
        {
            "local_identifier": work.canonical_id,
            "entity_type": "product",
            "identifiers": _identifiers(work) or None,
            "titles": titles,
            "abstracts": abstracts,
            "product_type": _PRODUCT_TYPES.get(
                work.type or WorkType.OTHER, "literature"
            ),
            "contributions": contributions or None,
            "manifestations": manifestations or None,
            "dates": {"publication": [_date(issued)]} if issued is not None else None,
        }
    )


def _skg_if_person(person: Any) -> dict[str, Any]:
    affiliations = [
        _clean(
            {
                "affiliation": _org_ref_id(item.org),
                "period": _clean({"start": _date(item.start), "end": _date(item.end)})
                or None,
            }
        )
        for item in person.affiliations or []
    ]
    return _clean(
        {
            "local_identifier": person.canonical_id,
            "entity_type": "person",
            "identifiers": _identifiers(person) or None,
            "name": person.name,
            "given_name": person.given,
            "family_name": person.family,
            "affiliations": affiliations or None,
            "other_names": person.other_names or None,
            "country": person.country,
            "website": (person.urls or [None])[0],
        }
    )


def _skg_if_organisation(org: Any) -> dict[str, Any]:
    types = [_ORG_TYPES.get(str(value), str(value)) for value in (org.types or [])]
    acronyms = org.acronyms or []
    return _clean(
        {
            "local_identifier": org.canonical_id,
            "entity_type": "organisation",
            "identifiers": _identifiers(org) or None,
            "name": org.name,
            "short_name": acronyms[0] if acronyms else None,
            "other_names": [*(org.other_names or []), *acronyms[1:]] or None,
            "types": types or None,
            "website": org.website,
            "country": org.country,
        }
    )


def _skg_if_venue(venue: Any) -> dict[str, Any]:
    open_access = (
        {"status": "open" if venue.open_access else "closed"}
        if venue.open_access is not None
        else None
    )
    return _clean(
        {
            "local_identifier": venue.canonical_id,
            "entity_type": "venue",
            "identifiers": _identifiers(venue) or None,
            "name": venue.name,
            "acronym": venue.abbreviated_name,
            "other_names": venue.other_names or None,
            "type": _VENUE_TYPES.get(str(venue.type or ""), "unknown"),
            "access_rights": open_access,
        }
    )


def _skg_if_grant(project: Any) -> dict[str, Any]:
    duration = (
        _clean({"start": _date(project.start), "end": _date(project.end)}) or None
    )
    amount = (
        {"currency": project.amount.currency, "funded_amount": project.amount.value}
        if project.amount is not None
        else None
    )
    abstracts = _lang_dict(project.abstract)
    return _clean(
        {
            "local_identifier": project.canonical_id,
            "entity_type": "grant",
            "identifiers": _identifiers(project) or None,
            "titles": _lang_dict(project.title),
            "abstracts": abstracts,
            "grant_number": project.code,
            "acronym": project.acronym,
            "funding_agency": _org_ref_id(project.funder)
            if project.funder is not None
            else None,
            "funding_stream": project.programme,
            "currency": amount["currency"] if amount else None,
            "funded_amount": amount["funded_amount"] if amount else None,
            "duration": duration,
            "keywords": project.keywords or None,
            "website": project.url,
            "beneficiaries": [_org_ref_id(org) for org in project.participants or []]
            or None,
        }
    )


def to_skg_if(entities: Iterable[AnyEntity]) -> dict[str, Any]:
    """Return the entities as one RDA SKG-IF JSON-LD document.

    Works become research products, persons and organisations agents,
    venues venues, and projects grants. Every object's ``local_identifier``
    is its canonical id, and references between objects (authors,
    affiliations, funders) use the same scheme, so a graph that carries the
    referenced kind links them. Fields bibliocanon does not have are omitted.
    """
    graph: list[dict[str, Any]] = []
    for entity in entities:
        if isinstance(entity, Work):
            graph.append(_skg_if_product(entity))
        elif entity.KIND is EntityKind.PERSON:
            graph.append(_skg_if_person(entity))
        elif entity.KIND is EntityKind.ORGANIZATION:
            graph.append(_skg_if_organisation(entity))
        elif entity.KIND is EntityKind.VENUE:
            graph.append(_skg_if_venue(entity))
        else:
            graph.append(_skg_if_grant(entity))
    return {"@context": SKG_IF_CONTEXT, "@graph": graph}


def _label(entity: AnyEntity) -> str | None:
    """The work or project title, else the entity's name."""
    if isinstance(entity, Work | Project):
        return entity.title
    return entity.name


def to_parquet(entities: Iterable[AnyEntity]) -> bytes:
    """Return the entities as one Apache Parquet file.

    One row per entity with its ``kind``, ``canonical_id``, ``label``
    (title or name), its identifiers as ``scheme``/``value`` pairs, and
    the full entity as a JSON ``payload`` column. Reads back with
    pyarrow, DuckDB, or polars.

    Raises:
        ImportError: pyarrow is missing; install the ``parquet`` extra
            (``pip install 'bibliocanon[parquet]'``).
    """
    try:
        import pyarrow as pa  # noqa: PLC0415 - optional extra, imported lazily
        import pyarrow.parquet as pq  # noqa: PLC0415 - optional extra, imported lazily
    except ImportError as error:
        msg = "to_parquet needs the parquet extra: pip install 'bibliocanon[parquet]'"
        raise ImportError(msg) from error
    schema = pa.schema(
        [
            ("kind", pa.string()),
            ("canonical_id", pa.string()),
            ("label", pa.string()),
            (
                "identifiers",
                pa.list_(pa.struct([("scheme", pa.string()), ("value", pa.string())])),
            ),
            ("payload", pa.string()),
        ]
    )
    rows = [
        {
            "kind": entity.kind.value,
            "canonical_id": entity.canonical_id,
            "label": _label(entity),
            "identifiers": _identifiers(entity),
            "payload": entity.model_dump_json(exclude_none=True),
        }
        for entity in entities
    ]
    sink = pa.BufferOutputStream()
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), sink)
    return sink.getvalue().to_pybytes()


__all__ = [
    "SKG_IF_CONTEXT",
    "to_bibtex",
    "to_bibtex_many",
    "to_csl_json",
    "to_csl_json_many",
    "to_parquet",
    "to_skg_if",
]
