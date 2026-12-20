"""OpenAlex surface routes: rate-limit budget, OQL/OQO queries, and PDF links (BC-75)."""

from __future__ import annotations

import json
from typing import Any, Literal

from bibliofabric.openalex.filters import WorksFilters
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from . import services

router = APIRouter(prefix="/api/openalex", tags=["openalex"])


class OpenAlexQueryRequest(BaseModel):
    """Request body for an OQL or OQO OpenAlex query."""

    mode: Literal["oql", "oqo"] = "oql"
    query: str | dict[str, Any]
    page: int | None = Field(default=1, ge=1, le=100)
    page_size: int | None = Field(default=10, ge=1, le=100)


class OpenAlexTranslateRequest(BaseModel):
    """Request body for translating between OQL and OQO."""

    mode: Literal["oql", "oqo"] = "oql"
    query: str | dict[str, Any]


def _parse_oqo(raw: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail=f"Invalid OQO JSON: {exc.msg}"
        ) from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="OQO query must be a JSON object")
    if not parsed:
        raise HTTPException(status_code=400, detail="OQO query must not be empty")
    return parsed


@router.get("/rate-limit")
async def get_rate_limit(app: Request) -> dict[str, Any]:
    """Return the OpenAlex daily budget and rate-limit status."""
    svc = services(app)
    try:
        client = await svc.pool.get("openalex")
        status = await client.rate_limit()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return status.model_dump(mode="json")


@router.post("/query")
async def run_query(body: OpenAlexQueryRequest, app: Request) -> dict[str, Any]:
    """Run an OpenAlex OQL or OQO query using the pooled OpenAlex client."""
    svc = services(app)
    try:
        client = await svc.pool.get("openalex")
        if body.mode == "oql":
            if not isinstance(body.query, str) or not body.query.strip():
                raise HTTPException(
                    status_code=400, detail="OQL query must be a non-empty string"
                )
            return await client.query_oql(
                body.query.strip(), page=body.page, page_size=body.page_size
            )
        return await client.query_oqo(
            _parse_oqo(body.query), page=body.page, page_size=body.page_size
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/translate")
async def translate_query(
    body: OpenAlexTranslateRequest, app: Request
) -> dict[str, Any]:
    """Translate an OQL string to OQO or an OQO object to OQL."""
    svc = services(app)
    try:
        client = await svc.pool.get("openalex")
        if body.mode == "oql":
            if not isinstance(body.query, str) or not body.query.strip():
                raise HTTPException(
                    status_code=400, detail="OQL query must be a non-empty string"
                )
            return await client.translate_oql(body.query.strip())
        return await client.translate_oqo(_parse_oqo(body.query))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/pdf-links")
async def list_pdf_links(
    app: Request,
    q: str | None = Query(default=None, max_length=300),
    page_size: int = Query(default=10, ge=1, le=50),
) -> dict[str, Any]:
    """List OpenAlex works that expose an open PDF via ``has_content.pdf``."""
    svc = services(app)
    try:
        client = await svc.pool.get("openalex")
        page = await client.works.search(
            query=q or None,
            filters=WorksFilters(has_content_pdf=True),
            page_size=page_size,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    items: list[dict[str, Any]] = []
    for work in page.results:
        work_id = (getattr(work, "id", None) or "").rsplit("/", 1)[-1]
        best = getattr(work, "best_oa_location", None)
        pdf_url = getattr(best, "pdf_url", None) if best is not None else None
        items.append(
            {
                "id": work_id or None,
                "doi": getattr(work, "doi", None),
                "title": getattr(work, "display_name", None)
                or getattr(work, "title", None),
                "pdf_url": pdf_url,
                "content_pdf_url": (
                    f"https://content.openalex.org/works/{work_id}.pdf"
                    if work_id
                    else None
                ),
            }
        )
    return {"count": len(items), "results": items}
