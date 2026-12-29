"""Work sources: each looks works up by DOI.

Europe PMC is not a default source: it holds biomedical literature only,
and it fetches DOIs in OR-query chunks. Repository records come from
OAI-PMH harvests (:mod:`bibliocanon.harvest`), not from lookups.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from itertools import batched
from typing import Any

from bibliofabric import BaseApiClient, BaseApiSettings, NotFoundError, WithheldError
from bibliofabric.arxiv import ArxivClient
from bibliofabric.crossref import CrossrefClient
from bibliofabric.crossref.retraction_watch import RetractionWatchRecord
from bibliofabric.datacite import DataCiteClient
from bibliofabric.dblp import DblpClient
from bibliofabric.europepmc import EuropePmcClient
from bibliofabric.icite import ICiteClient
from bibliofabric.ids import normalize_doi
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.opencitations import OpenCitationsClient
from bibliofabric.pubmed import PubmedClient
from bibliofabric.rxiv import RxivClient
from bibliofabric.semanticscholar import SemanticScholarClient
from bibliofabric.wikidata import WikidataClient
from bibliofabric.wikidata.dialect import SPARQL_SCHOLARLY_BASE_URL
from bibliofabric.zenodo import ZenodoClient

from ..adapters.work import (
    arxiv,
    crossref,
    datacite,
    europepmc,
    europepmc_fulltext,
    openaire,
    openalex,
    opencitations,
    retraction_watch,
    wikidata,
)
from ..adapters.work.opt_in import (
    dblp_work,
    icite_work,
    pubmed_work,
    rxiv_work,
    semanticscholar_work,
    zenodo_work,
)
from ..model import EntityKind, Pid
from ..record import SourceRecord
from .base import (
    PER_PID_CONCURRENCY,
    Fetched,
    SourceSpec,
    _within,
    batch,
    per_pid,
    scheme_of,
)

KIND = EntityKind.WORK
_DOI = frozenset({"doi"})
_OPENALEX = frozenset({"doi", "pmid", "pmcid", "openalex"})

logger = logging.getLogger(__name__)

EUROPEPMC_CHUNK = 15
"""DOIs one Europe PMC search request carries in its OR query."""
EUROPEPMC_PAGE_SIZE = 25
"""Results requested per chunk: every hit names one of the queried DOIs."""

#: ``batch_get`` fields by pid scheme; OpenAlex has no ``id`` filter, so the
#: client maps ``id`` to the ``openalex`` filter.
_OPENALEX_FIELDS = {"doi": "doi", "pmid": "pmid", "pmcid": "pmcid", "openalex": "id"}


def _doi(raw: str) -> Pid | None:
    return Pid.of("doi", raw)


def _pmcid_url(value: str) -> str:
    """OpenAlex matches a PMCID against the full URL in the work's ids block."""
    value = value if value.upper().startswith("PMC") else f"PMC{value}"
    return f"https://www.ncbi.nlm.nih.gov/pmc/{value}/"


_OPENALEX_QUERIES = {
    "doi": lambda value: value,
    "pmid": lambda value: value,
    "pmcid": _pmcid_url,
    "openalex": lambda value: value,
}

_WIKIDATA_QID_QUERY = """SELECT ?item ?itemLabel (GROUP_CONCAT(DISTINCT ?doi; separator=" ") AS ?dois) (GROUP_CONCAT(DISTINCT ?pmid; separator=" ") AS ?pmids) (GROUP_CONCAT(DISTINCT ?pmcid; separator=" ") AS ?pmcids) (GROUP_CONCAT(DISTINCT ?arxiv; separator=" ") AS ?arxivs) (GROUP_CONCAT(DISTINCT ?openalex; separator=" ") AS ?openalexs) WHERE {
  VALUES ?item { %(values)s }
  OPTIONAL { ?item wdt:P356 ?doi }
  OPTIONAL { ?item wdt:P698 ?pmid }
  OPTIONAL { ?item wdt:P932 ?pmcid }
  OPTIONAL { ?item wdt:P818 ?arxiv }
  OPTIONAL { ?item wdt:P10283 ?openalex }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} GROUP BY ?item ?itemLabel LIMIT 1000"""


