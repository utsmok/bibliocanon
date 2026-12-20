"""Organization sources: ROR, Crossref funders, OpenAlex, OpenAIRE, Wikidata.

ROR is looked up by ROR id, FundRef DOI (``by_funder_doi``), ISNI, and GRID;
Crossref funders by Funder Registry DOI; OpenAlex institutions in batched
requests by ROR and funders one Funder DOI at a time; OpenAIRE organizations
by pid (``https://ror.org/<id>`` form, one request each); Wikidata by SPARQL
``VALUES`` over ROR ids.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bibliofabric.crossref import CrossrefClient
from bibliofabric.gleif import GleifClient
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openaire.filters import OrganizationsFilters
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.openalex.models import Funder as OpenAlexFunder
from bibliofabric.ror import RorClient
from bibliofabric.wikidata import WikidataClient

from ..adapters.organization import crossref, openaire, openalex, ror, wikidata
from ..adapters.organization.opt_in import gleif_organization
from ..model import EntityKind, Pid
from ..record import SourceRecord
from .base import Fetched, SourceSpec, batch, per_pid, scheme_of

KIND = EntityKind.ORGANIZATION

_ROR = frozenset({"ror", "fundref", "isni", "grid"})
_FUNDREF = frozenset({"fundref"})
_OPENALEX = frozenset({"ror", "fundref", "openalex"})
_OPENAIRE = frozenset({"ror"})
_WIKIDATA = frozenset({"ror", "wikidata"})

_WIKIDATA_CHUNK = 100
"""ROR ids per SPARQL ``VALUES`` clause; Wikidata handles far more, but a
modest chunk keeps one query's answer small."""

_SPARQL = """
SELECT ?ror ?item ?itemLabel ?official ?short ?country ?isni ?grid ?fundref ?lei ?inception ?website ?lat ?lng WHERE {{
  VALUES ?ror {{ {values} }}
  ?item wdt:P6782 ?ror .
  OPTIONAL {{ ?item wdt:P1448 ?official }}
  OPTIONAL {{ ?item wdt:P1813 ?short }}
  OPTIONAL {{ ?item wdt:P213 ?isni }}
  OPTIONAL {{ ?item wdt:P2427 ?grid }}
  OPTIONAL {{ ?item wdt:P3153 ?fundref }}
  OPTIONAL {{ ?item wdt:P1278 ?lei }}
  OPTIONAL {{ ?item wdt:P571 ?inception }}
  OPTIONAL {{ ?item wdt:P856 ?website }}
  OPTIONAL {{ ?item wdt:P625 ?coord . BIND(geof:latitude(?coord) AS ?lat) BIND(geof:longitude(?coord) AS ?lng) }}
  OPTIONAL {{ ?item wdt:P17 ?c . ?c wdt:P297 ?country }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
"""

_QID_SPARQL = """
SELECT ?ror ?item ?itemLabel ?official ?short ?country ?isni ?grid ?fundref ?lei ?inception ?website ?lat ?lng WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P6782 ?ror }}
  OPTIONAL {{ ?item wdt:P1448 ?official }}
  OPTIONAL {{ ?item wdt:P1813 ?short }}
  OPTIONAL {{ ?item wdt:P17 ?c . ?c wdt:P297 ?country }}
  OPTIONAL {{ ?item wdt:P213 ?isni }}
  OPTIONAL {{ ?item wdt:P2427 ?grid }}
  OPTIONAL {{ ?item wdt:P3153 ?fundref }}
  OPTIONAL {{ ?item wdt:P1278 ?lei }}
  OPTIONAL {{ ?item wdt:P571 ?inception }}
  OPTIONAL {{ ?item wdt:P856 ?website }}
  OPTIONAL {{ ?item wdt:P625 ?coord . BIND(geof:latitude(?coord) AS ?lat) BIND(geof:longitude(?coord) AS ?lng) }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
"""


def _ror_pid(raw: str) -> Pid | None:
    return Pid.of("ror", raw)


