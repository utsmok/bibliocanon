"""The SSE stream of one background canon job.

A subscriber that connects late first receives every event so far, the
stream ends after ``done`` or ``error``, and FastAPI's SSE routing sends a
keepalive comment every 15 seconds while the job runs.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

if TYPE_CHECKING:
    from ..jobs import Job, JobRegistry

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _registry(request: Request) -> JobRegistry:
    """The job registry of the canon service."""
    return request.app.state.canon.jobs


def _job(job_id: str, request: Request) -> Job:
    """One job by id; the lookup runs before the stream starts."""
    try:
        return _registry(request).jobs[job_id]
    except KeyError:
        raise HTTPException(
            status_code=404, detail=f"no job with id {job_id}"
        ) from None


@router.get("/{job_id}/events", response_class=EventSourceResponse, response_model=None)
async def job_events(
    job: Job = Depends(_job),  # noqa: B008
    registry: JobRegistry = Depends(_registry),  # noqa: B008
) -> AsyncIterator[ServerSentEvent]:
    """Every event of the job, replayed from the first, then the stream ends."""
    async for event in registry.follow(job):
        yield event
