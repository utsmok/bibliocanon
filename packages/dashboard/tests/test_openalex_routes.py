"""Tests for BC-75 OpenAlex surface routes (/rate-limit, OQL/OQO, has_content.pdf)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from bibliofabric.exceptions import AuthError, RateLimitError
from fastapi.testclient import TestClient

from bibliofabric_dashboard.app import create_app


class _FakeRateLimit:
    def model_dump(self, mode: str = "json") -> dict[str, Any]:
        return {"is_grandfathered": False, "rate_limit": {"daily_budget_usd": 1.0}}


class _FakeWorks:
    def __init__(self) -> None:
        self.last_filters: Any = None
        self.last_query: str | None = None

    async def search(
        self,
        *,
        query: str | None = None,
        filters: Any = None,
        page_size: int = 10,
    ) -> Any:
        self.last_query = query
        self.last_filters = filters
        return SimpleNamespace(
            results=[
                SimpleNamespace(
                    id="https://openalex.org/W42",
                    doi="https://doi.org/10.1000/pdf",
                    display_name="Open Copy Paper",
                    best_oa_location=SimpleNamespace(
                        pdf_url="https://example.org/paper.pdf"
                    ),
                    locations=[],
                ),
                SimpleNamespace(
                    id="https://openalex.org/W43",
                    doi="https://doi.org/10.1000/fallback",
                    display_name="Fallback Copy Paper",
                    best_oa_location=None,
                    locations=[
                        SimpleNamespace(pdf_url=None),
                        SimpleNamespace(pdf_url="https://example.org/other.pdf"),
                    ],
                ),
            ]
        )


class _FakeOpenAlexClient:
    def __init__(self) -> None:
        self.works = _FakeWorks()
        self.calls: list[tuple[str, Any]] = []
        self.rate_error: Exception | None = None
        self.query_error: Exception | None = None

    async def rate_limit(self) -> _FakeRateLimit:
        if self.rate_error is not None:
            raise self.rate_error
        self.calls.append(("rate_limit", None))
        return _FakeRateLimit()

    async def query_oql(
        self, oql: str, *, page: int | None = None, page_size: int | None = None
    ) -> dict[str, Any]:
        if self.query_error is not None:
            raise self.query_error
        self.calls.append(("query_oql", oql))
        return {"meta": {"count": 1}, "results": []}

    async def query_oqo(
        self,
        oqo: dict[str, Any],
        *,
        page: int | None = None,
        page_size: int | None = None,
    ) -> dict[str, Any]:
        self.calls.append(("query_oqo", oqo))
        return {"meta": {"count": 2}, "results": []}

    async def translate_oql(self, oql: str) -> dict[str, Any]:
        return {"valid": True, "oqo": {"filter": oql}}

    async def translate_oqo(self, oqo: dict[str, Any]) -> dict[str, Any]:
        return {"valid": True, "oql": "works"}


class _FakePool:
    def __init__(self, client: _FakeOpenAlexClient) -> None:
        self._client = client

    async def get(self, name: str) -> _FakeOpenAlexClient:
        assert name == "openalex"
        return self._client


def test_openalex_surface_routes(tmp_path) -> None:
    app = create_app(tmp_path)
    fake_client = _FakeOpenAlexClient()
    with TestClient(app, base_url="http://127.0.0.1") as client:
        app.state.services.pool = _FakePool(fake_client)

        rate = client.get("/api/openalex/rate-limit")
        assert rate.status_code == 200
        assert rate.json()["rate_limit"]["daily_budget_usd"] == 1.0

        oql = client.post(
            "/api/openalex/query",
            json={"mode": "oql", "query": "works where publication_year > 2024"},
        )
        assert oql.status_code == 200
        assert oql.json()["meta"]["count"] == 1

        oqo = client.post(
            "/api/openalex/query",
            json={"mode": "oqo", "query": '{"filter": {}}'},
        )
        assert oqo.status_code == 200
        assert oqo.json()["meta"]["count"] == 2

        bad = client.post(
            "/api/openalex/query",
            json={"mode": "oqo", "query": "{bad json"},
        )
        assert bad.status_code == 400

        empty = client.post(
            "/api/openalex/query",
            json={"mode": "oqo", "query": "{}"},
        )
        assert empty.status_code == 400

        tr = client.post(
            "/api/openalex/translate",
            json={"mode": "oql", "query": "works"},
        )
        assert tr.status_code == 200
        assert tr.json()["valid"] is True

        tr_oqo = client.post(
            "/api/openalex/translate",
            json={"mode": "oqo", "query": {"filter": {}}},
        )
        assert tr_oqo.status_code == 200
        assert tr_oqo.json()["oql"] == "works"

        pdfs = client.get("/api/openalex/pdf-links?q=open")
        assert pdfs.status_code == 200
        body = pdfs.json()
        assert body["count"] == 2
        assert body["results"][0]["id"] == "W42"
        assert body["results"][0]["pdf_url"] == "https://example.org/paper.pdf"
        assert body["results"][1]["pdf_url"] == "https://example.org/other.pdf"
        assert "content_pdf_url" not in body["results"][0]
        assert fake_client.works.last_filters.has_content_pdf is True


def test_openalex_client_error_mapping(tmp_path) -> None:
    app = create_app(tmp_path)
    fake_client = _FakeOpenAlexClient()
    with TestClient(app, base_url="http://127.0.0.1") as client:
        app.state.services.pool = _FakePool(fake_client)

        fake_client.rate_error = AuthError("status 401 from openalex")
        auth = client.get("/api/openalex/rate-limit")
        assert auth.status_code == 401
        assert "Settings" in auth.json()["detail"]

        fake_client.rate_error = RateLimitError("status 429 from openalex")
        limited = client.get("/api/openalex/rate-limit")
        assert limited.status_code == 429

        fake_client.rate_error = None
        fake_client.query_error = RateLimitError("status 429 from openalex")
        limited_query = client.post(
            "/api/openalex/query",
            json={"mode": "oql", "query": "get works since 2025"},
        )
        assert limited_query.status_code == 429


def test_openalex_non_client_error_propagates(tmp_path) -> None:
    app = create_app(tmp_path)
    fake_client = _FakeOpenAlexClient()
    fake_client.rate_error = RuntimeError("programming bug")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        app.state.services.pool = _FakePool(fake_client)
        with pytest.raises(RuntimeError, match="programming bug"):
            client.get("/api/openalex/rate-limit")