async def _fetch_openalex(
    client: OpenAlexClient, pids: list[Pid], timeout: float
) -> Fetched:
    """DOIs and OpenAlex ids in batched requests; PMIDs and PMCIDs filter by
    their external id, whose answers key back through the works' ids block."""
    result = Fetched()
    by_scheme: dict[str, list[Pid]] = {}
    for pid in pids:
        by_scheme.setdefault(scheme_of(pid), []).append(pid)
    for scheme, group in by_scheme.items():
        query = _OPENALEX_QUERIES[scheme]
        fetched = await batch(
            lambda values, scheme=scheme, query=query: client.works.batch_get(
                [query(value) for value in values], field=_OPENALEX_FIELDS[scheme]
            ),
            group,
            lambda raw, scheme=scheme: Pid.of(
                scheme, raw.rsplit("PMC", 1)[-1].lower() if scheme == "pmcid" else raw
            ),
            timeout,
        )
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)
    return result


async def _fetch_crossref(
    client: CrossrefClient, pids: list[Pid], timeout: float
) -> Fetched:
    return await batch(client.works.batch_get_by_doi, pids, _doi, timeout)


async def _fetch_openaire(
    client: OpenAireClient, pids: list[Pid], timeout: float
) -> Fetched:
    return await batch(client.research_products.batch_get_by_doi, pids, _doi, timeout)


