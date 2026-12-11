"""How the resolver asks each source for works by DOI.

A :class:`SourceSpec` names a source, builds its bibliofabric client, fetches
models for a list of DOIs, and maps one model to a
:class:`~bibliocanon.model.SourceRecord` with the source's adapter.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from bibliofabric import BaseApiClient, NotFoundError
from bibliofabric.crossref import CrossrefClient
from bibliofabric.datacite import DataCiteClient
from bibliofabric.europepmc import EuropePmcClient
from bibliofabric.ids import normalize_doi
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.opencitations import OpenCitationsClient

from .adapters import crossref, datacite, europepmc, openaire, openalex, opencitations
from .model import SourceRecord


@dataclass
class Fetched:
    """Models a source returned, keyed by the requested DOI, and per-DOI errors."""

    found: dict[str, list[Any]] = field(default_factory=dict)
    errors: dict[str, BaseException] = field(default_factory=dict)


type Fetcher = Callable[[Any, list[str]], Awaitable[Fetched]]
type Adapter = Callable[..., SourceRecord]


@dataclass(frozen=True)
class SourceSpec:
    """One source the resolver can ask."""

    name: str
    client: Callable[[], BaseApiClient]
    fetch: Fetcher
    adapt: Adapter
    agencies: frozenset[str] | None = None
    """Registration agencies whose DOIs this source holds; ``None`` for every DOI."""

    def to_record(
        self, model: Any, *, fetched_at: datetime, response_id: int | None = None
    ) -> SourceRecord:
        """Map one fetched model with the source's adapter."""
        return self.adapt(model, fetched_at=fetched_at, response_id=response_id)


async def _batch(
    call: Callable[[list[str]], Awaitable[dict[str, Any]]], dois: list[str]
) -> Fetched:
    result = Fetched()
    try:
        found = await call(dois)
    except Exception as error:  # noqa: BLE001
        result.errors = dict.fromkeys(dois, error)
        return result
    result.found = {normalize_doi(doi): [model] for doi, model in found.items()}
    return result


async def _per_doi(
    call: Callable[[str], Awaitable[list[Any]]], dois: list[str]
) -> Fetched:
    result = Fetched()

    async def one(doi: str) -> None:
        try:
            models = await call(doi)
        except NotFoundError:
            return
        except Exception as error:  # noqa: BLE001
            result.errors[doi] = error
            return
        if models:
            result.found[doi] = models

    await asyncio.gather(*(one(doi) for doi in dois))
    return result


async def _fetch_openalex(client: OpenAlexClient, dois: list[str]) -> Fetched:
    return await _batch(client.works.batch_get_by_doi, dois)


async def _fetch_crossref(client: CrossrefClient, dois: list[str]) -> Fetched:
    return await _batch(client.works.batch_get_by_doi, dois)


async def _fetch_openaire(client: OpenAireClient, dois: list[str]) -> Fetched:
    return await _batch(client.research_products.batch_get_by_doi, dois)


async def _fetch_datacite(client: DataCiteClient, dois: list[str]) -> Fetched:
    async def one(doi: str) -> list[Any]:
        return [await client.dois.get(doi)]

    return await _per_doi(one, dois)


async def _fetch_opencitations(client: OpenCitationsClient, dois: list[str]) -> Fetched:
    async def one(doi: str) -> list[Any]:
        return list(await client.meta.metadata(f"doi:{doi}"))

    return await _per_doi(one, dois)


async def _fetch_europepmc(client: EuropePmcClient, dois: list[str]) -> Fetched:
    async def one(doi: str) -> list[Any]:
        page = await client.articles.search(query=f'DOI:"{doi}"', result_type="core")
        return [
            article
            for article in page.results
            if article.doi is not None and normalize_doi(article.doi) == doi
        ]

    return await _per_doi(one, dois)


SOURCES: dict[str, SourceSpec] = {
    spec.name: spec
    for spec in (
        SourceSpec("openalex", OpenAlexClient, _fetch_openalex, openalex.to_record),
        SourceSpec(
            "crossref",
            CrossrefClient,
            _fetch_crossref,
            crossref.to_record,
            agencies=frozenset({"crossref"}),
        ),
        SourceSpec(
            "datacite",
            DataCiteClient,
            _fetch_datacite,
            datacite.to_record,
            agencies=frozenset({"datacite"}),
        ),
        SourceSpec("openaire", OpenAireClient, _fetch_openaire, openaire.to_record),
        SourceSpec(
            "opencitations",
            OpenCitationsClient,
            _fetch_opencitations,
            opencitations.to_record,
        ),
        SourceSpec("europepmc", EuropePmcClient, _fetch_europepmc, europepmc.to_record),
    )
}
"""Every source the resolver knows, by name."""

DEFAULT_SOURCES: tuple[str, ...] = (
    "openalex",
    "crossref",
    "datacite",
    "openaire",
    "opencitations",
)
"""Sources asked when the caller names none.

Europe PMC is left out: it holds biomedical literature only, and it answers
one DOI per request.
"""


def spec_for(names: Sequence[str]) -> list[SourceSpec]:
    """Return the specs for ``names``.

    Raises:
        KeyError: a name is not in :data:`SOURCES`.
    """
    return [SOURCES[name] for name in names]


__all__ = ["DEFAULT_SOURCES", "SOURCES", "Fetched", "SourceSpec", "spec_for"]
