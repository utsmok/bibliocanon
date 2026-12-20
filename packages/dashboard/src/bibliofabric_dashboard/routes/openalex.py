"""OpenAlex surface routes: rate-limit budget, OQL/OQO queries, and PDF links (BC-75)."""

from __future__ import annotations

import json
from typing import Any, Literal

from bibliofabric.exceptions import (
    AuthError,
    BibliofabricError,
    ConfigurationError,
    QuotaExhaustedError,
    RateLimitError,
)
from bibliofabric.openalex.filters import WorksFilters
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from . import services

router = APIRouter(prefix="/api/openalex", tags=["openalex"])


def _client_http_error(exc: BibliofabricError) -> HTTPException:
    """Map a bibliofabric error to an HTTP status; anything else propagates."""
    if isinstance(exc, AuthError):
        return HTTPException(
            status_code=401,
            detail="OpenAlex rejected the credentials; set a valid OpenAlex key in Settings.",
        )
    if isinstance(exc, ConfigurationError):
        return HTTPException(
            status_code=401,
            detail="This OpenAlex call needs an API key; set one in Settings.",
        )
    if isinstance(exc, (RateLimitError, QuotaExhaustedError)):
        return HTTPException(status_code=429, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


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
    except BibliofabricError as exc:
        raise _client_http_error(exc) from exc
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
    except BibliofabricError as exc:
        raise _client_http_error(exc) from exc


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
    except BibliofabricError as exc:
        raise _client_http_error(exc) from exc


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
    except BibliofabricError as exc:
        raise _client_http_error(exc) from exc
    items: list[dict[str, Any]] = []
    for work in page.results:
        pdf_url = None
        if work.best_oa_location is not None:
            pdf_url = work.best_oa_location.pdf_url
        if pdf_url is None:
            # The filter matches any location with a PDF; best_oa_location
            # can still be None or point at a landing page.
            pdf_url = next((loc.pdf_url for loc in work.locations if loc.pdf_url), None)
        items.append(
            {
                "id": work.id.rsplit("/", 1)[-1] if work.id else None,
                "doi": work.doi,
                "title": work.display_name or work.title,
                "pdf_url": pdf_url,
            }
        )
    return {"count": len(items), "results": items}
