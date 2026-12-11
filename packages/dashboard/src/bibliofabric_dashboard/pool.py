"""One lazily built client per bibliofabric module, with HTTP capture.

Each client gets a response listener that records every exchange of the
run in flight; the runner marks the current run with a context variable, so
concurrent runs never capture each other's traffic. Building a client
imports its module and reads the environment, so both happen on first use,
not at startup.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from bibliofabric import BaseApiClient

from .registry import find_client_class

logger = logging.getLogger(__name__)

_REDACTED_FRAGMENTS = ("key", "token", "secret", "mailto", "email")


def redact_url(url: str) -> str:
    """Drop query parameters whose name looks like a credential."""
    parts = urlsplit(url)
    query = [
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if not any(fragment in name.lower() for fragment in _REDACTED_FRAGMENTS)
    ]
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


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
    """Collects the exchanges of one run."""

    pending: list[PendingExchange] = field(default_factory=list)

    def add(self, exchange: PendingExchange) -> None:
        self.pending.append(exchange)


_current_recorder: ContextVar[Recorder | None] = ContextVar(
    "bibliofabric_dashboard_recorder", default=None
)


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

    def __init__(self) -> None:
        self._clients: dict[str, BaseApiClient] = {}
        self._lock = threading.Lock()

    def get(self, module: str) -> BaseApiClient:
        """Return the client of ``module``, building it on first use."""
        with self._lock:
            existing = self._clients.get(module)
        if existing is not None:
            return existing
        _prefix, client_cls = find_client_class(module)
        builder = cast(Callable[[], BaseApiClient], client_cls)
        client = builder()
        client.add_response_listener(self._listener(module))
        with self._lock:
            return self._clients.setdefault(module, client)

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

    async def aclose(self, module: str | None = None) -> None:
        """Close one client or all of them; the next use rebuilds."""
        with self._lock:
            if module is None:
                targets = list(self._clients.items())
                self._clients.clear()
            else:
                targets = []
                client = self._clients.pop(module, None)
                if client is not None:
                    targets = [(module, client)]
        for _name, client in targets:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001 - closing must not break shutdown
                logger.exception("Failed to close client %s", _name)
