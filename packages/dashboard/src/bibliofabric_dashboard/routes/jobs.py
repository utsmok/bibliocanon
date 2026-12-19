"""The SSE stream of one background canon job, and its cancel endpoint.

A subscriber that connects late first receives every event so far, the
stream ends after ``done`` or ``error``, and FastAPI's SSE routing sends a
keepalive comment every 15 seconds while the job runs. A reconnecting
client sends ``Last-Event-ID`` and resumes from the event after it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from ..schemas import JobSummary

if TYPE_CHECKING:
    from ..jobs import Job, JobRegistry

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _registry(request: Request) -> JobRegistry:
    """The job registry of the canon service."""
    return request.app.state.canon.jobs


@router.get("")
def list_jobs(
    registry: JobRegistry = Depends(_registry),  # noqa: B008
) -> list[JobSummary]:
    """List in-flight and recently finished canon jobs, newest first."""
    return registry.list_jobs()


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
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> AsyncIterator[ServerSentEvent]:
    """Every event of the job, then the stream ends.

    ``Last-Event-ID`` resumes after the last event the client received;
    without it the stream replays from the first event.
    """
    start_after = 0
    if last_event_id is not None and last_event_id.isdigit():
        start_after = int(last_event_id) + 1
    async for event in registry.follow(job, start_after=start_after):
        yield event


@router.post("/{job_id}/cancel")
def cancel_job(
    job_id: str,
    registry: JobRegistry = Depends(_registry),  # noqa: B008
) -> dict[str, bool]:
    """Cancel a running job; its run row records ``error: cancelled``."""
    if not registry.cancel(job_id):
        raise HTTPException(status_code=409, detail=f"job {job_id} is not running")
    return {"cancelled": True}
