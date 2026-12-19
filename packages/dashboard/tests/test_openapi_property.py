"""Offline ASGI property tests over safe read-only dashboard OpenAPI routes."""

from __future__ import annotations

from pathlib import Path

import pytest
import schemathesis
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings

from bibliofabric_dashboard.app import create_app

_SAFE_GET_PATHS = (
    "/api/catalog",
    "/api/settings",
    "/api/cache",
    "/api/jobs",
    "/api/runs",
    "/api/canon/runs",
    "/api/canon/records",
    "/api/canon/aggregates",
    "/api/canon/sources",
    "/api/canon/dismissals",
    "/api/canon/pins",
    "/api/canon/rules/{kind}",
    "/api/canon/policy/{kind}",
)


@pytest.mark.parametrize("path", _SAFE_GET_PATHS)
def test_readonly_openapi_endpoints(tmp_path: Path, path: str) -> None:
    app = create_app(tmp_path / "data")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        schema = schemathesis.openapi.from_asgi(
            "/openapi.json", app, headers={"Host": "127.0.0.1"}
        )
        operation = schema[path]["GET"]

        @given(case=operation.as_strategy())
        @settings(
            max_examples=5,
            deadline=None,
            suppress_health_check=[
                HealthCheck.too_slow,
                HealthCheck.function_scoped_fixture,
            ],
        )
        def check(case: schemathesis.Case) -> None:
            kwargs = case.as_transport_kwargs(
                base_url="http://127.0.0.1",
                headers={"Host": "127.0.0.1"},
            )
            kwargs.pop("cookies", None)
            response = client.request(**kwargs)
            assert response.status_code < 500, (
                f"{path} returned {response.status_code}: {response.text[:300]}"
            )

        check()