async def _fetch_ror(client: RorClient, pids: list[Pid], timeout: float) -> Fetched:
    """One request per pid; ROR has no batch route.

    A Funder Registry DOI folds through ``by_funder_doi``, ISNI and GRID
    through ``by_external_id``; several organizations may carry one external
    id, and each becomes a record of that pid.
    """

    async def one(pid: Pid) -> list[Any]:
        scheme = scheme_of(pid)
        if scheme == "ror":
            return [await client.organizations.get(pid.value)]
        if scheme == "fundref":
            return list(await client.organizations.by_funder_doi(pid.value))
        if scheme in ("isni", "grid"):
            return list(await client.organizations.by_external_id(pid.value))
        return []

    return await per_pid(one, pids, timeout)


async def _fetch_crossref(
    client: CrossrefClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.funders.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_openalex(
    client: OpenAlexClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Institutions in batched requests by ROR and OpenAlex id; funders one
    Funder DOI each.

    OpenAlex has no ``doi`` filter on the funders route, so funder lookups
    cannot share the batch helper; the single-entity path is free of charge.
    """
    result = Fetched()
    ror_pids = [pid for pid in pids if scheme_of(pid) == "ror"]
    fundref_pids = [pid for pid in pids if scheme_of(pid) == "fundref"]
    openalex_pids = [pid for pid in pids if pid.scheme == "openalex"]
    if ror_pids:
        fetched = await batch(
            lambda values: client.institutions.batch_get(values, field="ror"),
            ror_pids,
            _ror_pid,
            timeout,
        )
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)
    if openalex_pids:
        fetched = await batch(
            lambda values: client.institutions.batch_get(values, field="id"),
            openalex_pids,
            lambda raw: Pid.of("openalex", raw),
            timeout,
        )
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)
    if fundref_pids:
        fetched = await per_pid(
            lambda pid: _funder_by_doi(client, pid.value), fundref_pids, timeout
        )
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)
    return result


async def _funder_by_doi(client: OpenAlexClient, doi: str) -> list[Any]:
    return [await client.funders.get(f"https://doi.org/{doi}")]


async def _fetch_openaire(
    client: OpenAireClient, pids: list[Pid], timeout: float
) -> Fetched:
    """One request per pid: the V4 filter answers one pid per request well.

    OpenAIRE deduplicates, so one pid can answer with several organization
    records (the canonical one plus variants); every one of them is kept.
    """

    async def one(pid: Pid) -> list[Any]:
        page = await client.organizations.search(
            filters=OrganizationsFilters(pid=f"https://ror.org/{pid.value}"),
            page_size=5,
        )
        return list(page.results)

    return await per_pid(one, pids, timeout)


def _row_key(raw: dict[str, Any]) -> str | None:
    """The ROR id a SPARQL row answers for (the ``?ror`` binding)."""
    value = raw.get("ror")
    return value or None


async def _sparql_rows(
    client: WikidataClient, query: str
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Run one chunk query and return the rows keyed by their answer key
    (the ROR id for the ROR query, the QID for the QID query) plus, for each
    row, the QID the row's item carries."""
    result = await client.sparql.query(query)
    merged: dict[str, dict[str, Any]] = {}
    qids: dict[str, str] = {}
    # One item per SPARQL row per fundref binding (?fundref is not
    # aggregated), so rows for the same organization are merged; the plain
    # ``fundref`` value is widened to a list first.
    for plain in result.rows():
        raw: dict[str, Any] = dict(plain)
        item = raw.get("item") or ""
        qid = item.rpartition("/")[2]
        if qid:
            raw["item"] = qid
        fundref = raw.get("fundref")
        if fundref is not None:
            raw["fundref"] = fundref if isinstance(fundref, list) else [fundref]
        key = _row_key(raw) or (qid or None)
        if key is None or not qid:
            continue
        qids[key] = qid
        first = merged.setdefault(key, raw)
        if first is not raw:
            for row_key, value in raw.items():
                if row_key == "fundref":
                    first[row_key] = sorted(
                        {*first.get(row_key, []), *value},
                        key=str,
                    )
                elif not first.get(row_key):
                    first[row_key] = value
    return merged, qids


async def _fetch_wikidata(
    client: WikidataClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Chunk the ROR ids and QIDs into SPARQL ``VALUES`` queries.

    ROR-id rows key on the ROR id, QID rows on the QID; an item that binds
    no ROR id answers only the QID query, and the adapter needs the ROR
    id, so rows without one are no answer.
    """

    async def call(query: str, *, by_qid: bool = False) -> dict[str, Any]:
        merged, qids = await _sparql_rows(client, query)
        if by_qid:
            # The QID query's rows still key on the ROR id; answers map back
            # to the asked QID instead.
            return {
                qids.get(key, key): row for key, row in merged.items() if key in qids
            }
        return merged

    fetched = Fetched()
    ror_pids = [pid for pid in pids if scheme_of(pid) == "ror"]
    qid_pids = [pid for pid in pids if pid.scheme == "wikidata"]
    for start in range(0, len(ror_pids), _WIKIDATA_CHUNK):
        chunk = ror_pids[start : start + _WIKIDATA_CHUNK]
        query = _SPARQL.format(values=" ".join(f'"{pid.value}"' for pid in chunk))
        answers = await batch(
            lambda values, query=query: call(query), chunk, _ror_pid, timeout
        )
        fetched.found.update(answers.found)
        fetched.errors.update(answers.errors)
    for start in range(0, len(qid_pids), _WIKIDATA_CHUNK):
        chunk = qid_pids[start : start + _WIKIDATA_CHUNK]
        query = _QID_SPARQL.format(values=" ".join(f"wd:{pid.value}" for pid in chunk))
        answers = await batch(
            lambda values, query=query: call(query, by_qid=True),
            chunk,
            lambda raw: Pid.of("wikidata", raw),
            timeout,
        )
        fetched.found.update(answers.found)
        fetched.errors.update(answers.errors)
    return fetched


def _openalex_adapt(
    model: Any, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Institutions and funders share one source; dispatch on the model type."""
    if isinstance(model, OpenAlexFunder):
        return openalex.funder_to_record(
            model, fetched_at=fetched_at, response_id=response_id
        )
    return openalex.institution_to_record(
        model, fetched_at=fetched_at, response_id=response_id
    )


def _wikidata_adapt(
    model: dict[str, Any], *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """The fetch stores one raw SPARQL row per ROR id; validate it here."""
    return wikidata.to_record(
        wikidata.row_of(model), fetched_at=fetched_at, response_id=response_id
    )


async def _fetch_gleif(client: GleifClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.lei_records.get(pid.value)]

    return await per_pid(one, pids, timeout)


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec("ror", KIND, _ROR, RorClient, _fetch_ror, ror.to_record),
    SourceSpec(
        "crossref",
        KIND,
        _FUNDREF,
        CrossrefClient,
        _fetch_crossref,
        crossref.to_record,
    ),
    SourceSpec(
        "openalex",
        KIND,
        _OPENALEX,
        OpenAlexClient,
        _fetch_openalex,
        _openalex_adapt,
    ),
    SourceSpec(
        "openaire",
        KIND,
        _OPENAIRE,
        OpenAireClient,
        _fetch_openaire,
        openaire.to_record,
    ),
    SourceSpec(
        "wikidata",
        KIND,
        _WIKIDATA,
        WikidataClient,
        _fetch_wikidata,
        _wikidata_adapt,
    ),
    # Opt-in organization source (BC-74).
    SourceSpec(
        "gleif",
        KIND,
        frozenset({"lei"}),
        GleifClient,
        _fetch_gleif,
        gleif_organization,
        default=False,
    ),
)

__all__ = ["KIND", "SPECS"]
