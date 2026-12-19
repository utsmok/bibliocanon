"""``POST /api/identify``: what a pasted identifier is and what to do with it."""

from __future__ import annotations

import re
from functools import cache

from fastapi import APIRouter

from .. import registry
from ..schemas import Identified, IdentifyRequest, RunRequest, Suggestion

router = APIRouter(prefix="/api", tags=["identify"])

_RAID_URL = re.compile(r"^(https?://(?:www\.)?raid\.org(?:\.au)?/\S+)$", re.IGNORECASE)
_RAID_PREFIX = re.compile(r"^raid:(\S+)$", re.IGNORECASE)
_AWARD_PREFIX = re.compile(r"^award:([^/\s]+/\S+)$", re.IGNORECASE)


@cache
def _known_funder_award_pattern() -> re.Pattern[str] | None:
    try:
        from bibliocanon.project import FUNDERS  # noqa: PLC0415
    except ImportError:
        return None
    codes = sorted(
        (re.escape(funder.code) for funder in FUNDERS), key=len, reverse=True
    )
    if not codes:
        return None
    return re.compile(rf"^((?:{'|'.join(codes)})/\S+)$", re.IGNORECASE)


_URL_PREFIXES = (
    (re.compile(r"^https?://(?:dx\.)?doi\.org/(.+)$", re.IGNORECASE), "doi"),
    (re.compile(r"^https?://orcid\.org/(.+)$", re.IGNORECASE), "orcid"),
    (re.compile(r"^https?://(?:www\.)?ror\.org/(.+)$", re.IGNORECASE), "ror"),
    (
        re.compile(r"^https?://portal\.issn\.org/resource/ISSN/(.+)$", re.IGNORECASE),
        "issn",
    ),
)
_DOI = re.compile(r"^(10\.\d{4,9}/\S+?)$")
_ISSN = re.compile(r"^(\d{4}-\d{3}[\dX])$")
_ORCID = re.compile(r"^(\d{4}-\d{4}-\d{4}-\d{3}[\dX])$")
_ROR = re.compile(r"^(0[a-z0-9]{8})$", re.IGNORECASE)
_OPENALEX = re.compile(r"^(?:https?://openalex\.org/)?([WASIF]\d{4,})$", re.IGNORECASE)
_WIKIDATA = re.compile(r"^(?:https?://www\.wikidata\.org/wiki/)?(Q\d+)$", re.IGNORECASE)
_ARXIV = re.compile(
    r"^(?:https?://arxiv\.org/abs/)?(\d{4}\.\d{4,5})(v\d+)?$", re.IGNORECASE
)
_PMID = re.compile(r"^(\d{1,9})$", re.IGNORECASE)
_PMCID = re.compile(r"^(PMC\d{1,9})$", re.IGNORECASE)
_FUNDER_PREFIX = "10.13039/"

#: (module, resource) pairs whose ``get`` takes the identifier.
_RUN_TARGETS: dict[str, list[tuple[str, str]]] = {
    "doi": [("crossref", "works"), ("openalex", "works"), ("datacite", "dois")],
    "funder": [("crossref", "funders"), ("openalex", "funders")],
    "orcid": [("orcid", "records"), ("openalex", "authors")],
    "ror": [("ror", "organizations"), ("openalex", "institutions")],
    "issn": [("issn", "records"), ("openalex", "sources")],
    "openalex:W": [("openalex", "works")],
    "openalex:A": [("openalex", "authors")],
    "openalex:S": [("openalex", "sources")],
    "openalex:I": [("openalex", "institutions")],
    "openalex:F": [("openalex", "funders")],
    "wikidata": [("wikidata", "entities")],
    "arxiv": [("arxiv", "query")],
    "pmid": [("pubmed", "ids"), ("europepmc", "articles")],
    "pmcid": [("europepmc", "articles")],
}

#: Canon kinds a Wikidata QID may name; the canon suggestion offers each.
_WIKIDATA_KINDS = ("work", "person", "organization", "venue")

_CANON_KINDS: dict[str, str] = {
    "doi": "work",
    "funder": "organization",
    "orcid": "person",
    "ror": "organization",
    "issn": "venue",
    "raid": "project",
    "award": "project",
    "openalex:W": "work",
    "openalex:A": "person",
    "openalex:S": "venue",
    "openalex:I": "organization",
    "openalex:F": "organization",
}

#: The identifier form each resource's ``get`` expects.
_ID_FORMS: dict[str, dict[str, str]] = {
    "openalex": {
        "doi": "https://doi.org/{value}",
        "funder": "https://doi.org/{value}",
        "orcid": "https://orcid.org/{value}",
        "ror": "https://ror.org/{value}",
    },
}


