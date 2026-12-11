"""Resolve identifiers into fused entities by asking every source concurrently.

The resolver asks in rounds. Round one asks each source for the requested
identifiers it can look up. Later rounds ask for the identifiers that the
first answers added to the same cluster, so an ORCID found on an OpenAlex
author record also brings that person's ISNI to Wikidata, and the ROR record
of a funder brings its Funder Registry DOI to Crossref.

A failing source degrades a result and never fails the call: in the lab
trial Europe PMC answered 53 of 74 requests with HTTP 503, and a revoked
Semantic Scholar key drew HTTP 403 on every request.
"""

from __future__ import annotations

import asyncio
import builtins
import logging
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel

from bibliofabric import APIError, BibliofabricError, NetworkError, RateLimitError
from bibliofabric.doi import DoiClient

from .fusion import fuse_cluster
from .identity import cluster
from .model import EntityKind, Pid
from .record import AnyEntity, SourceRecord
from .rules import FusionPolicy
from .sources import Fetched, SourceSpec, specs_for
from .store import Store

logger = logging.getLogger(__name__)

_SERVER_ERROR = 500


class SourceFailure(BaseModel):
    """Why one source gave no answer for one identifier."""

    source: str
    error_type: str
    message: str
    retryable: bool
    """Whether asking again later may succeed (rate limits, timeouts, server errors)."""

    @classmethod
    def of(cls, source: str, error: BaseException) -> SourceFailure:
        """Describe ``error`` raised while asking ``source``."""
        status = error.status_code if isinstance(error, BibliofabricError) else None
        retryable = isinstance(
            error, RateLimitError | NetworkError | builtins.TimeoutError
        ) or (
            isinstance(error, APIError)
            and status is not None
            and status >= _SERVER_ERROR
        )
        return cls(
            source=source,
            error_type=type(error).__name__,
            message=str(error)[:500],
            retryable=retryable,
        )


class Resolution(BaseModel):
    """The fused entity for one requested identifier, with what each source did."""

    query: Pid
    entity: AnyEntity | None
    """``None`` when no source had a record for the identifier."""
    sources_answered: list[str]
    """Sources that answered for this identifier, with a record or with "not found"."""
    failures: list[SourceFailure]


class _Capture:
    """Keeps the responses of one source's client, in the store when there is one."""

    def __init__(self, source: str, store: Store | None) -> None:
        self.source = source
        self.store = store
        self.bodies: list[tuple[int, str]] = []

    def __call__(self, response: httpx.Response) -> None:
        if self.store is None:
            return
        response_id = self.store.add_response(self.source, response)
        if response.is_success:
            self.bodies.append((response_id, response.text.lower()))

    def response_for(self, pid: Pid) -> int | None:
        """Return the id of the first successful response whose body mentions ``pid``."""
        needle = pid.value.lower()
        return next((rid for rid, body in self.bodies if needle in body), None)


