"""Cache stats and clearing."""

from __future__ import annotations

from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from .conftest import openalex_work


def test_cache_buckets_and_clear(client: TestClient, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807",
        json=openalex_work("W2741809807"),
    )
    started = client.post(
        "/api/runs",
        json={
            "client": "openalex",
            "resource": "works",
            "method": "get",
            "args": {"id": "W2741809807"},
        },
    )
    assert started.status_code == 200

    stats = client.get("/api/cache")
    assert stats.status_code == 200
    body = stats.json()
    assert body["total_bytes"] > 0
    works_bucket = next(
        b
        for b in body["buckets"]
        if b["scope"] == "client"
        and b["name"] == "openalex"
        and b["resource"] == "works"
    )
    assert works_bucket["entities"] == 1

    cleared = client.post("/api/cache/clear", json={"scope": "all"})
    assert cleared.status_code == 200
    assert cleared.json()["removed"] >= 1

    after = client.get("/api/cache").json()
    assert after["total_bytes"] == 0


def test_clear_one_client_leaves_others(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807",
        json=openalex_work("W2741809807"),
    )
    client.post(
        "/api/runs",
        json={
            "client": "openalex",
            "resource": "works",
            "method": "get",
            "args": {"id": "W2741809807"},
        },
    )
    cleared = client.post(
        "/api/cache/clear", json={"scope": "client", "name": "crossref"}
    )
    assert cleared.status_code == 200
    assert cleared.json()["removed"] == 0
    body = client.get("/api/cache").json()
    assert body["total_bytes"] > 0
