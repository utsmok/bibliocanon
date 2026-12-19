"""Suggest ROR identifiers for unlinked affiliation strings."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from contextlib import AsyncExitStack

from bibliofabric.ror import RorClient
from pydantic import BaseModel, ConfigDict

from .model import Canonical, OrgRef, Pid
from .person import Person
from .project import Project
from .work import Work


class AffiliationSuggestion(BaseModel):
    """One chosen ROR affiliation match for an unlinked organization reference."""

    model_config = ConfigDict(frozen=True)

    affiliation: str
    ror: str
    name: str | None = None
    score: float | None = None
    matching_type: str | None = None
    source: str = "ror"
    method: str = "single_search"
    chosen: bool = True
    entity_id: str | None = None
    author_index: int | None = None


def _iter_org_refs(entity: Canonical) -> Iterable[tuple[str, int | None, OrgRef]]:
    if isinstance(entity, Work):
        for index, person in enumerate(entity.authors or ()):
            for org in person.affiliations:
                yield entity.canonical_id, index, org
    elif isinstance(entity, Person):
        for affiliation in entity.affiliations or ():
            yield entity.canonical_id, None, affiliation.org
    elif isinstance(entity, Project):
        for org in entity.participants or ():
            yield entity.canonical_id, None, org
        for index, person in enumerate(entity.investigators or ()):
            for org in person.affiliations:
                yield entity.canonical_id, index, org


async def suggest_affiliation_rors(
    entities: Iterable[Canonical],
    *,
    client: RorClient | Callable[[], RorClient] | None = None,
    concurrency: int = 4,
) -> list[AffiliationSuggestion]:
    """Query ROR affiliation matching for unlinked organization references.

    Skips entries that already carry a ROR id or have a blank name, deduplicates
    normalized affiliation strings before querying ROR, and never mutates the
    input entities. An injected :class:`RorClient` instance is left open; a
    default client or factory-built client is closed when this call finishes.
    """
    if concurrency < 1:
        msg = f"concurrency must be at least 1, got {concurrency}"
        raise ValueError(msg)

    occurrences: list[tuple[str, int | None, str, str]] = []
    queries: dict[str, str] = {}
    for entity in entities:
        for entity_id, author_index, org in _iter_org_refs(entity):
            if org.ror is not None or not org.name or not org.name.strip():
                continue
            cleaned = org.name.strip()
            query = " ".join(cleaned.split())
            key = query.casefold()
            queries.setdefault(key, query)
            occurrences.append((entity_id, author_index, cleaned, key))

    if not occurrences:
        return []

    gate = asyncio.Semaphore(concurrency)
    matches_by_key: dict[
        str, list[tuple[str, str | None, float | None, str | None]]
    ] = {}

    async with AsyncExitStack() as stack:
        if client is None:
            ror_client = await stack.enter_async_context(RorClient())
        elif isinstance(client, RorClient):
            ror_client = client
        else:
            ror_client = await stack.enter_async_context(client())

        async def lookup(key: str, affiliation: str) -> None:
            async with gate:
                candidates = await ror_client.organizations.match_affiliation(
                    affiliation
                )
            chosen_matches: list[tuple[str, str | None, float | None, str | None]] = []
            for match in candidates:
                if match.chosen is not True or match.organization is None:
                    continue
                pid = Pid.of("ror", match.organization.id)
                if pid is None:
                    continue
                chosen_matches.append(
                    (
                        pid.value,
                        match.organization.display_name,
                        match.score,
                        match.matching_type,
                    )
                )
            matches_by_key[key] = chosen_matches

        await asyncio.gather(*(lookup(key, text) for key, text in queries.items()))

    suggestions: list[AffiliationSuggestion] = []
    for entity_id, author_index, affiliation, key in occurrences:
        for ror, name, score, matching_type in matches_by_key.get(key, ()):
            suggestions.append(
                AffiliationSuggestion(
                    affiliation=affiliation,
                    ror=ror,
                    name=name,
                    score=score,
                    matching_type=matching_type,
                    entity_id=entity_id,
                    author_index=author_index,
                )
            )
    return suggestions


__all__ = ["AffiliationSuggestion", "suggest_affiliation_rors"]
