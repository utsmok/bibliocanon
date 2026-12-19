"""Run execution: partial batches, refresh, search reuse, exports, errors."""

from __future__ import annotations

import pickle
import re
from pathlib import Path

import duckdb
from bibliofabric.openalex.models import Work
from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from .conftest import openalex_results, openalex_work

WORK_1 = openalex_work("W2741809807")
WORK_2 = openalex_work("W2100837269", "Another work")


def _get_run(work_id: str, *, refresh: bool = False) -> dict[str, object]:
    return {
        "client": "openalex",
        "resource": "works",
        "method": "get",
        "args": {"id": work_id},
        "refresh": refresh,
    }


def _batch_run(work_ids: list[str]) -> dict[str, object]:
    return {
        "client": "openalex",
        "resource": "works",
        "method": "batch_get",
        "args": {"ids": work_ids},
    }


def test_batch_get_only_fetches_missing_entities(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    ok = client.post("/api/runs", json=_get_run("W2741809807"))
    assert ok.status_code == 200

    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*W2100837269.*"),
        json=openalex_results([WORK_2]),
    )
    response = client.post("/api/runs", json=_batch_run(["W2741809807", "W2100837269"]))
    assert response.status_code == 200
    body = response.json()
    assert body["cache"] == {"mode": "partial", "hits": 1, "misses": 1}
    assert body["items"][0]["from_cache"] is True
    assert body["items"][1]["from_cache"] is False
    assert body["items"][1]["data"]["id"] == WORK_2["id"]

    # The reuse request narrowed the filter to the one missing entity.
    urls = [str(request.url) for request in httpx_mock.get_requests()]
    assert "W2100837269" in urls[1]
    assert "W2741809807" not in urls[1]
    # The run lists one request of its own and the stored one behind the reused item.
    reused = {exchange["url"]: exchange["reused"] for exchange in body["http"]}
    assert sorted(reused.values()) == [False, True]
    reopened = client.get(f"/api/runs/{body['id']}").json()
    assert {e["url"]: e["reused"] for e in reopened["http"]} == reused


def test_refresh_bypasses_the_cache(client: TestClient, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    first = client.post("/api/runs", json=_get_run("W2741809807"))
    second = client.post("/api/runs", json=_get_run("W2741809807", refresh=True))
    assert first.json()["cache"]["mode"] == "fresh"
    assert second.json()["cache"]["mode"] == "fresh"
    assert second.json()["items"][0]["from_cache"] is False
    assert len(httpx_mock.get_requests()) == 2


def test_search_reuse_within_max_age(client: TestClient, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*search=test.*"),
        json=openalex_results([WORK_1]),
    )
    run = {
        "client": "openalex",
        "resource": "works",
        "method": "search",
        "args": {"query": "test"},
    }
    first = client.post("/api/runs", json=run)
    assert first.status_code == 200
    assert first.json()["items"][0]["data"]["id"] == WORK_1["id"]

    second = client.post("/api/runs", json=run)
    assert second.status_code == 200
    assert second.json()["cache"]["mode"] == "cached"
    assert second.json()["items"][0]["data"]["id"] == WORK_1["id"]
    assert len(httpx_mock.get_requests()) == 1


def test_search_max_age_zero_refetches(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*search=test.*"),
        json=openalex_results([WORK_1]),
    )
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*search=test.*"),
        json=openalex_results([WORK_1]),
    )
    run = {
        "client": "openalex",
        "resource": "works",
        "method": "search",
        "args": {"query": "test"},
        "max_age_hours": 0,
    }
    first = client.post("/api/runs", json=run)
    second = client.post("/api/runs", json=run)
    assert first.json()["cache"]["mode"] == "fresh"
    assert second.json()["cache"]["mode"] == "fresh"
    assert len(httpx_mock.get_requests()) == 2


