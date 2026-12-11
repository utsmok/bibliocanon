"""``/api/http``: the stored HTTP exchanges of client runs."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response

from ..schemas import HttpExchange
from . import services

router = APIRouter(prefix="/api/http", tags=["http"])


def _exchange(app: Request, exchange_id: int) -> dict:
    row = services(app).cache.get_http(exchange_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no stored exchange {exchange_id}")
    return row


@router.get("/{exchange_id}", response_class=Response)
def get_body(exchange_id: int, app: Request) -> Response:
    """The response body as the source sent it, with its content type."""
    row = _exchange(app, exchange_id)
    return Response(
        content=row["body"] or b"",
        media_type=row["content_type"] or "application/octet-stream",
    )


@router.get("/{exchange_id}/meta")
def get_meta(exchange_id: int, app: Request) -> HttpExchange:
    """Method, URL, status, size, and fetch time of one stored exchange."""
    row = services(app).cache.get_http_meta(exchange_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no stored exchange {exchange_id}")
    return HttpExchange(
        id=exchange_id,
        body_url=f"/api/http/{exchange_id}",
        method=row["method"],
        url=row["url"],
        status=row["status"],
        content_type=row["content_type"],
        size=row["size"],
        duration_ms=row["duration_ms"],
        fetched_at=datetime.fromisoformat(row["fetched_at"]),
    )
