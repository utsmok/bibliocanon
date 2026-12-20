"""Resolve controlled-vocabulary topics to IRIs and labels via OLS (BC-71)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from contextlib import AsyncExitStack
from typing import Any

from bibliofabric.ols import OlsClient
from pydantic import BaseModel, ConfigDict

from .model import Topic

DEFAULT_OLS_ONTOLOGIES: dict[str, str] = {
    "mesh": "mesh",
    "chebi": "chebi",
    "go": "go",
    "hp": "hp",
    "doid": "doid",
    "ncbitaxon": "ncbitaxon",
    "efo": "efo",
    "uberon": "uberon",
    "edam": "edam",
}
"""Default mapping from ``Topic.scheme`` values to EBI OLS4 ontology names."""


class ResolvedTerm(BaseModel):
    """One ontology term matched in EBI OLS4 for a :class:`Topic`."""

    model_config = ConfigDict(frozen=True)

    topic_name: str
    scheme: str
    ontology: str
    iri: str | None = None
    label: str | None = None
    obo_id: str | None = None
    short_form: str | None = None


async def resolve_topics_ols(
    topics: Iterable[Topic],
    *,
    client: OlsClient | Callable[[], OlsClient] | Any | None = None,
    ontology_map: Mapping[str, str] | None = None,
    concurrency: int = 4,
) -> list[ResolvedTerm]:
    """Resolve matching :class:`Topic` entries to canonical OLS IRIs and labels.

    Deduplicates ``(ontology, query)`` pairs before querying OLS and never
    mutates input topics. An injected client instance is left open; a default
    or factory-created client is closed when this call returns.
    """
    if concurrency < 1:
        msg = f"concurrency must be at least 1, got {concurrency}"
        raise ValueError(msg)
    mapping = ontology_map if ontology_map is not None else DEFAULT_OLS_ONTOLOGIES

    requests: list[tuple[Topic, str, str]] = []
    sample_names: dict[tuple[str, str], str] = {}
    for topic in topics:
        scheme = (topic.scheme or "").strip().lower()
        ontology = mapping.get(scheme)
        if ontology is None:
            continue
        query = (topic.name or "").strip()
        if not query:
            continue
        requests.append((topic, ontology, query))
        sample_names.setdefault((ontology, query.casefold()), query)

    if not requests:
        return []

    gate = asyncio.Semaphore(concurrency)
    cache: dict[tuple[str, str], ResolvedTerm | None] = {}

    async with AsyncExitStack() as stack:
        if client is None:
            ols_client: Any = await stack.enter_async_context(OlsClient())
        elif callable(client):
            created: Any = client()
            ols_client = await stack.enter_async_context(created)
        else:
            ols_client = client

        async def lookup(ontology: str, key: str, sample_name: str) -> None:
            async with gate:
                terms = await ols_client.select(sample_name, ontology=ontology, rows=3)
            if not terms:
                cache[(ontology, key)] = None
                return
            exact = next(
                (
                    term
                    for term in terms
                    if (term.label or "").strip().casefold() == key
                ),
                terms[0],
            )
            cache[(ontology, key)] = ResolvedTerm(
                topic_name=sample_name,
                scheme=ontology,
                ontology=exact.ontology_name or ontology,
                iri=exact.iri,
                label=exact.label,
                obo_id=exact.obo_id,
                short_form=exact.short_form,
            )

        await asyncio.gather(
            *(
                lookup(ontology, key, sample_name)
                for (ontology, key), sample_name in sample_names.items()
            )
        )

    resolved: list[ResolvedTerm] = []
    for topic, ontology, query in requests:
        hit = cache.get((ontology, query.casefold()))
        if hit is not None:
            resolved.append(
                hit.model_copy(
                    update={
                        "topic_name": topic.name,
                        "scheme": topic.scheme or ontology,
                    }
                )
            )
    return resolved


__all__ = ["DEFAULT_OLS_ONTOLOGIES", "ResolvedTerm", "resolve_topics_ols"]
