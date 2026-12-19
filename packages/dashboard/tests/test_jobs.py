"""The job registry: replay, live events, errors, pruning, and shutdown."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

from fastapi.sse import ServerSentEvent
from fastapi.testclient import TestClient

from bibliofabric_dashboard.jobs import (
    KEEP_SECONDS,
    MAX_INFLIGHT_CANON_JOBS,
    JobRegistry,
)

from .conftest import app_of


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


async def test_emit_discards_finished_notify_tasks() -> None:
    registry = JobRegistry()
    job = registry.create("notify-test")
    for idx in range(5):
        job.emit("progress", {"step": idx})
    await asyncio.sleep(0.05)
    assert job._notify_tasks == set()


def test_list_jobs_and_inflight_cap(client: TestClient) -> None:
    canon = app_of(client).state.canon
    assert client.portal is not None
    for idx in range(MAX_INFLIGHT_CANON_JOBS):
        client.portal.call(canon.jobs.create, f"job-{idx}")

    listed = client.get("/api/jobs")
    assert listed.status_code == 200
    rows = listed.json()
    assert len(rows) == MAX_INFLIGHT_CANON_JOBS
    assert all(row["status"] == "running" for row in rows)
    assert all(row["events_count"] == 0 for row in rows)

    rejected = client.post(
        "/api/canon/resolve",
        json={"kind": "work", "ids": ["10.1038/nature12373"]},
    )
    assert rejected.status_code == 429
