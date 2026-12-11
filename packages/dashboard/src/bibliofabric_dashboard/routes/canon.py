"""The ``/api/canon`` endpoints: resolve and harvest jobs, runs, entity views."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response

from bibliocanon import EntityKind, to_csv, to_markdown

from ..canon import CanonService
from ..schemas import (
    CanonRequest,
    CanonRunDetail,
    CanonRunSummary,
    CanonSettings,
    DiscrepancyRow,
    EntityView,
    HarvestRequest,
    JobStarted,
    KindSources,
    RuleView,
    SourceRecordView,
)
from . import services

router = APIRouter(prefix="/api/canon", tags=["canon"])

_DISCREPANCY_FORMATS = ("json", "csv", "md")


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
        return _canon(request).start_resolve(body, _canon_settings(request))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.post("/harvest")
async def post_harvest(request: Request, body: HarvestRequest) -> JobStarted:
    """Harvest an OAI-PMH repository in a background job."""
    try:
        return _canon(request).start_harvest(body, _canon_settings(request))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.get("/runs")
async def get_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),  # noqa: B008
    offset: int = Query(default=0, ge=0),  # noqa: B008
) -> list[CanonRunSummary]:
    """The canon runs, newest first."""
    return _canon(request).list_runs(limit, offset)


@router.get("/runs/{run_id}")
async def get_run(run_id: int, request: Request) -> CanonRunDetail:
    """One canon run with its entities, agreement, and coverage."""
    try:
        return _canon(request).run_detail(run_id)
    except KeyError as error:
        raise _not_found(error) from None


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(run_id: int, request: Request) -> Response:
    """Delete one canon run and its stored resolutions."""
    try:
        _canon(request).delete_run(run_id)
    except KeyError as error:
        raise _not_found(error) from None
    return Response(status_code=204)


@router.get("/runs/{run_id}/entities/{index}")
async def get_entity(run_id: int, index: int, request: Request) -> EntityView:
    """One entity of a run, fully explained."""
    try:
        return _canon(request).entity_view(run_id, index)
    except KeyError as error:
        raise _not_found(error) from None


@router.get("/runs/{run_id}/discrepancies", response_model=None)
async def get_discrepancies(
    run_id: int,
    request: Request,
    format: str = "json",  # noqa: A002
    *,
    include_minor: bool = False,
) -> Response | list[DiscrepancyRow]:
    """The disagreements of a run, as JSON, CSV, or Markdown."""
    try:
        if format == "json":
            return _canon(request).run_discrepancies(
                run_id, include_minor=include_minor
            )
        items = _canon(request).discrepancy_exports(run_id, include_minor=include_minor)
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
    return _canon(request).rules(_kind(kind))


@router.get("/records/{source}/{kind}/{record_id:path}")
async def get_record(
    source: str, kind: str, record_id: str, request: Request
) -> SourceRecordView:
    """One stored source record with its facts and its raw payload."""
    _kind(kind)
    try:
        return _canon(request).record_view(source, kind, record_id)
    except KeyError as error:
        raise _not_found(error) from None


@router.get("/responses/{response_id}", response_class=Response)
async def get_response_body(response_id: int, request: Request) -> Response:
    """A response a canon source returned, as received, with its content type."""
    store = _canon(request).store
    try:
        meta = store.response_meta(response_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    return Response(
        content=store.response_body(response_id) or b"",
        media_type=meta.content_type or "application/octet-stream",
    )


@router.get("/sources")
async def get_sources(request: Request) -> dict[str, KindSources]:
    """Default and available sources per entity kind."""
    return _canon(request).sources_overview()
