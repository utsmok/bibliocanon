"""The job registry: replay, live events, errors, pruning, and shutdown."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

from fastapi.sse import ServerSentEvent

from bibliofabric_dashboard.jobs import KEEP_SECONDS, JobRegistry


async def _collect(follow: AsyncIterator[ServerSentEvent]) -> list[ServerSentEvent]:
    return [event async for event in follow]


async def test_finished_job_replays_every_event() -> None:
    registry = JobRegistry()
    job = registry.create("demo")

    async def work() -> dict:
        job.emit("progress", {"done": 1, "total": 2, "phase": "asking"})
        job.emit("ask", {"source": "crossref"})
        return {"canon_run_id": 3}

    registry.submit(job, work())
    await asyncio.sleep(0.05)
    assert job.done and job.task is not None
    assert job.task.result() == {"canon_run_id": 3}

    events = await _collect(registry.follow(job))
    assert [event.event for event in events] == ["progress", "ask", "done"]
    assert events[-1].data == {"canon_run_id": 3}
    assert [event.id for event in events] == ["0", "1", "2"]


async def test_follow_streams_live_events() -> None:
    registry = JobRegistry()
    job = registry.create("live")

    async def work() -> dict:
        job.emit("ask", {"n": 1})
        await asyncio.sleep(0.02)
        job.emit("ask", {"n": 2})
        return {}

    registry.submit(job, work())
    collected = await _collect(registry.follow(job))
    assert [event.data for event in collected] == [{"n": 1}, {"n": 2}, {}]
    assert [event.event for event in collected] == ["ask", "ask", "done"]


async def test_failing_job_emits_error_event() -> None:
    registry = JobRegistry()
    job = registry.create("broken")

    async def work() -> dict:
        raise ValueError("boom")

    registry.submit(job, work())
    await asyncio.sleep(0.05)
    assert job.done
    events = await _collect(registry.follow(job))
    assert [event.event for event in events] == ["error"]
    assert events[0].data == {"message": "boom"}


async def test_finished_jobs_are_pruned_after_five_minutes() -> None:
    registry = JobRegistry()
    old_job = registry.create("old")

    async def work() -> dict:
        return {}

    registry.submit(old_job, work())
    await asyncio.sleep(0.05)
    old_job.finished_at = time.monotonic() - KEEP_SECONDS - 1
    new_job = registry.create("new")
    assert old_job.id not in registry.jobs
    assert new_job.id in registry.jobs


async def test_aclose_cancels_running_jobs() -> None:
    registry = JobRegistry()
    job = registry.create("slow")

    async def work() -> dict:
        await asyncio.sleep(60)
        return {}

    registry.submit(job, work())
    await asyncio.sleep(0.05)
    await registry.aclose()
    assert job.task is not None
    assert job.task.cancelled()
    assert job.done
