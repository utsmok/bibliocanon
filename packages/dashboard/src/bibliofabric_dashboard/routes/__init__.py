"""The ``/api`` routers and the shared services object they read from.

Each module exposes one ``router`` with an ``/api/...`` prefix; ``app.py``
collects them in ``API_ROUTERS``. The canon service appends its own routers
there and sets ``Services.canon_cache`` on the app state so
``routes/cache.py`` can include the canon buckets in the cache stats.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from fastapi import Request

from ..schemas import CacheBucket, CacheClear

if TYPE_CHECKING:
    from ..cache import Cache, DashboardHttpCache
    from ..pool import ClientPool
    from ..runner import Runner
    from ..settings import SettingsStore


class CanonCacheHooks(Protocol):
    """What the canon service offers the cache endpoints."""

    def buckets(self) -> list[CacheBucket]:
        """The canon buckets of the cache stats."""
        ...

    def clear(self, spec: CacheClear) -> int:
        """Remove stored canon data; return how many rows went away."""
        ...


@dataclass
class Services:
    """Everything the routers need; built by the app lifespan."""

    data_dir: Path
    settings_store: SettingsStore
    cache: Cache
    pool: ClientPool
    runner: Runner
    canon_cache: CanonCacheHooks | None = None
    http_cache: DashboardHttpCache | None = None


def services(request: Request) -> Services:
    """The services of the running app."""
    return request.app.state.services
