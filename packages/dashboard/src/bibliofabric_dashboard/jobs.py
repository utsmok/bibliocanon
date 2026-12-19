"""In-memory registry of background canon jobs and their SSE event streams.

A job is one resolve or harvest that runs in an ``asyncio`` task. The job
keeps every event it has emitted in order, so a subscriber that connects
late first receives all events so far and then follows the live ones. The
stream ends after the ``done`` or ``error`` event. While the producer waits
for the next event, FastAPI's SSE routing sends a keepalive comment every
15 seconds. Finished jobs stay listed for five minutes, so a reconnect
within that window still replays the run.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Coroutine
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi.sse import ServerSentEvent

from .schemas import JobSummary

logger = logging.getLogger(__name__)

KEEP_SECONDS = 300.0
"""How long a finished job stays listed for late subscribers."""

MAX_INFLIGHT_CANON_JOBS = 8
"""Maximum number of canon resolve/harvest jobs allowed to run concurrently."""

type Event = tuple[str, dict[str, Any]]


@dataclass
class Job:
    """One background job: its task and the events it has emitted so far."""

    id: str
    label: str
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    events: list[Event] = field(default_factory=list)
    task: asyncio.Task[dict[str, Any] | None] | None = None
    done: bool = False
    finished_at: float | None = None
    created_at: float = field(default_factory=time.monotonic)
    _loop: asyncio.AbstractEventLoop = field(default_factory=asyncio.get_running_loop)
    _notify_tasks: set[asyncio.Task[None]] = field(default_factory=set)

    def emit(self, name: str, data: dict[str, Any]) -> None:
        """Append one event and wake every follower of the stream."""
        self.events.append((name, data))
        task = self._loop.create_task(self._notify())
        self._notify_tasks.add(task)
        task.add_done_callback(self._notify_tasks.discard)

    async def _notify(self) -> None:
        async with self.condition:
            self.condition.notify_all()


class JobRegistry:
    """The jobs of this process, by id."""

    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        # Strong references: a task no one awaits may be garbage-collected
        # mid-run, so every submitted task is pinned here until it ends.
        self._tasks: set[asyncio.Task[dict[str, Any] | None]] = set()

    def _prune(self) -> None:
        """Drop finished jobs older than ``KEEP_SECONDS``."""
        now = time.monotonic()
        for job_id, job in list(self.jobs.items()):
            if (
                job.done
                and job.finished_at is not None
                and now - job.finished_at > KEEP_SECONDS
            ):
                del self.jobs[job_id]

    def active_count(self) -> int:
        """Return the number of jobs that have not finished yet."""
        self._prune()
        return sum(1 for job in self.jobs.values() if not job.done)

    def list_jobs(self) -> list[JobSummary]:
        """Return summaries of all currently listed jobs, newest first."""
        self._prune()
        items: list[JobSummary] = []
        for job in sorted(
            self.jobs.values(), key=lambda item: item.created_at, reverse=True
        ):
            status: Literal["running", "done", "error"]
            if not job.done:
                status = "running"
            elif job.events and job.events[-1][0] == "error":
                status = "error"
            else:
                status = "done"
            items.append(
                JobSummary(
                    id=job.id,
                    label=job.label,
                    status=status,
                    events_count=len(job.events),
                )
            )
        return items

    def create(self, label: str) -> Job:
        """Start a new job entry; drop finished jobs older than five minutes."""
        self._prune()
        job = Job(id=uuid.uuid4().hex, label=label)
        self.jobs[job.id] = job
        return job

    def submit(
        self, job: Job, work: Coroutine[Any, Any, dict[str, Any] | None]
    ) -> None:
        """Run ``work`` in a task; its return value becomes the ``done`` event.

        An exception in ``work`` becomes the ``error`` event with the
        exception message, so a failing resolve or harvest degrades the job
        instead of crashing the service.
        """

        async def run() -> dict[str, Any] | None:
            try:
                payload = await work
            except asyncio.CancelledError:
                job.emit("error", {"message": "cancelled"})
                job.done = True
                job.finished_at = time.monotonic()
                await job._notify()
                raise
            except Exception as error:  # noqa: BLE001
                logger.warning("job %s (%s) failed", job.id, job.label, exc_info=error)
                job.emit("error", {"message": str(error) or type(error).__name__})
                job.done = True
                job.finished_at = time.monotonic()
                await job._notify()
                return None
            job.emit("done", payload if payload is not None else {})
            job.done = True
            job.finished_at = time.monotonic()
            await job._notify()
            return payload

        task = asyncio.get_running_loop().create_task(run(), name=job.id)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        job.task = task

    def cancel(self, job_id: str) -> bool:
        """Cancel the task of ``job_id``; ``False`` when it is unknown or done."""
        job = self.jobs.get(job_id)
        if job is None or job.done or job.task is None:
            return False
        job.task.cancel()
        return True

    async def follow(
        self, job: Job, start_after: int = 0
    ) -> AsyncIterator[ServerSentEvent]:
        """Yield the events of ``job`` from ``start_after``, then end.

        Late subscribers replay the events so far; ``Last-Event-ID`` resumes
        past the events a client already received. The generator returns
        once the final ``done`` or ``error`` event has been yielded.
        """
        index = max(0, start_after)
        while True:
            async with job.condition:
                await job.condition.wait_for(
                    lambda index=index: index < len(job.events) or job.done
                )
            while index < len(job.events):
                name, data = job.events[index]
                yield ServerSentEvent(event=name, data=data, id=str(index))
                index += 1
            if job.done:
                return

    async def aclose(self) -> None:
        """Cancel every running job task; the app calls this on shutdown."""
        running = [job.task for job in self.jobs.values() if job.task is not None]
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


__all__ = ["Job", "JobRegistry", "KEEP_SECONDS", "MAX_INFLIGHT_CANON_JOBS"]
