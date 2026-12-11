"""Cache stats and clearing."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..schemas import CacheClear, CacheStats, Cleared
from . import services

router = APIRouter(prefix="/api/cache", tags=["cache"])


@router.get("")
async def get_cache(app: Request) -> CacheStats:
    """Everything the cache holds: client buckets plus the canon buckets."""
    stats = services(app).cache.stats()
    hooks = services(app).canon_cache
    if hooks is not None:
        canon_buckets = hooks.buckets()
        stats.buckets.extend(canon_buckets)
        stats.buckets.sort(key=lambda bucket: (bucket.name, bucket.resource or ""))
        stats.total_bytes += sum(bucket.bytes for bucket in canon_buckets)
    return stats


@router.post("/clear")
async def clear_cache(spec: CacheClear, app: Request) -> Cleared:
    """Delete cached data; empty fields match everything."""
    removed = 0
    hooks = services(app).canon_cache
    if spec.scope in ("canon", "all") and hooks is not None:
        removed += hooks.clear(spec)
    if spec.scope in ("client", "all"):
        cache = services(app).cache
        if spec.scope == "client" or spec.name is not None or spec.resource is not None:
            removed += cache.clear_client(
                name=spec.name,
                resource=spec.resource,
                older_than_hours=spec.older_than_hours,
            )
        elif spec.older_than_hours is not None:
            removed += cache.clear_client(older_than_hours=spec.older_than_hours)
        else:
            removed += cache.clear_client()
    return Cleared(removed=removed)
