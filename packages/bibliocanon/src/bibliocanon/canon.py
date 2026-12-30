"""One entry point for every entity kind: :class:`Canon`.

``Canon`` turns identifiers, written the way people paste them, into fused
entities, one method per kind::

    async with Canon(store="canon.sqlite") as canon:
        work = await canon.work(
            "https://doi.org/10.1038/nature12373"
        )
        person = await canon.person("0000-0002-1825-0097")
        report = canon.discrepancies([work, person])

The plural methods (``works``, ``persons``, ...) take many identifiers and
return one :class:`~bibliocanon.resolver.Resolution` each, with the sources
that answered and the ones that failed.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path
from types import TracebackType
from typing import Self, TypeVar

from bibliofabric import BaseApiClient
from bibliofabric.crossref import CrossrefClient
from bibliofabric.doi import DoiClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.ror import RorClient

from .affiliations import AffiliationSuggestion, suggest_affiliation_rors
from .discrepancies import Discrepancy, discrepancies
from .fusion import fuse
from .harvest import harvest
from .model import Canonical, EntityKind, Pid
from .organization import Organization
from .person import Person
from .project import Project, award_pid
from .record import KINDS, AnyEntity, SourceRecord
from .references import CheckedReference, check_work_references
from .resolver import Ask, ClientLike, Resolution, Resolver
from .rules import FusionPolicy
from .store import Store
from .venue import Venue
from .work import Work

_Entity = TypeVar("_Entity", bound=Canonical)

_HOSTS: dict[str, str] = {
    "doi.org": "doi",
    "dx.doi.org": "doi",
    "orcid.org": "orcid",
    "ror.org": "ror",
    "openalex.org": "openalex",
    "api.openalex.org": "openalex",
    "www.wikidata.org": "wikidata",
    "wikidata.org": "wikidata",
    "arxiv.org": "arxiv",
    "isni.org": "isni",
    "viaf.org": "viaf",
    "d-nb.info": "gnd",
    "portal.issn.org": "issn",
    "pubmed.ncbi.nlm.nih.gov": "pmid",
    "raid.org": "raid",
    "raid.org.au": "raid",
}
_ARXIV = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")
_URL = re.compile(r"^https?://(?:www\.)?([^/]+)/(.+)$", re.IGNORECASE)
_PREFIXED = re.compile(r"^([a-z][a-z0-9_-]*):(?!//)(.+)$", re.IGNORECASE)
_OPENALEX = re.compile(r"^[WAISFPT]\d{4,}$", re.IGNORECASE)

_GUESS: dict[EntityKind, tuple[str, ...]] = {
    EntityKind.WORK: ("doi", "pmcid", "arxiv", "wikidata", "openalex"),
    EntityKind.PERSON: ("orcid", "isni", "wikidata", "openalex"),
    EntityKind.ORGANIZATION: ("ror", "doi", "wikidata", "openalex"),
    EntityKind.VENUE: ("issn", "wikidata", "openalex"),
    EntityKind.PROJECT: ("doi", "openalex"),
}
"""Schemes tried in order for an identifier written without scheme or URL."""


def pid_for(kind: EntityKind, raw: str | Pid) -> Pid:
    """Read one identifier of an entity of ``kind``.

    Accepts a :class:`Pid`, a resolver URL (``https://orcid.org/...``), a
    ``scheme:value`` string (``ror:05xg72x27``, ``award:EC/101057699``), or
    a bare value whose shape names its scheme (a DOI, an ORCID iD, an ISSN,
    an OpenAlex id). A bare project code needs its funder:
    ``award:<FUNDER>/<CODE>``.

    Raises:
        ValueError: the identifier is malformed or its scheme is unclear.
    """
    if isinstance(raw, Pid):
        return raw
    text = raw.strip()
    if url := _URL.match(text):
        scheme = _HOSTS.get(url.group(1).lower())
        if scheme is not None and (pid := Pid.of(scheme, text)) is not None:
            return pid
        msg = f"cannot read {raw!r}: unknown host or malformed value"
        raise ValueError(msg)
    if (prefixed := _PREFIXED.match(text)) and not text.lower().startswith("10."):
        scheme, value = prefixed.group(1).lower(), prefixed.group(2)
        if scheme == "award" and kind is EntityKind.PROJECT:
            funder, _, code = value.partition("/")
            # ror:/fundref: keys must keep the case funder_code writes.
            if funder.lower().startswith(("ror:", "fundref:")):
                funder = funder.lower()
            elif funder:
                funder = funder.upper()
            pid = award_pid(funder or None, code or None)
        else:
            pid = Pid.of(scheme, value)
        if pid is not None:
            return pid
        msg = f"cannot read {raw!r} as a {scheme} identifier"
        raise ValueError(msg)
    for scheme in _GUESS[kind]:
        if scheme == "openalex":
            if _OPENALEX.match(text):
                return Pid(scheme="openalex", value=text.upper())
            continue
        if scheme == "arxiv" and not _ARXIV.match(text):
            continue
        pid = Pid.of(scheme, text)
        if pid is not None:
            return pid
    msg = f"cannot tell the scheme of {raw!r}; write it as scheme:value"
    raise ValueError(msg)


class Canon:
    """Resolve identifiers of any entity kind into fused canonical entities.

    Args:
        store: A :class:`~bibliocanon.store.Store` or a path to one. Every
            HTTP body and every source record goes in, so that
            :meth:`Store.fuse` can rebuild the entities offline.
        policy: Source orders that decide which source a field comes from.
        sources: Source names to ask, per kind; a kind missing here asks
            its default sources (see :data:`bibliocanon.sources.SOURCES`).
        timeout: Seconds one HTTP request may take; one slow request fails
            its own identifiers, never a whole source.
        rounds: Expansion rounds: after the first answers, sources are asked
            again for identifiers that other sources added to the entity.
        on_ask: Called with each finished :class:`~bibliocanon.resolver.Ask`.
        max_age: With a store, reuse a source's stored answer for an
            identifier while it is younger than this; ``None`` always fetches.
        clients: Source name to a ready client or a zero-arg client factory,
            for a per-user API key, a response listener, or one shared paced
            client. This object never closes an injected client; factories
            and the default ``spec.client()`` are built and closed per ask.
    """

    def __init__(
        self,
        *,
        store: Store | str | Path | None = None,
        policy: FusionPolicy | None = None,
        sources: Mapping[EntityKind, Sequence[str]] | None = None,
        timeout: float = 120.0,
        rounds: int = 2,
        on_ask: Callable[[Ask], None] | None = None,
        max_age: timedelta | None = None,
        clients: Mapping[str, ClientLike] | None = None,
    ) -> None:
        self._owns_store = isinstance(store, str | Path)
        self.store = Store(store) if isinstance(store, str | Path) else store
        self.policy = policy or FusionPolicy()
        self._sources = dict(sources or {})
        self._timeout = timeout
        self._rounds = rounds
        self._on_ask = on_ask
        self._max_age = max_age
        self._clients = clients

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the store when this object opened it from a path."""
        if self._owns_store and self.store is not None:
            self.store.close()

    def resolver(self, kind: EntityKind) -> Resolver:
        """Return the :class:`Resolver` this object uses for ``kind``."""
        return Resolver(
            kind,
            sources=self._sources.get(kind),
            store=self.store,
            policy=self.policy,
            timeout=self._timeout,
            rounds=self._rounds,
            on_ask=self._on_ask,
            max_age=self._max_age,
            clients=self._clients,
        )

    async def resolve(
        self, kind: EntityKind, ids: Iterable[str | Pid]
    ) -> list[Resolution]:
        """Resolve many identifiers of ``kind``; one result per distinct identifier."""
        pids = [pid_for(kind, raw) for raw in ids]
        return await self.resolver(kind).resolve(pids)

    async def _one(
        self, kind: EntityKind, entity: type[_Entity], raw: str | Pid
    ) -> _Entity | None:
        [result] = await self.resolve(kind, [raw])
        found = result.entity
        return found if isinstance(found, entity) else None

    async def works(self, ids: Iterable[str | Pid]) -> list[Resolution]:
        """Resolve works by DOI, PMID, PMCID, arXiv id, or OpenAlex id."""
        return await self.resolve(EntityKind.WORK, ids)

    async def persons(self, ids: Iterable[str | Pid]) -> list[Resolution]:
        """Resolve persons by ORCID iD, OpenAlex author id, or Wikidata item."""
        return await self.resolve(EntityKind.PERSON, ids)

    async def organizations(self, ids: Iterable[str | Pid]) -> list[Resolution]:
        """Resolve organizations and funders by ROR id, Funder Registry DOI, or Wikidata item."""
        return await self.resolve(EntityKind.ORGANIZATION, ids)

    async def venues(self, ids: Iterable[str | Pid]) -> list[Resolution]:
        """Resolve journals and other venues by ISSN, ISSN-L, or OpenAlex source id."""
        return await self.resolve(EntityKind.VENUE, ids)

    async def projects(self, ids: Iterable[str | Pid]) -> list[Resolution]:
        """Resolve grants by ``award:<FUNDER>/<CODE>``, grant DOI, or RAiD."""
        return await self.resolve(EntityKind.PROJECT, ids)

    async def work(self, raw: str | Pid) -> Work | None:
        """Resolve one work; ``None`` when no source knows it."""
        return await self._one(EntityKind.WORK, Work, raw)

    async def person(self, raw: str | Pid) -> Person | None:
        """Resolve one person; ``None`` when no source knows them."""
        return await self._one(EntityKind.PERSON, Person, raw)

    async def organization(self, raw: str | Pid) -> Organization | None:
        """Resolve one organization or funder; ``None`` when no source knows it."""
        return await self._one(EntityKind.ORGANIZATION, Organization, raw)

    async def venue(self, raw: str | Pid) -> Venue | None:
        """Resolve one venue; ``None`` when no source knows it."""
        return await self._one(EntityKind.VENUE, Venue, raw)

    async def project(self, raw: str | Pid) -> Project | None:
        """Resolve one project; ``None`` when no source knows it."""
        return await self._one(EntityKind.PROJECT, Project, raw)

    async def enrich(self, records: Iterable[SourceRecord]) -> list[AnyEntity]:
        """Fuse records you already hold with what the sources say about them.

        Records of several kinds are enriched kind by kind.
        """
        by_kind: dict[EntityKind, list[SourceRecord]] = {}
        for record in records:
            by_kind.setdefault(record.kind, []).append(record)
        entities: list[AnyEntity] = []
        for kind in KINDS:
            if kind in by_kind:
                entities += await self.resolver(kind).enrich(by_kind[kind])
        return entities

    async def harvest(
        self,
        endpoint: str,
        *,
        metadata_prefix: str = "oai_dc",
        set_spec: str | None = None,
        from_date: str | None = None,
        until: str | None = None,
        limit: int | None = None,
        enrich: bool = True,
    ) -> list[AnyEntity]:
        """Harvest an OAI-PMH repository and fuse its records into entities.

        The result holds the repository itself as a :class:`Venue` and one
        :class:`Work` per harvested record. With ``enrich``, the other work
        sources are asked about the records' identifiers, so a repository
        record with a DOI joins its work; without it, only the harvested
        records are fused. ``limit`` caps the number of harvested records.
        The harvest client comes from the ``oai`` entry of the
        :attr:`clients` mapping, so it takes the same injected client or
        factory as every source; without one it is built from the
        ``OAI_`` settings.
        """
        records = await harvest(
            endpoint,
            metadata_prefix=metadata_prefix,
            set_spec=set_spec,
            from_date=from_date,
            until=until,
            limit=limit,
            store=self.store,
            client=(self._clients or {}).get("oai"),
        )
        if enrich:
            return await self.enrich(records)

        def _store_and_fuse() -> list[AnyEntity]:
            if self.store is not None:
                self.store.add_records(records)
            return fuse(records, self.policy)

        return await asyncio.to_thread(_store_and_fuse)

    @staticmethod
    def discrepancies(
        items: Iterable[Canonical | Resolution | None],
        *,
        include_minor: bool = False,
        fields: Iterable[str] | None = None,
        sources: Iterable[str] | None = None,
    ) -> list[Discrepancy]:
        """List where the sources of ``items`` disagree; see :func:`bibliocanon.discrepancies.discrepancies`."""
        entities: list[Canonical] = []
        for item in items:
            entity = item.entity if isinstance(item, Resolution) else item
            if entity is not None:
                entities.append(entity)
        return discrepancies(
            entities, include_minor=include_minor, fields=fields, sources=sources
        )

    async def suggest_affiliation_rors(
        self,
        entities: Iterable[Canonical],
        *,
        concurrency: int = 4,
    ) -> list[AffiliationSuggestion]:
        """Suggest ROR ids for unlinked affiliations in ``entities``."""
        raw = (self._clients or {}).get("ror")
        if raw is None:
            return await suggest_affiliation_rors(entities, concurrency=concurrency)
        if isinstance(raw, BaseApiClient):
            if not isinstance(raw, RorClient):
                msg = (
                    f"clients['ror'] must be a RorClient or factory, "
                    f"got {type(raw).__name__}"
                )
                raise TypeError(msg)
            return await suggest_affiliation_rors(
                entities, client=raw, concurrency=concurrency
            )
        async with raw() as built:
            if not isinstance(built, RorClient):
                msg = (
                    f"clients['ror'] factory must return RorClient, "
                    f"got {type(built).__name__}"
                )
                raise TypeError(msg)
            return await suggest_affiliation_rors(
                entities, client=built, concurrency=concurrency
            )

    async def check_references(
        self,
        work: Work,
        *,
        concurrency: int = 4,
    ) -> list[CheckedReference]:
        """Verify ``work.references`` using Crossref, OpenAlex, and doi.org."""
        clients = self._clients or {}
        async with AsyncExitStack() as stack:

            async def _get(
                name: str, expected: type[CrossrefClient | OpenAlexClient | DoiClient]
            ) -> BaseApiClient | None:
                raw = clients.get(name)
                if raw is None:
                    return None
                if isinstance(raw, BaseApiClient):
                    if not isinstance(raw, expected):
                        msg = (
                            f"clients[{name!r}] must be {expected.__name__} "
                            f"or a factory, got {type(raw).__name__}"
                        )
                        raise TypeError(msg)
                    return raw
                built = await stack.enter_async_context(raw())
                if not isinstance(built, expected):
                    msg = (
                        f"clients[{name!r}] factory must return "
                        f"{expected.__name__}, got {type(built).__name__}"
                    )
                    raise TypeError(msg)
                return built

            crossref = await _get("crossref", CrossrefClient)
            openalex = await _get("openalex", OpenAlexClient)
            doi = await _get("doi.org", DoiClient)
            return await check_work_references(
                work,
                crossref=crossref if isinstance(crossref, CrossrefClient) else None,
                openalex=openalex if isinstance(openalex, OpenAlexClient) else None,
                doi=doi if isinstance(doi, DoiClient) else None,
                concurrency=concurrency,
            )


__all__ = ["Canon", "pid_for"]