async def _fetch_datacite(
    client: DataCiteClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.dois.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_opencitations(
    client: OpenCitationsClient, pids: list[Pid], timeout: float
) -> Fetched:
    """The Meta row of each DOI, wrapped with its Index references and citations.

    Both Index routes are asked together; one route failing keeps the Meta
    row with the other side's answer empty and adds a non-fatal failure
    note (:attr:`Fetched.warnings`), because a broken Index must not erase
    the metadata OpenCitations did return.
    """
    result = Fetched()
    gate = asyncio.Semaphore(PER_PID_CONCURRENCY)

    async def side(
        name: str, call: Callable[[str], Awaitable[list[Any]]], pid: Pid
    ) -> list[Any] | Exception:
        try:
            return await _within(call(f"doi:{pid.value}"), timeout)
        except WithheldError as error:  # withheld is a note, never "no rows"
            return error
        except NotFoundError:  # the Index holds no rows for this side
            return []
        except Exception as error:  # noqa: BLE001 - a failed side stays empty
            logger.warning("OpenCitations %s lookup failed for %s", name, pid.value)
            return error

    async def one(pid: Pid) -> None:
        async with gate:
            try:
                rows = await _within(client.meta.metadata(f"doi:{pid.value}"), timeout)
            except WithheldError as error:
                result.errors[pid] = error
                return
            except NotFoundError:
                return
            except Exception as error:  # noqa: BLE001
                result.errors[pid] = error
                return
            if not rows:
                return
            citations, references = await asyncio.gather(
                side("citations", client.index.citations, pid),
                side("references", client.index.references, pid),
            )
        notes = [
            note for note in (citations, references) if isinstance(note, Exception)
        ]
        if notes:
            result.warnings[pid] = notes
        result.found[pid] = [
            opencitations.OpenCitationsWork(
                meta=row,
                citations=citations if isinstance(citations, list) else [],
                references=references if isinstance(references, list) else [],
                requested=pid.value,
            )
            for row in rows
        ]

    await asyncio.gather(*(one(pid) for pid in pids))
    return result


async def _fetch_arxiv(client: ArxivClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.query.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_europepmc(
    client: EuropePmcClient, pids: list[Pid], timeout: float
) -> Fetched:
    """DOIs in OR-query chunks of :data:`EUROPEPMC_CHUNK`, matched back to
    the requested DOIs locally by their normalized value. One failed or slow
    request fails only its own chunk's ids."""
    result = Fetched()
    gate = asyncio.Semaphore(PER_PID_CONCURRENCY)

    async def chunk(group: list[Pid]) -> None:
        query = " OR ".join(f'DOI:"{pid.value}"' for pid in group)
        async with gate:
            try:
                page = await asyncio.wait_for(
                    client.articles.search(
                        query=query,
                        result_type="core",
                        page_size=EUROPEPMC_PAGE_SIZE,
                    ),
                    timeout,
                )
            except WithheldError as error:  # noqa: BLE001 - one chunk's ids only
                result.errors.update(dict.fromkeys(group, error))
                return
            except NotFoundError:
                return
            except Exception as error:  # noqa: BLE001 - one chunk's ids only
                result.errors.update(dict.fromkeys(group, error))
                return
        by_doi: dict[str, list[Any]] = {}
        for article in page.results:
            if article.doi is not None:
                by_doi.setdefault(normalize_doi(article.doi), []).append(article)
        for asked in group:
            if models := by_doi.get(asked.value):
                result.found[asked] = models

    await asyncio.gather(
        *(chunk(list(group)) for group in batched(pids, EUROPEPMC_CHUNK))
    )
    return result


async def _fetch_europepmc_fulltext(
    client: EuropePmcClient, pids: list[Pid], timeout: float
) -> Fetched:
    """One JATS document per identifier, up to :data:`PER_PID_CONCURRENCY`
    at a time. A DOI is searched for its PMCID first, and that PMCID is
    traced in ``routed``; a preprint record (``PPR``) has no full text.
    Every error is a failure, ``NotFoundError`` included, because the search
    already named the record: a document without a body must never be
    stored as a cached absence."""
    result = Fetched()
    gate = asyncio.Semaphore(PER_PID_CONCURRENCY)

    async def pmcid_of(pid: Pid) -> Pid | None:
        if pid.scheme == "pmcid":
            return pid
        page = await asyncio.wait_for(
            client.articles.search(query=f'DOI:"{pid.value}"', result_type="lite"),
            timeout,
        )
        for hit in page.results:
            if hit.source != "PPR" and normalize_doi(hit.doi or "") == pid.value:
                return Pid.of("pmcid", hit.pmcid)
        return None

    async def one(pid: Pid) -> None:
        async with gate:
            try:
                pmcid = await pmcid_of(pid)
                if pmcid is None:
                    return
                if pmcid != pid:
                    result.routed[pid] = pmcid
                article = await asyncio.wait_for(
                    client.articles.full_text(pmcid.value), timeout
                )
                if not article.has_body:
                    # An abstract-only record, or the stub for an article
                    # whose publisher withholds the full text.
                    raise WithheldError(f"Europe PMC serves no body for {pmcid.value}.")
            except Exception as error:  # noqa: BLE001 - one identifier's requests only
                result.errors[pid] = error
                return
        result.found[pid] = [article]

    await asyncio.gather(*(one(pid) for pid in pids))
    return result


async def _fetch_wikidata(
    client: WikidataClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Answer every QID with one SPARQL query over a ``VALUES`` clause.

    Scholarly articles live on the scholarly WDQS endpoint since the
    2025-05-09 graph split, so the spec's client points there.

    The query aggregates the work ids Wikidata holds per item, so the
    answer keys back to the queried QID: the DOI (P356), the PMID (P698),
    the PMCID (P932), the arXiv id (P818), and the OpenAlex id (P10283),
    each space-separated when an item holds several. The record only links
    them, so the resolver asks the work sources for every linked id in the
    next round.
    """

    async def call(values: list[str]) -> dict[str, Any]:
        sparql = await client.sparql.query(
            _WIKIDATA_QID_QUERY % {"values": " ".join(f"wd:{v}" for v in values)}
        )
        rows: dict[str, Any] = {}
        for row in sparql.results.bindings if sparql.results else []:
            item = row.get("item")
            if item is None:
                continue
            rows[item.value.rsplit("/", 1)[-1]] = row
        return rows

    return await batch(call, pids, lambda raw: Pid.of("wikidata", raw), timeout)


async def _fetch_pubmed(
    client: PubmedClient, pids: list[Pid], timeout: float
) -> Fetched:
    result = Fetched()
    if not pids:
        return result
    try:
        articles = await asyncio.wait_for(
            client.records.by_ids([pid.value for pid in pids]), timeout
        )
    except Exception as error:  # noqa: BLE001
        result.errors = dict.fromkeys(pids, error)
        return result
    wanted = {pid.value: pid for pid in pids}
    for article in articles:
        citation = article.medline_citation
        pmid = str(citation.pmid) if citation is not None and citation.pmid else None
        if pmid and pmid in wanted:
            result.found.setdefault(wanted[pmid], []).append(article)
    return result


async def _fetch_icite(client: ICiteClient, pids: list[Pid], timeout: float) -> Fetched:
    return await batch(
        client.pubs.batch_get_by_pmid,
        pids,
        lambda raw: Pid.of("pmid", str(raw)),
        timeout,
    )


async def _fetch_rxiv(client: RxivClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return list(await client.details.by_doi(pid.value))

    return await per_pid(one, pids, timeout)


async def _fetch_dblp(client: DblpClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        page = await client.publications.search(query=pid.value, page_size=3)
        return [
            item
            for item in page.results
            if item.doi and normalize_doi(item.doi) == pid.value
        ]

    return await per_pid(one, pids, timeout)


async def _fetch_zenodo(
    client: ZenodoClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        page = await client.records.search(query=f'doi:"{pid.value}"', page_size=3)
        return list(page.results)

    return await per_pid(one, pids, timeout)


def _s2_query_id(pid: Pid) -> str:
    if pid.scheme == "doi":
        return f"DOI:{pid.value}"
    if pid.scheme == "pmid":
        return f"PMID:{pid.value}"
    if pid.scheme == "arxiv":
        return f"ARXIV:{pid.value}"
    return pid.value


async def _fetch_semanticscholar(
    client: SemanticScholarClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.papers.get(_s2_query_id(pid))]

    return await per_pid(one, pids, timeout)


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec(
        "openalex", KIND, _OPENALEX, OpenAlexClient, _fetch_openalex, openalex.to_record
    ),
    SourceSpec(
        "crossref",
        KIND,
        _DOI,
        CrossrefClient,
        _fetch_crossref,
        crossref.to_record,
        agencies=frozenset({"crossref"}),
    ),
    SourceSpec(
        "datacite",
        KIND,
        _DOI,
        DataCiteClient,
        _fetch_datacite,
        datacite.to_record,
        agencies=frozenset({"datacite"}),
    ),
    SourceSpec(
        "openaire", KIND, _DOI, OpenAireClient, _fetch_openaire, openaire.to_record
    ),
    SourceSpec(
        "opencitations",
        KIND,
        _DOI,
        OpenCitationsClient,
        _fetch_opencitations,
        opencitations.to_record,
    ),
    SourceSpec(
        "europepmc",
        KIND,
        _DOI,
        EuropePmcClient,
        _fetch_europepmc,
        europepmc.to_record,
        default=False,
    ),
    SourceSpec(
        "europepmc_fulltext",
        KIND,
        frozenset({"doi", "pmcid"}),
        EuropePmcClient,
        _fetch_europepmc_fulltext,
        europepmc_fulltext.to_record,
        default=False,
    ),
    SourceSpec(
        "arxiv", KIND, frozenset({"arxiv"}), ArxivClient, _fetch_arxiv, arxiv.to_record
    ),
    SourceSpec(
        "wikidata",
        KIND,
        frozenset({"wikidata"}),
        lambda: WikidataClient(sparql_base_url=SPARQL_SCHOLARLY_BASE_URL),
        _fetch_wikidata,
        wikidata.to_record,
    ),
    # Opt-in work sources (BC-74).
    SourceSpec(
        "pubmed",
        KIND,
        frozenset({"pmid"}),
        PubmedClient,
        _fetch_pubmed,
        pubmed_work,
        default=False,
    ),
    SourceSpec(
        "icite",
        KIND,
        frozenset({"pmid"}),
        ICiteClient,
        _fetch_icite,
        icite_work,
        default=False,
    ),
    SourceSpec(
        "rxiv",
        KIND,
        _DOI,
        RxivClient,
        _fetch_rxiv,
        rxiv_work,
        default=False,
    ),
    SourceSpec(
        "dblp",
        KIND,
        _DOI,
        DblpClient,
        _fetch_dblp,
        dblp_work,
        default=False,
    ),
    SourceSpec(
        "zenodo",
        KIND,
        _DOI,
        ZenodoClient,
        _fetch_zenodo,
        zenodo_work,
        default=False,
    ),
    SourceSpec(
        "semanticscholar",
        KIND,
        frozenset({"doi", "s2", "pmid", "arxiv"}),
        SemanticScholarClient,
        _fetch_semanticscholar,
        semanticscholar_work,
        default=False,
    ),
)


def _adapt_retraction_watch(
    model: RetractionWatchRecord,
    *,
    fetched_at: datetime,
    response_id: int | None = None,
) -> SourceRecord:
    record = retraction_watch.to_record(
        model, fetched_at=fetched_at, response_id=response_id
    )
    if record is None:
        raise ValueError("Retraction Watch row is not a valid retraction")
    return record


def retraction_watch_source(
    index: Mapping[str | None, Sequence[RetractionWatchRecord]],
) -> SourceSpec:
    """Build an opt-in offline ``SourceSpec`` backed by a Retraction Watch index.

    Not registered as a default source so resolving a work never downloads the
    bulk CSV automatically.
    """

    async def fetch(_client: Any, pids: list[Pid], _timeout: float) -> Fetched:
        result = Fetched()
        for pid in pids:
            if pid.scheme != "doi":
                continue
            rows = [
                row
                for row in index.get(pid.value, ())
                if (row.retraction_nature or "").strip().casefold() == "retraction"
                and Pid.of("doi", row.original_paper_doi) is not None
            ]
            if rows:
                result.found[pid] = rows
        return result

    return SourceSpec(
        retraction_watch.SOURCE,
        KIND,
        _DOI,
        lambda: BaseApiClient(
            base_url="https://api.crossref.org",
            settings=BaseApiSettings(),
        ),
        fetch,
        _adapt_retraction_watch,
        default=False,
    )


__all__ = ["KIND", "SPECS", "retraction_watch_source"]
