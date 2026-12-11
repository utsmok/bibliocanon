"""The catalog endpoint: every client, correct method shapes."""

from __future__ import annotations

from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from .conftest import openalex_work


def test_catalog_lists_all_clients(client: TestClient) -> None:
    response = client.get("/api/catalog")
    assert response.status_code == 200
    catalog = response.json()
    modules = [client_spec["module"] for client_spec in catalog["clients"]]
    assert "openalex" in modules
    assert "crossref" in modules
    assert len(modules) >= 40
    openalex = next(c for c in catalog["clients"] if c["module"] == "openalex")
    assert openalex["title"] == "OpenAlex"
    assert openalex["client_class"] == "OpenAlexClient"
    assert openalex["base_url"] == "https://api.openalex.org"
    assert openalex["docs_url"].endswith("/openalex/")
    assert any(
        field["env"] == "OPENALEX_API_KEY" and field["secret"]
        for field in openalex["settings"]
    )


def test_catalog_openalex_works_shapes(client: TestClient) -> None:
    response = client.get("/api/catalog")
    openalex = next(c for c in response.json()["clients"] if c["module"] == "openalex")
    works = next(r for r in openalex["resources"] if r["name"] == "works")
    assert works["model"] == "bibliofabric.openalex.models.Work"
    assert works["path"] == "works"
    shapes = {m["name"]: m["shape"] for m in works["methods"]}
    assert shapes["get"] == "one"
    assert shapes["batch_get"] == "map"
    assert shapes["search"] == "page"
    assert shapes["collect"] == "many"
    assert shapes["count"] == "scalar"
    cacheable = {m["name"]: m["cacheable_per_entity"] for m in works["methods"]}
    assert cacheable["get"] is True
    assert cacheable["batch_get"] is True
    assert cacheable["search"] is False
    get = next(m for m in works["methods"] if m["name"] == "get")
    params = {p["name"]: p for p in get["params"]}
    assert params["id"]["required"] is True
    assert params["id"]["type"] == "json"
    search = next(m for m in works["methods"] if m["name"] == "search")
    search_params = {p["name"]: p for p in search["params"]}
    assert search_params["query"]["type"] == "string"
    assert search_params["filters"]["type"] == "json"


def test_schema_endpoint(client: TestClient) -> None:
    response = client.get("/api/schema/bibliofabric.openalex.models.Work")
    assert response.status_code == 200
    assert response.json()["title"] == "Work"
    denied = client.get("/api/schema/os.system")
    assert denied.status_code == 422
    missing = client.get("/api/schema/bibliofabric.openalex.models.Nope")
    assert missing.status_code == 404


def test_get_then_cache_hit_makes_no_second_request(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    httpx_mock.add_response(
        url="https://api.openalex.org/works/W2741809807",
        json=openalex_work("W2741809807"),
    )
    run_request = {
        "client": "openalex",
        "resource": "works",
        "method": "get",
        "args": {"id": "W2741809807"},
    }
    first = client.post("/api/runs", json=run_request)
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "ok"
    assert body["cache"] == {"mode": "fresh", "hits": 0, "misses": 1}
    assert body["items"][0]["key"] == "https://openalex.org/W2741809807"
    assert body["items"][0]["http_id"] is not None
    assert len(body["http"]) == 1

    second = client.post("/api/runs", json=run_request)
    assert second.status_code == 200
    body = second.json()
    assert body["cache"]["mode"] == "cached"
    assert body["cache"]["hits"] == 1
    assert body["items"][0]["from_cache"] is True
    # pytest-httpx raises on an unmatched request; only the first call may hit.
    assert len(httpx_mock.get_requests()) == 1


def test_catalog_hides_filesystem_params_and_plumbing(client: TestClient) -> None:
    """No ``dest``/``destination`` param and no BaseApiClient plumbing is listed."""
    catalog = client.get("/api/catalog").json()
    for client_spec in catalog["clients"]:
        methods = list(client_spec.get("client_methods", []))
        for resource in client_spec["resources"]:
            methods.extend(resource["methods"])
        for method in methods:
            assert method["name"] not in {"request", "aclose", "download"}
            params = {p["name"] for p in method["params"]}
            assert not params & {"dest", "destination"}
    # The identifiersdotorg client carries download_resolver_dataset(dest);
    # it stays listed, but the filesystem parameter is gone.
    identifiersdotorg = next(
        c for c in catalog["clients"] if c["module"] == "identifiersdotorg"
    )
    methods = [m for r in identifiersdotorg["resources"] for m in r["methods"]] + list(
        identifiersdotorg.get("client_methods", [])
    )
    spec = next(m for m in methods if m["name"] == "download_resolver_dataset")
    assert {p["name"] for p in spec["params"]} == set()
