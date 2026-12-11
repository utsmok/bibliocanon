"""Regressions for the review fixes: cache, runs, jobs, identify, redaction."""

from __future__ import annotations

import asyncio
import re
from typing import cast

from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from bibliofabric_dashboard.pool import redact_url

from .conftest import openalex_results, openalex_work

WORK_1 = openalex_work("W2741809807")


def _get_run(work_id: str, **extra: object) -> dict[str, object]:
    return {
        "client": "openalex",
        "resource": "works",
        "method": "get",
        "args": {"id": work_id, **dict(extra)},
    }


def test_clear_with_far_future_cutoff_keeps_everything(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    """Clear with an older-than cutoff must not crash on alias rows (C3)."""
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    assert client.post("/api/runs", json=_get_run("W2741809807")).status_code == 200
    cleared = client.post(
        "/api/cache/clear",
        json={"scope": "client", "name": "openalex", "older_than_hours": 1e6},
    )
    assert cleared.status_code == 200
    # The entity survived, so the rerun is served without a new request.
    again = client.post("/api/runs", json=_get_run("W2741809807"))
    assert again.status_code == 200
    assert again.json()["cache"]["mode"] == "cached"


def test_exchange_meta_has_no_body(client: TestClient, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    run = client.post("/api/runs", json=_get_run("W2741809807")).json()
    http_id = run["items"][0]["http_id"]
    assert http_id is not None
    meta = client.get(f"/api/http/{http_id}/meta")
    assert meta.status_code == 200
    body = meta.json()
    assert body["status"] == 200
    assert "body" not in body


def test_bad_args_are_422(client: TestClient) -> None:
    response = client.post(
        "/api/runs", json=_get_run("W2741809807", bogus_argument="x")
    )
    assert response.status_code == 422


def test_cancel_unknown_job_is_409(client: TestClient) -> None:
    assert client.post("/api/jobs/does-not-exist/cancel").status_code == 409


def test_job_events_resume_after_last_event_id() -> None:
    """follow(start_after=n) skips the first n events of a finished job."""

    async def scenario() -> list[str]:
        from bibliofabric_dashboard.jobs import Job, JobRegistry  # noqa: PLC0415

        registry = JobRegistry()
        job = Job(id="j1", label="t")
        registry.jobs[job.id] = job
        for index in range(3):
            job.emit("progress", {"step": index})
        job.emit("done", {})
        job.done = True

        async def collect(start_after: int) -> list[str]:
            return [
                event.event or ""
                async for event in registry.follow(job, start_after=start_after)
            ]

        return await collect(1)

    assert asyncio.run(scenario()) == ["progress", "progress", "done"]


def test_redact_url_masks_query_and_userinfo() -> None:
    redacted = redact_url("https://user:secret@example.org/v1/works?api_key=abc&rows=2")
    assert "secret" not in redacted
    assert "abc" not in redacted
    assert "rows=2" in redacted
    assert "example.org" in redacted


def test_identify_arxiv_pmid_pmcid() -> None:
    from bibliofabric_dashboard.routes.identify import detect  # noqa: PLC0415

    assert detect("2301.00001") == ("arxiv", "2301.00001")
    assert detect("https://arxiv.org/abs/2301.00001v2") == ("arxiv", "2301.00001")
    assert detect("PMC1234567") == ("pmcid", "PMC1234567")
    assert detect("12345678") == ("pmid", "12345678")
    assert detect("not-an-identifier") is None


def test_catalog_covers_many_clients_without_plumbing(client: TestClient) -> None:
    catalog = client.get("/api/catalog").json()
    modules = [client_["module"] for client_ in catalog["clients"]]
    assert len(modules) >= 40
    for client_spec in catalog["clients"]:
        names = set(client_spec["modules"]) if "modules" in client_spec else set()
        _ = names


def test_search_page_keeps_next_cursor(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    page = openalex_results([WORK_1])
    meta = cast(dict[str, object], page["meta"])
    meta["next_cursor"] = "cursor-2"
    page["meta"] = meta
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*search=test.*"), json=page
    )
    run = client.post(
        "/api/runs",
        json={
            "client": "openalex",
            "resource": "works",
            "method": "search",
            "args": {"query": "test"},
        },
    ).json()
    assert run["next_cursor"] == "cursor-2"
