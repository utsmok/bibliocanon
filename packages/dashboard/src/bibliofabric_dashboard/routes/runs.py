"""``POST /api/runs`` and single-run reads: result, items, export."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from ..exports import build_export, export_filename, export_media_type
from ..runner import InvalidArgs, UnknownTarget
from ..schemas import (
    CacheSummary,
    HttpExchange,
    ItemsPage,
    RunError,
    RunItem,
    RunRequest,
    RunResult,
)
from . import services

router = APIRouter(prefix="/api/runs", tags=["runs"])

_EXPORT_FORMATS = ("json", "ndjson", "csv", "parquet", "pickle")


def _run_result(app: Any, run_id: int) -> RunResult:
    """One run from the cache store, with its items and HTTP evidence."""
    cache = services(app).cache
    row = services(app).cache.get_run(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id}")
    items = [
        RunItem.model_validate(item)
        for item in json.loads(row["inline_items"] or b"[]")
    ]
    http: list[HttpExchange] = []
    for stored_id in json.loads(row["http_ids"] or "[]"):
        exchange = cache.get_http_meta(int(stored_id))
        if exchange is not None:
            http.append(
                HttpExchange(
                    id=int(stored_id),
                    body_url=f"/api/http/{stored_id}",
                    method=exchange["method"],
                    url=exchange["url"],
                    status=exchange["status"],
                    content_type=exchange["content_type"],
                    size=exchange["size"],
                    duration_ms=exchange["duration_ms"],
                    fetched_at=datetime.fromisoformat(exchange["fetched_at"]),
                    reused=datetime.fromisoformat(exchange["fetched_at"])
                    < datetime.fromisoformat(row["started_at"]),
                )
            )
    hits = int(row["hits"] or 0)
    misses = int(row["misses"] or 0)
    mode = "cached" if misses == 0 else ("partial" if hits else "fresh")
    return RunResult.model_validate(
        {
            "id": row["id"],
            "client": row["client"],
            "resource": row["resource"],
            "method": row["method"],
            "args": json.loads(row["args"] or "{}"),
            "status": row["status"],
            "started_at": row["started_at"],
            "duration_ms": row["duration_ms"],
            "item_count": len(items),
            "cache": CacheSummary(mode=mode, hits=hits, misses=misses),
            "error": RunError.model_validate(json.loads(row["error"]))
            if row["error"]
            else None,
            "shape": row["shape"],
            "model": row["model"],
            "total": row["total"],
            "next_cursor": row["next_cursor"],
            "scalar": json.loads(row["scalar"]) if row["scalar"] else None,
            "items": items[:50],
            "http": http,
        }
    )


@router.post("")
async def post_run(request: RunRequest, app: Request) -> RunResult:
    """Call one client method; cached data is reused per the cache settings."""
    try:
        return await services(app).runner.run(request)
    except UnknownTarget as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InvalidArgs as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{run_id}")
def get_run(run_id: int, app: Request) -> RunResult:
    """One run with its first items."""
    return _run_result(app, run_id)


@router.get("/{run_id}/items")
def get_items(
    run_id: int,
    app: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> ItemsPage:
    """A slice of the run's items."""
    row = services(app).cache.get_run(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id}")
    items = [
        RunItem.model_validate(item)
        for item in json.loads(row["inline_items"] or b"[]")
    ]
    return ItemsPage(
        offset=offset, total=len(items), items=items[offset : offset + limit]
    )


@router.get("/{run_id}/export")
def get_export(run_id: int, app: Request, format: str = "json") -> Response:
    """Download the run's items as json, ndjson, csv, parquet, or pickle."""
    if format not in _EXPORT_FORMATS:
        raise HTTPException(
            status_code=422,
            detail=f"format must be one of {', '.join(_EXPORT_FORMATS)}",
        )
    row = services(app).cache.get_run(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id}")
    items = [item["data"] for item in json.loads(row["inline_items"] or b"[]")]
    scalar_raw = row.get("scalar")
    scalar: Any = json.loads(scalar_raw) if scalar_raw else None
    try:
        body = build_export(format, items, scalar, row["model"])
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    filename = export_filename(
        run_id, row["client"], row["resource"], row["method"], format
    )
    return Response(
        content=body,
        media_type=export_media_type(format),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
