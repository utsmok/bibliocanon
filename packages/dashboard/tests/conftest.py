"""Shared fixtures: an isolated app on a temp data dir, environment cleaned."""

from __future__ import annotations

import os
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bibliofabric_dashboard import registry
from bibliofabric_dashboard.app import create_app

#: Settings env names the user's shell may carry; tests must not see them.
#: Derived from the catalog's own settings env names, so new clients are
#: covered without editing this list; plus the dashboard's own namespace.
_CLIENT_ENV_NAMES = frozenset(
    {
        field.env
        for client in registry.get_catalog().clients
        for field in client.settings
    }
    | {"BIBLIOFABRIC_DATA_DIR", "BIBLIOFABRIC_DASHBOARD_DIR"}
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Remove client credentials from the environment and leave the repo .env behind."""
    for key in list(os.environ):
        if key in _CLIENT_ENV_NAMES or key.startswith("BIBLIOFABRIC_"):
            monkeypatch.delenv(key, raising=False)
    # Client settings classes read ``.env`` from the working directory;
    # tests run in tmp_path so the repository's own .env cannot leak in.
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """A sync API client backed by the app on a fresh data directory."""
    app = create_app(tmp_path / "data")
    # The app accepts only loopback Host headers; TestClient's default
    # is "http://testserver".
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def app_of(client: TestClient) -> FastAPI:
    """Return ``client.app`` typed as ``FastAPI`` for test state access."""
    return cast(FastAPI, client.app)


def openalex_work(work_id: str, title: str = "A test work") -> dict[str, object]:
    """A minimal OpenAlex work body the client validates."""
    return {
        "id": f"https://openalex.org/{work_id}",
        "title": title,
        "doi": "https://doi.org/10.1038/nature12373",
        "publication_year": 2014,
        "ids": {"openalex": f"https://openalex.org/{work_id}"},
        "type": "article",
        "language": "en",
        "is_retracted": False,
    }


def openalex_results(
    works: list[dict[str, object]], total: int | None = None
) -> dict[str, object]:
    """A search page envelope."""
    meta = {"count": total if total is not None else len(works)}
    return {"results": works, "meta": meta}


def await_status(
    client: TestClient, run_id: int, expected: str, timeout: float = 30.0
) -> None:
    """Poll a canon run until its status reaches ``expected``."""
    deadline = time.monotonic() + timeout
    status = ""
    while time.monotonic() < deadline:
        detail: dict[str, Any] = client.get(f"/api/canon/runs/{run_id}").json()
        status = detail.get("status", "")
        if status == expected:
            return
        if status in {"failed", "error"}:
            raise AssertionError(
                f"run {run_id} ended as {status!r}: {detail.get('error')}"
            )
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} stuck at {status!r}, wanted {expected!r}")
