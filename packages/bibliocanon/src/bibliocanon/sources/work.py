"""Work sources: each looks works up by DOI.

Europe PMC is not a default source: it holds biomedical literature only, and
it answers one DOI per request. Repository records come from OAI-PMH
harvests (:mod:`bibliocanon.harvest`), not from lookups.
"""

from __future__ import annotations

from typing import Any

from bibliofabric.crossref import CrossrefClient
from bibliofabric.datacite import DataCiteClient
from bibliofabric.europepmc import EuropePmcClient
from bibliofabric.ids import normalize_doi
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.opencitations import OpenCitationsClient

from ..adapters.work import (
    crossref,
    datacite,
    europepmc,
    openaire,
    openalex,
    opencitations,
)
from ..model import EntityKind, Pid
from .base import Fetched, SourceSpec, batch, per_pid

KIND = EntityKind.WORK
_DOI = frozenset({"doi"})


def _doi(raw: str) -> Pid | None:
    return Pid.of("doi", raw)


async def _fetch_openalex(client: OpenAlexClient, pids: list[Pid]) -> Fetched:
    return await batch(client.works.batch_get_by_doi, pids, _doi)


async def _fetch_crossref(client: CrossrefClient, pids: list[Pid]) -> Fetched:
    return await batch(client.works.batch_get_by_doi, pids, _doi)


async def _fetch_openaire(client: OpenAireClient, pids: list[Pid]) -> Fetched:
    return await batch(client.research_products.batch_get_by_doi, pids, _doi)


async def _fetch_datacite(client: DataCiteClient, pids: list[Pid]) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.dois.get(pid.value)]

    return await per_pid(one, pids)


async def _fetch_opencitations(client: OpenCitationsClient, pids: list[Pid]) -> Fetched:
    """The Meta row of each DOI, wrapped with its Index references and citations."""

    async def one(pid: Pid) -> list[Any]:
        rows = await client.meta.metadata(f"doi:{pid.value}")
        citations = await client.index.citations(f"doi:{pid.value}")
        references = await client.index.references(f"doi:{pid.value}")
        return [
            opencitations.OpenCitationsWork(
                meta=row, citations=citations, references=references
            )
            for row in rows
        ]

    return await per_pid(one, pids)


async def _fetch_europepmc(client: EuropePmcClient, pids: list[Pid]) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        page = await client.articles.search(
            query=f'DOI:"{pid.value}"', result_type="core"
        )
        return [
            article
            for article in page.results
            if article.doi is not None and normalize_doi(article.doi) == pid.value
        ]

    return await per_pid(one, pids)


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec(
        "openalex", KIND, _DOI, OpenAlexClient, _fetch_openalex, openalex.to_record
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
)

__all__ = ["KIND", "SPECS"]
