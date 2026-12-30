"""The ``/api/canon`` endpoints: resolve and harvest jobs, runs, entity views."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, Request, Response

from bibliocanon import EntityKind, to_csv, to_markdown

from ..canon import CanonService, TooManyJobsError
from ..schemas import (
    CanonAggregates,
    CanonRecordList,
    CanonRequest,
    CanonRunDetail,
    CanonRunSummary,
    CanonSettings,
    DiscrepancyList,
    DismissalCreate,
    DismissalView,
    EntityView,
    HarvestRequest,
    JobStarted,
    KindSources,
    PinCreate,
    PinView,
    PolicyView,
    RuleView,
    SourceRecordView,
    WhatIfRequest,
    WhatIfResponse,
)
from ..security import stored_body_response, validate_oai_url
from . import services

router = APIRouter(prefix="/api/canon", tags=["canon"])

_DISCREPANCY_FORMATS = ("json", "csv", "md")
_MAX_OFFSET = 1_000_000


def _canon(request: Request) -> CanonService:
    """The canon service of the running app."""
    return request.app.state.canon


def _canon_settings(request: Request) -> CanonSettings:
    """The canon section of the saved dashboard settings."""
    return services(request).settings_store.dashboard_settings().canon


def _kind(kind: str) -> EntityKind:
    try:
        return EntityKind(kind)
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"unknown entity kind {kind!r}"
        ) from None


def _not_found(error: KeyError) -> HTTPException:
    return HTTPException(status_code=404, detail=str(error.args[0]))


@router.post("/resolve")
async def post_resolve(request: Request, body: CanonRequest) -> JobStarted:
    """Resolve identifiers of one kind in a background job."""
    try:
        return await _canon(request).start_resolve_async(body, _canon_settings(request))
    except TooManyJobsError as error:
        raise HTTPException(status_code=429, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.post("/harvest")
async def post_harvest(request: Request, body: HarvestRequest) -> JobStarted:
    """Harvest an OAI-PMH repository in a background job."""
    await asyncio.to_thread(validate_oai_url, body.endpoint)
    try:
        return await _canon(request).start_harvest_async(body, _canon_settings(request))
    except TooManyJobsError as error:
        raise HTTPException(status_code=429, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.get("/runs")
async def get_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),  # noqa: B008
    offset: int = Query(default=0, ge=0, le=_MAX_OFFSET),  # noqa: B008
) -> list[CanonRunSummary]:
    """The canon runs, newest first."""
    return await asyncio.to_thread(_canon(request).list_runs, limit, offset)


@router.get("/runs/{run_id}")
async def get_run(
    run_id: int,
    request: Request,
    limit: int | None = Query(default=None, ge=1, le=500),  # noqa: B008
    offset: int = Query(default=0, ge=0, le=_MAX_OFFSET),  # noqa: B008
) -> CanonRunDetail:
    """One canon run with its entities, agreement, and coverage."""
    try:
        return await asyncio.to_thread(
            _canon(request).run_detail, run_id, limit=limit, offset=offset
        )
    except KeyError as error:
        raise _not_found(error) from None


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(run_id: int, request: Request) -> Response:
    """Delete one canon run and its stored resolutions."""
    try:
        await asyncio.to_thread(_canon(request).delete_run, run_id)
    except KeyError as error:
        raise _not_found(error) from None
    return Response(status_code=204)


@router.get("/runs/{run_id}/entities/{index}")
async def get_entity(run_id: int, index: int, request: Request) -> EntityView:
    """One entity of a run, fully explained."""
    try:
        return await asyncio.to_thread(_canon(request).entity_view, run_id, index)
    except KeyError as error:
        raise _not_found(error) from None


@router.get("/runs/{run_id}/discrepancies", response_model=DiscrepancyList)
async def get_discrepancies(
    run_id: int,
    request: Request,
    format: str = "json",  # noqa: A002
    *,
    include_minor: bool = False,
    include_dismissed: bool = False,
) -> Response | DiscrepancyList:
    """The disagreements of a run, as JSON, CSV, or Markdown.

    Dismissed disagreements are hidden unless ``include_dismissed``; every
    answer counts them in ``dismissed_count``.
    """
    canon = _canon(request)
    try:
        if format == "json":
            return await asyncio.to_thread(
                canon.run_discrepancies,
                run_id,
                include_minor=include_minor,
                include_dismissed=include_dismissed,
            )
        items = await asyncio.to_thread(
            canon.discrepancy_exports,
            run_id,
            include_minor=include_minor,
            include_dismissed=include_dismissed,
        )
    except KeyError as error:
        raise _not_found(error) from None
    if format == "csv":
        return Response(
            content=to_csv(items),
            media_type="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename=run-{run_id}-discrepancies.csv"
            },
        )
    if format == "md":
        return Response(
            content=to_markdown(items),
            media_type="text/markdown",
            headers={
                "Content-Disposition": f"attachment; filename=run-{run_id}-discrepancies.md"
            },
        )
    raise HTTPException(
        status_code=422,
        detail=f"format must be one of {', '.join(_DISCREPANCY_FORMATS)}",
    )


@router.get("/rules/{kind}")
async def get_rules(kind: str, request: Request) -> list[RuleView]:
    """How every fused field of the kind chooses its value."""
    entity_kind = _kind(kind)
    return await asyncio.to_thread(_canon(request).rules, entity_kind)


@router.get("/records")
async def get_records(
    request: Request,
    source: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    pid: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),  # noqa: B008
    offset: int = Query(default=0, ge=0, le=_MAX_OFFSET),  # noqa: B008
) -> CanonRecordList:
    """List stored canon source records with optional filters and pagination."""
    entity_kind = None if kind is None else _kind(kind)
    return await asyncio.to_thread(
        _canon(request).list_records,
        source=source,
        kind=entity_kind,
        q=q,
        pid=pid,
        limit=limit,
        offset=offset,
    )


@router.get("/records/{source}/{kind}/{record_id:path}")
async def get_record(
    source: str, kind: str, record_id: str, request: Request
) -> SourceRecordView:
    """One stored source record with its facts and its raw payload."""
    _kind(kind)
    try:
        return await asyncio.to_thread(
            _canon(request).record_view, source, kind, record_id
        )
    except KeyError as error:
        raise _not_found(error) from None


@router.get("/aggregates")
async def get_aggregates(request: Request) -> CanonAggregates:
    """Per-source record, ask, dismissal, and pin counts via DuckDB read-only SQL."""
    return await asyncio.to_thread(_canon(request).aggregates)


@router.get("/responses/{response_id}", response_class=Response)
async def get_response_body(response_id: int, request: Request) -> Response:
    """A response a canon source returned, served only as a download.

    The stored content type stays in the meta endpoint; the body never
    goes out with it, so a stored HTML or SVG page cannot render in the
    dashboard's origin.
    """
    store = _canon(request).store

    def _read_body() -> bytes:
        store.response_meta(response_id)
        return store.response_body(response_id) or b""

    try:
        body = await asyncio.to_thread(_read_body)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    return stored_body_response(body, f"response-{response_id}.bin")


@router.get("/sources")
async def get_sources(request: Request) -> dict[str, KindSources]:
    """Default and available sources per entity kind."""
    return await asyncio.to_thread(_canon(request).sources_overview)


@router.get("/dismissals")
async def get_dismissals(
    request: Request, kind: str | None = None
) -> list[DismissalView]:
    """The stored dismissals of disagreement classes, newest last."""
    entity_kind = None if kind is None else _kind(kind)
    return await asyncio.to_thread(_canon(request).dismissals, entity_kind)


@router.post("/dismissals")
async def post_dismissal(request: Request, body: DismissalCreate) -> DismissalView:
    """Store one dismissal of a disagreement class."""
    try:
        return await asyncio.to_thread(_canon(request).add_dismissal, body)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.delete("/dismissals/{dismissal_id}", status_code=204)
async def delete_dismissal(dismissal_id: int, request: Request) -> Response:
    """Remove one dismissal."""
    removed = await asyncio.to_thread(_canon(request).remove_dismissal, dismissal_id)
    if not removed:
        raise HTTPException(
            status_code=404, detail=f"no dismissal with id {dismissal_id}"
        )
    return Response(status_code=204)


@router.get("/pins")
async def get_pins(
    request: Request,
    kind: str | None = None,
    canonical_id: str | None = None,
) -> list[PinView]:
    """The stored pins, optionally filtered by kind and canonical id."""
    entity_kind = None if kind is None else _kind(kind)
    return await asyncio.to_thread(
        _canon(request).pins,
        kind=entity_kind,
        canonical_id=canonical_id,
    )


@router.post("/pins")
async def post_pin(request: Request, body: PinCreate) -> PinView:
    """Store one pin; a pin for the same entity and field is replaced."""
    try:
        return await asyncio.to_thread(_canon(request).add_pin, body)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.delete("/pins/{pin_id}", status_code=204)
async def delete_pin(pin_id: int, request: Request) -> Response:
    """Remove one pin."""
    removed = await asyncio.to_thread(_canon(request).remove_pin, pin_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"no pin with id {pin_id}")
    return Response(status_code=204)


@router.get("/policy/{kind}")
async def get_policy(kind: str, request: Request) -> PolicyView:
    """The default fusion policy of one kind, with every source and its license."""
    entity_kind = _kind(kind)
    return await asyncio.to_thread(_canon(request).policy, entity_kind)


@router.post("/runs/{run_id}/what-if")
async def post_what_if(
    run_id: int, request: Request, body: WhatIfRequest
) -> WhatIfResponse:
    """Fuse the run's stored records again under a candidate policy, without storing."""
    try:
        return await asyncio.to_thread(_canon(request).what_if, run_id, body.policy)
    except KeyError as error:
        raise _not_found(error) from None


def _download(content: str, media_type: str, filename: str) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/runs/{run_id}/export", response_class=Response)
async def get_run_export(
    run_id: int,
    request: Request,
    format: str = "skg-if",  # noqa: A002
) -> Response:
    """Download a whole run as BibTeX, CSL-JSON, or SKG-IF JSON-LD."""
    try:
        content, media_type, filename = await asyncio.to_thread(
            _canon(request).run_export, run_id, format
        )
    except KeyError as error:
        raise _not_found(error) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return _download(content, media_type, filename)


@router.get("/runs/{run_id}/entities/{index}/export", response_class=Response)
async def get_entity_export(
    run_id: int,
    index: int,
    request: Request,
    format: str = "skg-if",  # noqa: A002
) -> Response:
    """Download one entity of a run as BibTeX, CSL-JSON, or SKG-IF JSON-LD."""
    try:
        content, media_type, filename = await asyncio.to_thread(
            _canon(request).entity_export, run_id, index, format
        )
    except KeyError as error:
        raise _not_found(error) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return _download(content, media_type, filename)
