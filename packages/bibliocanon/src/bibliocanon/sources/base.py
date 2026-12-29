"""The parts every source spec shares: the spec, fetch results, and fetch helpers."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from bibliofabric import BaseApiClient, NotFoundError, WithheldError

from ..model import EntityKind, Pid
from ..record import SourceRecord


@dataclass
class Fetched:
    """Models a source returned, keyed by the requested identifier, and per-identifier errors."""

    found: dict[Pid, list[Any]] = field(default_factory=dict)
    errors: dict[Pid, BaseException] = field(default_factory=dict)
    warnings: dict[Pid, list[Exception]] = field(default_factory=dict)
    """Non-fatal failures: the source answered, but part of its answer failed."""
    routed: dict[Pid, Pid] = field(default_factory=dict)
    """The identifier a source reached a requested pid through, as a PMCID
    it looked up for a DOI; the key is the requested pid."""


type Fetcher = Callable[[Any, list[Pid], float], Awaitable[Fetched]]
type Adapter = Callable[..., SourceRecord]


def scheme_of(pid: Pid) -> str:
    """The scheme a source looks a pid up by; Funder Registry DOIs are ``fundref``."""
    return "fundref" if pid.is_fundref else pid.scheme


@dataclass(frozen=True)
class SourceSpec:
    """One source the resolver can ask for one kind of entity."""

    name: str
    kind: EntityKind
    accepts: frozenset[str]
    """Schemes the source looks up (``fundref`` for Funder Registry DOIs)."""
    client: Callable[[], BaseApiClient]
    fetch: Fetcher
    adapt: Adapter
    agencies: frozenset[str] | None = None
    """Works only: registration agencies whose DOIs the source holds; ``None`` for every DOI."""
    default: bool = True
    """Whether the resolver asks this source when the caller names none."""

    def wants(self, pid: Pid) -> bool:
        """Whether the source can look ``pid`` up."""
        return scheme_of(pid) in self.accepts

    def to_record(
        self, model: Any, *, fetched_at: datetime, response_id: int | None = None
    ) -> SourceRecord:
        """Map one fetched model with the source's adapter."""
        return self.adapt(model, fetched_at=fetched_at, response_id=response_id)


async def _within(awaitable: Awaitable[Any], timeout: float | None) -> Any:
    """Await with ``timeout`` when given: one request's limit, never a whole ask's."""
    if timeout is None:
        return await awaitable
    return await asyncio.wait_for(awaitable, timeout)


async def batch(
    call: Callable[[list[str]], Awaitable[dict[str, Any]]],
    pids: list[Pid],
    key: Callable[[str], Pid | None],
    timeout: float | None = None,
) -> Fetched:
    """Fetch ``pids`` with one batched ``call`` of their values.

    ``key`` maps each key of the answer back to the requested pid. With
    ``timeout``, the request carries its own limit: a slow or failing
    request fails only the ids it carried.
    """
    result = Fetched()
    try:
        found = await _within(call([pid.value for pid in pids]), timeout)
    except Exception as error:  # noqa: BLE001
        result.errors = dict.fromkeys(pids, error)
        return result
    for raw, model in found.items():
        pid = key(raw)
        if pid is not None:
            result.found.setdefault(pid, []).append(model)
    return result


PER_PID_CONCURRENCY = 8
"""Requests one ``per_pid`` fetch may run at the same time."""


async def per_pid(
    call: Callable[[Pid], Awaitable[list[Any]]],
    pids: list[Pid],
    timeout: float | None = None,
) -> Fetched:
    """Fetch ``pids`` one request each, up to :data:`PER_PID_CONCURRENCY` at
    a time; "not found" is no answer, not an error, but a record the source
    withholds is. With ``timeout``, each request carries its own limit, so
    one slow request fails its pid only."""
    result = Fetched()
    gate = asyncio.Semaphore(PER_PID_CONCURRENCY)

    async def one(pid: Pid) -> None:
        async with gate:
            try:
                models = await _within(call(pid), timeout)
            except WithheldError as error:
                result.errors[pid] = error
                return
            except NotFoundError:
                return
            except Exception as error:  # noqa: BLE001
                result.errors[pid] = error
                return
        if models:
            result.found[pid] = models

    await asyncio.gather(*(one(pid) for pid in pids))
    return result


__all__ = [
    "Adapter",
    "Fetched",
    "Fetcher",
    "PER_PID_CONCURRENCY",
    "SourceSpec",
    "batch",
    "per_pid",
    "scheme_of",
]