def detect(text: str) -> tuple[str, str] | None:
    """The (scheme, value) of one pasted identifier, or ``None``.

    Crossref Funder Registry DOIs (prefix ``10.13039/``) come back as scheme
    ``funder`` and OpenAlex ids as ``openalex:<letter>``, because they name
    other kinds of entities than a work DOI or each other.
    """
    cleaned = text.strip()
    found = _detect_plain(cleaned)
    if found is None:
        if match := _OPENALEX.match(cleaned):
            value = match.group(1).upper()
            return f"openalex:{value[0]}", value
        if match := _WIKIDATA.match(cleaned):
            return "wikidata", match.group(1).upper()
        if match := _ARXIV.match(cleaned):
            return "arxiv", match.group(1)
        if match := _PMCID.match(cleaned):
            return "pmcid", match.group(1).upper()
        if match := _PMID.match(cleaned):
            return "pmid", match.group(1)
        return None
    scheme, value = found
    if scheme == "doi" and value.lower().startswith(_FUNDER_PREFIX):
        return "funder", value
    return scheme, value


def _detect_plain(cleaned: str) -> tuple[str, str] | None:
    # RAiD URLs carry DOI-like handles, so match them before generic DOI rules.
    if match := _RAID_URL.match(cleaned):
        return "raid", match.group(1)
    if match := _RAID_PREFIX.match(cleaned):
        return "raid", match.group(1)
    if match := _AWARD_PREFIX.match(cleaned):
        return "award", match.group(1)
    if (award_pattern := _known_funder_award_pattern()) and (
        match := award_pattern.match(cleaned)
    ):
        return "award", match.group(1)
    for pattern, scheme in _URL_PREFIXES:
        if match := pattern.match(cleaned):
            return scheme, match.group(1)
    for pattern in (_DOI, _ISSN, _ORCID, _ROR):
        if match := pattern.match(cleaned):
            scheme = {
                _DOI: "doi",
                _ISSN: "issn",
                _ORCID: "orcid",
                _ROR: "ror",
            }[pattern]
            value = match.group(1)
            if scheme == "ror":
                value = value.lower()
            return scheme, value
    return None


@router.post("/identify")
def identify(payload: IdentifyRequest) -> Identified:
    """Recognize one pasted identifier and propose canon and run actions."""
    text = payload.text
    detected = detect(text)
    if detected is None:
        return Identified(text=text, scheme=None, value=None, suggestions=[])
    scheme, value = detected
    suggestions: list[Suggestion] = []
    suggestions.extend(_canon_suggestions(scheme, value))
    suggestions.extend(_run_suggestions(scheme, value))
    return Identified(text=text, scheme=scheme, value=value, suggestions=suggestions)


def _canon_suggestions(scheme: str, value: str) -> list[Suggestion]:
    """Canon suggestions via bibliocanon's own identifier reader.

    Most schemes name one entity kind; a Wikidata QID may name any of the
    canon kinds, so it gets one suggestion per kind.
    """
    kinds = (
        _WIKIDATA_KINDS
        if scheme == "wikidata"
        else ([_CANON_KINDS[scheme]] if scheme in _CANON_KINDS else [])
    )
    if not kinds:
        return []
    try:
        # bibliocanon is the canon service's domain; identify only borrows
        # its identifier reader, and stays usable when the import fails.
        from bibliocanon.canon import pid_for  # noqa: PLC0415
        from bibliocanon.model import EntityKind  # noqa: PLC0415
    except ImportError:
        return []
    out: list[Suggestion] = []
    raw_for_pid = f"{scheme}:{value}" if scheme in {"raid", "award"} else value
    for kind in kinds:
        try:
            pid = pid_for(EntityKind[kind.upper()], raw_for_pid)
        except (KeyError, ValueError):
            continue
        out.append(
            Suggestion(
                action="canon",
                label=f"Resolve as {kind}",
                kind=kind,
                pid=f"{pid.scheme}:{pid.value}",
            )
        )
    return out


def _run_suggestions(scheme: str, value: str) -> list[Suggestion]:
    """Run suggestions on real catalog resources whose ``get`` takes the id."""
    catalog = registry.get_catalog()
    out: list[Suggestion] = []
    for module, resource in _RUN_TARGETS.get(scheme, []):
        client = next((c for c in catalog.clients if c.module == module), None)
        if client is None:
            continue
        resource_spec = next((r for r in client.resources if r.name == resource), None)
        if resource_spec is None or not any(
            m.name == "get" for m in resource_spec.methods
        ):
            continue
        arg_value = _ID_FORMS.get(module, {}).get(scheme, "{value}").format(value=value)
        out.append(
            Suggestion(
                action="run",
                label=f"{client.title} {resource}: get",
                run=RunRequest(
                    client=module,
                    resource=resource,
                    method="get",
                    args={"id": arg_value},
                ),
            )
        )
    return out
