"""Cache stats and clearing."""

from __future__ import annotations

from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from .conftest import app_of, openalex_work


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


def test_http_retention_prunes_by_row_and_age(client: TestClient) -> None:
    from datetime import UTC, datetime, timedelta  # noqa: PLC0415

    cache = app_of(client).state.services.cache
    old = datetime.now(UTC) - timedelta(days=45)
    fresh = datetime.now(UTC)
    cache.insert_http(
        [
            {
                "client": "openalex",
                "method": "GET",
                "url": f"https://api.openalex.org/works/W{idx}",
                "status": 200,
                "content_type": "application/json",
                "body": b'{"ok": true}',
                "size": 12,
                "duration_ms": 5,
                "fetched_at": old if idx == 0 else fresh,
            }
            for idx in range(4)
        ]
    )
    # insert_http prunes the 45-day-old row automatically (leaving 3).
    removed = cache.prune_http(max_rows=2, max_age_days=30, max_bytes=1024 * 1024)
    assert removed == 1
    stats = client.get("/api/cache").json()
    openalex_bucket = next(
        b
        for b in stats["buckets"]
        if b["scope"] == "client" and b["name"] == "openalex"
    )
    assert openalex_bucket["http_responses"] == 2


def test_http_cache_clear_removes_sqlite_cache_entries(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    from bibliofabric.cache import CacheEntry, epoch_now  # noqa: PLC0415

    http_cache = app_of(client).state.services.http_cache
    assert http_cache is not None
    now = epoch_now()
    http_cache.put(
        "test-key",
        CacheEntry(
            url="https://api.openalex.org/works/W1",
            status=200,
            headers=(("content-type", "application/json"),),
            body=b"{}",
            etag=None,
            last_modified=None,
            stored_at=now,
            expires_at=now + 3600,
        ),
    )
    assert http_cache.get("test-key") is not None
    cleared = client.post("/api/cache/clear", json={"scope": "client"})
    assert cleared.status_code == 200
    assert cleared.json()["removed"] >= 1
    assert http_cache.get("test-key") is None
    _ = httpx_mock
