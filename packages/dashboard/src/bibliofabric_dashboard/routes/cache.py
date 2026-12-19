"""Cache stats and clearing."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from ..schemas import CacheClear, CacheStats, Cleared
from . import services

router = APIRouter(prefix="/api/cache", tags=["cache"])


@router.get("")
async def get_cache(app: Request) -> CacheStats:
    """Everything the cache holds: client buckets plus the canon buckets."""
    svc = services(app)

    def _read() -> CacheStats:
        stats = svc.cache.stats()
        hooks = svc.canon_cache
        if hooks is not None:
            canon_buckets = hooks.buckets()
            stats.buckets.extend(canon_buckets)
            stats.buckets.sort(key=lambda bucket: (bucket.name, bucket.resource or ""))
            stats.total_bytes += sum(bucket.bytes for bucket in canon_buckets)
        return stats

    return await asyncio.to_thread(_read)


@router.post("/clear")
async def clear_cache(spec: CacheClear, app: Request) -> Cleared:
    """Delete cached data; empty fields match everything."""
    svc = services(app)

    def _clear() -> int:
        removed = 0
        hooks = svc.canon_cache
        if spec.scope in ("canon", "all") and hooks is not None:
            removed += hooks.clear(spec)
        if spec.scope in ("client", "all"):
            cache = svc.cache
            if (
                spec.scope == "client"
                or spec.name is not None
                or spec.resource is not None
            ):
                removed += cache.clear_client(
                    name=spec.name,
                    resource=spec.resource,
                    older_than_hours=spec.older_than_hours,
                )
            elif spec.older_than_hours is not None:
                removed += cache.clear_client(older_than_hours=spec.older_than_hours)
            else:
                removed += cache.clear_client()
            if (
                svc.http_cache is not None
                and spec.name is None
                and spec.resource is None
            ):
                removed += svc.http_cache.clear(older_than_hours=spec.older_than_hours)
        return removed

    return Cleared(removed=await asyncio.to_thread(_clear))
