"""Resolve DOIs into fused works by asking every source concurrently.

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
from bibliofabric.ids import is_doi, normalize_doi

from .fusion import FusionPolicy, fuse_cluster
from .identity import cluster
from .model import Pid, SourceRecord, Work
from .sources import DEFAULT_SOURCES, Fetched, SourceSpec, spec_for
from .store import Store

logger = logging.getLogger(__name__)

_SERVER_ERROR = 500


class SourceFailure(BaseModel):
    """Why one source gave no answer for one DOI."""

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


class FusionResult(BaseModel):
    """The fused work for one requested DOI, with what each source did."""

    doi: str
    work: Work | None
    """``None`` when no source had a record for the DOI."""
    sources_answered: list[str]
    """Sources that answered for this DOI, with a record or with "not found"."""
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

    def response_for(self, doi: str) -> int | None:
        """Return the id of the first successful response whose body mentions ``doi``."""
        return next((rid for rid, body in self.bodies if doi in body), None)


class WorkResolver:
    """Ask several sources for DOIs, cluster the records, and fuse them.

    With a :class:`~bibliocanon.store.Store`, every HTTP body and every
    record is stored, and :meth:`Store.fuse` can rebuild the works later
    without network access.
    """

    def __init__(
        self,
        *,
        sources: Sequence[str] = DEFAULT_SOURCES,
        store: Store | None = None,
        policy: FusionPolicy | None = None,
        timeout: float = 120.0,
        route_by_agency: bool = True,
    ) -> None:
        self._specs = spec_for(sources)
        self._store = store
        self._policy = policy or FusionPolicy()
        self._timeout = timeout
        self._route_by_agency = route_by_agency

    async def _agencies(self, dois: list[str]) -> dict[str, str]:
        if not self._route_by_agency or all(
            spec.agencies is None for spec in self._specs
        ):
            return {}
        try:
            async with DoiClient() as client:
                answers = await asyncio.wait_for(client.agencies(dois), self._timeout)
        except Exception as error:  # noqa: BLE001
            logger.warning("DOI agency lookup failed, asking every source: %s", error)
            return {}
        return {
            normalize_doi(answer.doi): answer.agency.lower()
            for answer in answers
            if answer.agency is not None
        }

    def _wanted(
        self, spec: SourceSpec, dois: list[str], agencies: dict[str, str]
    ) -> list[str]:
        """DOIs to ask ``spec`` for; a DOI of unknown agency goes to every source."""
        if spec.agencies is None:
            return dois
        allowed = spec.agencies
        return [doi for doi in dois if doi not in agencies or agencies[doi] in allowed]

    async def _ask(self, spec: SourceSpec, dois: list[str]) -> tuple[Fetched, _Capture]:
        capture = _Capture(spec.name, self._store)
        if not dois:
            return Fetched(), capture
        try:
            async with spec.client() as client:
                client.add_response_listener(capture)
                fetched = await asyncio.wait_for(
                    spec.fetch(client, dois), self._timeout
                )
        except Exception as error:  # noqa: BLE001
            fetched = Fetched(errors=dict.fromkeys(dois, error))
        return fetched, capture

    async def resolve(self, dois: Iterable[str]) -> list[FusionResult]:
        """Return one :class:`FusionResult` per distinct input DOI, in input order.

        Inputs that are not DOIs get a result with an ``input`` failure.
        """
        requested = list(dict.fromkeys(normalize_doi(doi) for doi in dois))
        valid = [doi for doi in requested if is_doi(doi)]
        agencies = await self._agencies(valid)
        asked = {spec.name: self._wanted(spec, valid, agencies) for spec in self._specs}
        outcomes = await asyncio.gather(
            *(self._ask(spec, asked[spec.name]) for spec in self._specs)
        )
        fetched_at = datetime.now(UTC)
        records: list[SourceRecord] = []
        failures: dict[str, list[SourceFailure]] = {doi: [] for doi in requested}
        answered: dict[str, list[str]] = {doi: [] for doi in requested}
        for spec, (fetched, capture) in zip(self._specs, outcomes, strict=True):
            for doi in asked[spec.name]:
                error = fetched.errors.get(doi)
                if error is not None:
                    failures[doi].append(SourceFailure.of(spec.name, error))
                    continue
                answered[doi].append(spec.name)
                for model in fetched.found.get(doi, []):
                    record = self._adapt(
                        spec, model, fetched_at, capture.response_for(doi)
                    )
                    if isinstance(record, SourceFailure):
                        failures[doi].append(record)
                    else:
                        records.append(record)
        if self._store is not None:
            self._store.add_records(records)
        works: dict[Pid, Work] = {}
        for group in cluster(records):
            work = fuse_cluster(group, self._policy)
            for pid in group.identifiers:
                works.setdefault(pid, work)
        results = []
        for doi in requested:
            if not is_doi(doi):
                failure = SourceFailure(
                    source="input",
                    error_type="ValueError",
                    message="not a DOI",
                    retryable=False,
                )
                results.append(
                    FusionResult(
                        doi=doi, work=None, sources_answered=[], failures=[failure]
                    )
                )
                continue
            results.append(
                FusionResult(
                    doi=doi,
                    work=works.get(Pid(scheme="doi", value=doi)),
                    sources_answered=answered[doi],
                    failures=failures[doi],
                )
            )
        return results

    @staticmethod
    def _adapt(
        spec: SourceSpec, model: Any, fetched_at: datetime, response_id: int | None
    ) -> SourceRecord | SourceFailure:
        try:
            return spec.to_record(model, fetched_at=fetched_at, response_id=response_id)
        except Exception as error:  # noqa: BLE001
            logger.exception("%s adapter failed", spec.name)
            return SourceFailure.of(spec.name, error)


__all__ = ["FusionResult", "SourceFailure", "WorkResolver"]
