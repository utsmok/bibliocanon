"""Settings: persistence, masking, env bridge, removal."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from bibliofabric_dashboard.app import create_app

from .conftest import app_of


def test_get_settings_shape(client: TestClient) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"paths", "dashboard", "clients"}
    data_dir = str(Path(app_of(client).state.services.data_dir))
    assert body["paths"]["data_dir"] == data_dir
    assert body["paths"]["settings_file"] == str(Path(data_dir) / "settings.json")
    modules = {entry["module"] for entry in body["clients"]}
    assert "openalex" in modules
    openalex = next(e for e in body["clients"] if e["module"] == "openalex")
    key = next(v for v in openalex["values"] if v["name"] == "api_key")
    assert key["name"] == "api_key"
    assert key["value"] is None
    assert key["is_set"] is False
    assert key["hint"] is None


def test_save_secret_masks_and_lands_in_env(client: TestClient) -> None:
    saved = client.put(
        "/api/settings/clients/openalex", json={"values": {"api_key": "secret1234"}}
    )
    assert saved.status_code == 200
    assert os.environ["OPENALEX_API_KEY"] == "secret1234"

    key = next(
        v
        for v in saved.json()["values"]
        if isinstance(v, dict) and v["name"] == "api_key"
    )
    assert key["is_set"] is True
    assert key["value"] is None
    assert key["hint"] == "1234"
    assert key["origin"] in {"settings", "environment"}

    # The secret persists in settings.json with 0600 permissions.
    settings_path = Path(app_of(client).state.services.data_dir) / "settings.json"
    stored = json.loads(settings_path.read_text())
    assert stored["clients"]["openalex"]["api_key"] == "secret1234"
    assert (settings_path.stat().st_mode & 0o777) == 0o600

    # Saved values survive a reload of the app on the same data dir.
    del os.environ["OPENALEX_API_KEY"]
    with TestClient(
        create_app(settings_path.parent), base_url="http://127.0.0.1"
    ) as reloaded:
        assert os.environ["OPENALEX_API_KEY"] == "secret1234"
        clients = reloaded.get("/api/settings").json()["clients"]
    openalex = next(e for e in clients if e["module"] == "openalex")
    assert next(v for v in openalex["values"] if v["name"] == "api_key")["is_set"]


def test_remove_setting_clears_the_env(client: TestClient) -> None:
    client.put("/api/settings/clients/openalex", json={"values": {"api_key": "abc"}})
    assert os.environ["OPENALEX_API_KEY"] == "abc"
    removed = client.put(
        "/api/settings/clients/openalex", json={"values": {"api_key": None}}
    )
    assert removed.status_code == 200
    assert "OPENALEX_API_KEY" not in os.environ
    key = next(v for v in removed.json()["values"] if v["name"] == "api_key")
    assert key["is_set"] is False


def test_unknown_client_and_fields(client: TestClient) -> None:
    assert (
        client.put("/api/settings/clients/nope", json={"values": {}}).status_code == 404
    )
    bad = client.put("/api/settings/clients/openalex", json={"values": {"nope": "x"}})
    assert bad.status_code == 422


def test_dashboard_settings_round_trip(client: TestClient) -> None:
    saved = client.put(
        "/api/settings/dashboard",
        json={
            "oai_repositories": [
                {"name": "Test", "endpoint": "https://example.org/oai"}
            ]
        },
    )
    assert saved.status_code == 200
    assert saved.json()["oai_repositories"][0]["name"] == "Test"
    again = client.get("/api/settings")
    assert (
        again.json()["dashboard"]["oai_repositories"][0]["endpoint"]
        == "https://example.org/oai"
    )