class Resolver:
    """Ask several sources for identifiers of one entity kind, cluster, and fuse.

    With a :class:`~bibliocanon.store.Store`, every HTTP body and every
    record is stored, and :meth:`Store.fuse` can rebuild the entities later
    without network access.
    """

    def __init__(
        self,
        kind: EntityKind,
        *,
        sources: Sequence[str] | None = None,
        store: Store | None = None,
        policy: FusionPolicy | None = None,
        timeout: float = 120.0,
        rounds: int = 2,
        route_by_agency: bool = True,
    ) -> None:
        self.kind = kind
        self._specs = specs_for(kind, sources)
        self._store = store
        self._policy = policy or FusionPolicy()
        self._timeout = timeout
        self._rounds = rounds
        self._route_by_agency = route_by_agency

    async def _agencies(self, pids: list[Pid]) -> dict[Pid, str]:
        dois = [pid for pid in pids if pid.scheme == "doi"]
        if (
            not dois
            or not self._route_by_agency
            or all(spec.agencies is None for spec in self._specs)
        ):
            return {}
        try:
            async with DoiClient() as client:
                answers = await asyncio.wait_for(
                    client.agencies([pid.value for pid in dois]), self._timeout
                )
        except Exception as error:  # noqa: BLE001
            logger.warning("DOI agency lookup failed, asking every source: %s", error)
            return {}
        agencies: dict[Pid, str] = {}
        for answer in answers:
            pid = Pid.of("doi", answer.doi)
            if pid is not None and answer.agency is not None:
                agencies[pid] = answer.agency.lower()
        return agencies

    def _wanted(
        self, spec: SourceSpec, pids: list[Pid], agencies: dict[Pid, str]
    ) -> list[Pid]:
        """Identifiers to ask ``spec`` for; a DOI of unknown agency goes to every source."""
        wanted = [pid for pid in pids if spec.wants(pid)]
        if spec.agencies is None:
            return wanted
        allowed = spec.agencies
        return [
            pid for pid in wanted if pid not in agencies or agencies[pid] in allowed
        ]

    async def _ask(self, spec: SourceSpec, pids: list[Pid]) -> tuple[Fetched, _Capture]:
        capture = _Capture(spec.name, self._store)
        if not pids:
            return Fetched(), capture
        try:
            async with spec.client() as client:
                client.add_response_listener(capture)
                fetched = await asyncio.wait_for(
                    spec.fetch(client, pids), self._timeout
                )
        except Exception as error:  # noqa: BLE001
            fetched = Fetched(errors=dict.fromkeys(pids, error))
        return fetched, capture

    async def _round(
        self,
        pids: list[Pid],
        asked: dict[str, set[Pid]],
        records: list[SourceRecord],
        failures: dict[Pid, list[SourceFailure]],
        answered: dict[Pid, list[str]],
    ) -> None:
        agencies = await self._agencies(pids)
        plan = {
            spec.name: [
                pid
                for pid in self._wanted(spec, pids, agencies)
                if pid not in asked[spec.name]
            ]
            for spec in self._specs
        }
        outcomes = await asyncio.gather(
            *(self._ask(spec, plan[spec.name]) for spec in self._specs)
        )
        fetched_at = datetime.now(UTC)
        seen = {record.key for record in records}
        for spec, (fetched, capture) in zip(self._specs, outcomes, strict=True):
            for pid in plan[spec.name]:
                asked[spec.name].add(pid)
                error = fetched.errors.get(pid)
                if error is not None:
                    failures.setdefault(pid, []).append(
                        SourceFailure.of(spec.name, error)
                    )
                    continue
                answered.setdefault(pid, []).append(spec.name)
                for model in fetched.found.get(pid, []):
                    record = self._adapt(
                        spec, model, fetched_at, capture.response_for(pid)
                    )
                    if isinstance(record, SourceFailure):
                        failures.setdefault(pid, []).append(record)
                    elif record.kind is self.kind and record.key not in seen:
                        seen.add(record.key)
                        records.append(record)

    async def _collect(
        self, requested: list[Pid], records: list[SourceRecord]
    ) -> tuple[dict[Pid, list[SourceFailure]], dict[Pid, list[str]]]:
        asked: dict[str, set[Pid]] = {spec.name: set() for spec in self._specs}
        failures: dict[Pid, list[SourceFailure]] = {}
        answered: dict[Pid, list[str]] = {}
        pending = requested
        for _ in range(self._rounds):
            if not pending:
                break
            await self._round(pending, asked, records, failures, answered)
            pending = self._expansion(records, requested, asked)
        if self._store is not None:
            self._store.add_records(records)
        return failures, answered

    async def enrich(self, records: Iterable[SourceRecord]) -> list[AnyEntity]:
        """Ask the sources for the identifiers of ``records`` and fuse everything.

        Use this for records you already hold, such as an OAI-PMH harvest:
        every record ends up in one fused entity, whether or not a source
        knew it.
        """
        held = [record for record in records if record.kind is self.kind]
        requested = list(
            dict.fromkeys(pid for record in held for pid in record.same_pids())
        )
        collected = list(held)
        await self._collect(requested, collected)
        return [fuse_cluster(group, self._policy) for group in cluster(collected)]

    async def resolve(self, ids: Iterable[Pid]) -> list[Resolution]:
        """Return one :class:`Resolution` per distinct requested identifier, in input order."""
        requested = list(dict.fromkeys(ids))
        records: list[SourceRecord] = []
        failures, answered = await self._collect(requested, records)
        entities: dict[Pid, AnyEntity] = {}
        for group in cluster(records):
            entity = fuse_cluster(group, self._policy)
            for pid in group.identifiers:
                entities.setdefault(pid, entity)
        results = []
        for pid in requested:
            entity = entities.get(pid)
            asked_pids = (
                [pid, *(p for p in entity.identifiers if p != pid)] if entity else [pid]
            )
            results.append(
                Resolution(
                    query=pid,
                    entity=entity,
                    sources_answered=list(
                        dict.fromkeys(
                            s for p in asked_pids for s in answered.get(p, [])
                        )
                    ),
                    failures=[f for p in asked_pids for f in failures.get(p, [])],
                )
            )
        return results

    def _expansion(
        self,
        records: list[SourceRecord],
        requested: list[Pid],
        asked: dict[str, set[Pid]],
    ) -> list[Pid]:
        """Identifiers in the requested clusters that some source can still look up."""
        wanted = set(requested)
        found: list[Pid] = []
        for group in cluster(records):
            if wanted & set(group.identifiers):
                found.extend(
                    pid
                    for pid in group.identifiers
                    if any(
                        spec.wants(pid) and pid not in asked[spec.name]
                        for spec in self._specs
                    )
                )
        return list(dict.fromkeys(found))

    @staticmethod
    def _adapt(
        spec: SourceSpec, model: Any, fetched_at: datetime, response_id: int | None
    ) -> SourceRecord | SourceFailure:
        try:
            return spec.to_record(model, fetched_at=fetched_at, response_id=response_id)
        except Exception as error:  # noqa: BLE001
            logger.exception("%s adapter failed", spec.name)
            return SourceFailure.of(spec.name, error)


__all__ = ["Resolution", "Resolver", "SourceFailure"]
