"""Run history: the list and deletes."""

from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request

from ..schemas import CacheSummary, RunSummary
from . import services

router = APIRouter(prefix="/api/runs", tags=["history"])

_MAX_OFFSET = 1_000_000


@router.get("")
def list_runs(
    app: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=_MAX_OFFSET),
    client: str | None = None,
) -> list[RunSummary]:
    """Runs newest first."""
    rows = services(app).cache.list_runs(client=client, limit=limit, offset=offset)
    summaries: list[RunSummary] = []
    for row in rows:
        hits = int(row["hits"] or 0)
        misses = int(row["misses"] or 0)
        summaries.append(
            RunSummary(
                id=row["id"],
                client=row["client"],
                resource=row["resource"],
                method=row["method"],
                args=json.loads(row["args"] or "{}"),
                status=row["status"],
                started_at=datetime.fromisoformat(row["started_at"]),
                duration_ms=int(row["duration_ms"] or 0),
                item_count=len(json.loads(row["item_keys"] or "[]")),
                cache=CacheSummary(
                    mode="cached" if misses == 0 else "partial" if hits else "fresh",
                    hits=hits,
                    misses=misses,
                ),
            )
        )
    return summaries


@router.delete("/{run_id}")
def delete_run(run_id: int, app: Request) -> None:
    """Remove one run; its HTTP evidence stays for other runs."""
    if not services(app).cache.delete_run(run_id):
        raise HTTPException(status_code=404, detail=f"unknown run {run_id}")
