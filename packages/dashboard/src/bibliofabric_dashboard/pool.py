"""One lazily built client per bibliofabric module, with HTTP capture.

Each client gets a response listener that records every exchange of the
run in flight; the runner marks the current run with a context variable, so
concurrent runs never capture each other's traffic. Building a client
imports its module and reads the environment, so both happen on first use,
not at startup.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

import httpx
from bibliofabric.utils import sanitize_url

from .cache import DashboardHttpCache
from .registry import find_client_class

logger = logging.getLogger(__name__)


def redact_url(url: str) -> str:
    """Drop credentials from a URL: query parameters and userinfo.

    Uses bibliofabric's own redaction, so legitimate names such as VIAF's
    ``sortKey`` survive while ``api_key`` and friends are masked.
    """
    parts = urlsplit(sanitize_url(url))
    netloc = parts.netloc
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[1]
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@dataclass
class PendingExchange:
    """One response captured by a listener, not yet stored."""

    client: str
    method: str
    url: str
    status: int
    content_type: str | None
    body: bytes | None
    size: int
    duration_ms: int | None
    fetched_at: datetime


@dataclass
class Recorder:
    """Collects the exchanges and cache hits of one run."""

    pending: list[PendingExchange] = field(default_factory=list)
    cache_hits: list[tuple[str, str]] = field(default_factory=list)

    def add(self, exchange: PendingExchange) -> None:
        self.pending.append(exchange)

    def add_cache_hit(self, client: str, url: str) -> None:
        self.cache_hits.append((client, url))


_current_recorder: ContextVar[Recorder | None] = ContextVar(
    "bibliofabric_dashboard_recorder", default=None
)

_current_cache_hit_callback: ContextVar[Callable[[str, str], None] | None] = ContextVar(
    "bibliofabric_dashboard_cache_hit_cb", default=None
)


@asynccontextmanager
async def observe_cache_hits(callback: Callable[[str, str], None]):
    """Invoke ``callback(module, url)`` on every HTTP cache hit in this context."""
    token = _current_cache_hit_callback.set(callback)
    try:
        yield
    finally:
        _current_cache_hit_callback.reset(token)


class Capture:
    """Context manager that records the HTTP responses of one run."""

    def __init__(self) -> None:
        self.recorder = Recorder()
        self._token: Any = None

    def __enter__(self) -> Recorder:
        self._token = _current_recorder.set(self.recorder)
        return self.recorder

    def __exit__(self, *_exc_info: object) -> None:
        _current_recorder.reset(self._token)


class ClientPool:
    """Builds each client once, wires the capture listener, closes on demand."""

    def __init__(self, http_cache: DashboardHttpCache | None = None) -> None:
        self._http_cache = http_cache
        self._clients: dict[str, Any] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._busy: dict[str, int] = {}
        self._deferred: dict[str, Any] = {}
        self._lock = threading.Lock()

    async def get(self, module: str) -> Any:
        """Return the client of ``module``, building it once on first use.

        Concurrent first uses wait on a per-module lock instead of racing to
        build two clients; a plain class without ``add_response_listener``
        (such as ``openapc``, which rides the Zenodo client) is still usable,
        only without HTTP capture.
        """
        async with self._lock_for(module):
            with self._lock:
                if client := self._clients.get(module):
                    return client
            _prefix, client_cls = find_client_class(module)
            builder = cast(Callable[..., Any], client_cls)
            kwargs: dict[str, Any] = {}
            if self._http_cache is not None:
                try:
                    params = inspect.signature(client_cls.__init__).parameters
                except (TypeError, ValueError):
                    params = {}
                if "cache" in params:
                    kwargs["cache"] = self._http_cache
            client = builder(**kwargs)
            add_listener = getattr(client, "add_response_listener", None)
            if callable(add_listener):
                add_listener(self._listener(module))
            add_cache_hit = getattr(client, "add_cache_hit_listener", None)
            if callable(add_cache_hit):
                add_cache_hit(self._cache_hit_listener(module))
            with self._lock:
                self._clients[module] = client
                self._busy.setdefault(module, 0)
            return client

    def _lock_for(self, module: str) -> asyncio.Lock:
        with self._lock:
            lock = self._locks.get(module)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[module] = lock
            return lock

    @asynccontextmanager
    async def borrow(self, module: str):
        """The client of ``module`` for one run; an aclose waits for borrows."""
        client = await self.get(module)
        with self._lock:
            self._busy[module] = self._busy.get(module, 0) + 1
        try:
            yield client
        finally:
            with self._lock:
                self._busy[module] -= 1
                pending = self._deferred.pop(module, None)
            if pending is not None and self._busy[module] == 0:
                await self._close(module, pending)

    async def _close(self, module: str, client: Any) -> None:
        try:
            await client.aclose()
        except Exception:  # noqa: BLE001 - closing must not break shutdown
            logger.exception("Failed to close client %s", module)

    def _listener(self, module: str) -> Any:
        def record(response: httpx.Response) -> None:
            recorder = _current_recorder.get()
            if recorder is None:
                return
            try:
                request = response.request
                url = redact_url(str(request.url))
                method = request.method
            except RuntimeError:
                url = ""
                method = ""
            try:
                body: bytes | None = response.content
            except (RuntimeError, httpx.ResponseNotRead):
                body = None
            try:
                elapsed_ms = int(response.elapsed.total_seconds() * 1000)
            except RuntimeError:
                elapsed_ms = None
            recorder.add(
                PendingExchange(
                    client=module,
                    method=method,
                    url=url,
                    status=response.status_code,
                    content_type=response.headers.get("content-type"),
                    body=body,
                    size=len(body) if body is not None else 0,
                    duration_ms=elapsed_ms,
                    fetched_at=datetime.now(UTC),
                )
            )

        return record

    def _cache_hit_listener(self, module: str) -> Any:
        def record_hit(request: httpx.Request) -> None:
            url = redact_url(str(request.url))
            recorder = _current_recorder.get()
            if recorder is not None:
                recorder.add_cache_hit(module, url)
            callback = _current_cache_hit_callback.get()
            if callback is not None:
                callback(module, url)

        return record_hit

    async def aclose(self, module: str | None = None) -> None:
        """Close one client or all of them; the next use rebuilds.

        A client a run is still using closes when that run ends.
        """
        with self._lock:
            if module is None:
                targets = list(self._clients.items())
                self._clients.clear()
            else:
                targets = []
                client = self._clients.pop(module, None)
                if client is not None:
                    targets = [(module, client)]
        for name, client in targets:
            if self._busy.get(name, 0) > 0:
                self._deferred[name] = client
                continue
            await self._close(name, client)
