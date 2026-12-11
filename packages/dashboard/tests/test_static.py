"""Static serving: fallback for SPA routes, hint when nothing is built."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bibliofabric_dashboard import app as app_module
from bibliofabric_dashboard.app import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(tmp_path / "data")
    return TestClient(app, base_url="http://127.0.0.1", headers={"Accept": "text/html"})


def test_fallback_serves_the_spa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text(
        "<!doctype html><title>Dummy</title>", encoding="utf-8"
    )
    monkeypatch.setattr(app_module, "STATIC_DIR", static)
    with _client(tmp_path) as client:
        response = client.get("/canon/runs/1")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert "Dummy" in response.text
        assert response.headers["cache-control"] == "no-cache"
        # API routes still answer.
        assert client.get("/api/catalog").status_code == 200


def test_unbuilt_app_answers_with_a_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "STATIC_DIR", tmp_path / "missing")
    with _client(tmp_path) as client:
        response = client.get("/canon/runs/1")
        assert response.status_code == 404
        assert "not built" in response.text