def test_run_history_and_delete(client: TestClient, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    client.post("/api/runs", json=_get_run("W2741809807"))
    runs = client.get("/api/runs").json()
    assert len(runs) == 1
    [summary] = runs
    assert summary["client"] == "openalex"
    assert summary["resource"] == "works"
    assert summary["method"] == "get"
    assert summary["status"] == "ok"
    assert summary["item_count"] == 1
    assert summary["duration_ms"] >= 0

    detail = client.get(f"/api/runs/{summary['id']}").json()
    assert detail["items"][0]["data"]["id"] == WORK_1["id"]
    [exchange] = detail["http"]
    assert exchange["url"].startswith("https://api.openalex.org/works/")
    assert exchange["status"] == 200
    meta = client.get(f"/api/http/{exchange['id']}/meta").json()
    assert meta == exchange
    body = client.get(exchange["body_url"])
    assert body.headers["content-type"] == "application/octet-stream"
    assert body.json()["id"] == WORK_1["id"]

    assert client.delete(f"/api/runs/{summary['id']}").status_code in (200, 204)
    assert client.get("/api/runs").json() == []
    assert client.get(f"/api/runs/{summary['id']}").status_code == 404


def test_export_formats_round_trip(
    client: TestClient, httpx_mock: HTTPXMock, tmp_path: Path
) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807", json=WORK_1
    )
    started = client.post("/api/runs", json=_get_run("W2741809807")).json()
    run_id = started["id"]

    json_export = client.get(f"/api/runs/{run_id}/export", params={"format": "json"})
    assert json_export.status_code == 200
    assert json_export.headers["content-type"].startswith("application/json")
    assert json_export.headers["content-disposition"].endswith('.json"')
    payload = json_export.json()
    assert payload[0]["id"] == WORK_1["id"]

    ndjson = client.get(f"/api/runs/{run_id}/export", params={"format": "ndjson"})
    assert ndjson.status_code == 200
    lines = [line for line in ndjson.text.splitlines() if line]
    assert len(lines) == 1

    csv = client.get(f"/api/runs/{run_id}/export", params={"format": "csv"})
    assert csv.status_code == 200
    assert "id" in csv.text.splitlines()[0]

    pickle_export = client.get(
        f"/api/runs/{run_id}/export", params={"format": "pickle"}
    )
    assert pickle_export.status_code == 200

    parquet = client.get(f"/api/runs/{run_id}/export", params={"format": "parquet"})
    assert parquet.status_code == 200
    path = tmp_path / "roundtrip.parquet"
    path.write_bytes(parquet.content)
    table = duckdb.read_parquet(str(path))
    assert table.fetchall()[0][0] is not None

    entities = pickle.loads(pickle_export.content)
    assert isinstance(entities[0], Work)

    bad = client.get(f"/api/runs/{run_id}/export", params={"format": "xlsx"})
    assert bad.status_code == 422


def test_run_errors(client: TestClient) -> None:
    unknown_client = client.post(
        "/api/runs",
        json={"client": "nope", "resource": "works", "method": "get", "args": {}},
    )
    assert unknown_client.status_code == 404
    unknown_resource = client.post(
        "/api/runs",
        json={"client": "openalex", "resource": "nope", "method": "get", "args": {}},
    )
    assert unknown_resource.status_code == 404
    unknown_method = client.post(
        "/api/runs",
        json={"client": "openalex", "resource": "works", "method": "nope", "args": {}},
    )
    assert unknown_method.status_code == 404
    assert client.get("/api/runs/999").status_code == 404


def test_upstream_failure_returns_run_error(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    for _ in range(4):  # the client retries server errors up to three times
        httpx_mock.add_response(
            url="https://api.openalex.org/works/W1", status_code=500
        )
    response = client.post("/api/runs", json=_get_run("W1"))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["error"]["status_code"] == 500
    assert body["error"]["url"] is not None
    assert "api.openalex.org" in body["error"]["url"]
    assert body["items"] == []


def test_fresh_item_structural_matching_avoids_numeric_substring() -> None:
    from datetime import UTC, datetime  # noqa: PLC0415

    from bibliofabric_dashboard.pool import PendingExchange, Recorder  # noqa: PLC0415
    from bibliofabric_dashboard.runner import _fresh_item  # noqa: PLC0415

    recorder = Recorder(
        pending=[
            PendingExchange(
                client="example",
                method="GET",
                url="https://api.example.org/items?page=10",
                status=200,
                content_type="application/json",
                body=b'{"results": [{"id": "10", "year": 2021}]}',
                size=40,
                duration_ms=5,
                fetched_at=datetime.now(UTC),
            ),
            PendingExchange(
                client="example",
                method="GET",
                url="https://api.example.org/items?page=2",
                status=200,
                content_type="application/json",
                body=b'{"results": [{"id": "1", "title": "Target"}]}',
                size=44,
                duration_ms=5,
                fetched_at=datetime.now(UTC),
            ),
        ]
    )
    item = _fresh_item("1", {"id": "1"}, recorder)
    assert item.http_id == 1

    # Single-item direct exchange_index overrides matching.
    direct = _fresh_item("1", {"id": "1"}, recorder, exchange_index=0)
    assert direct.http_id == 0
