"""Request guards and OAI endpoint validation: Host allowlist, origin, SSRF."""

from __future__ import annotations

import socket
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from bibliofabric_dashboard.app import ALLOWED_HOSTS_ENV, create_app
from bibliofabric_dashboard.cli import main as cli_main
from bibliofabric_dashboard.security import (
    compute_allowed_hosts,
    is_loopback_host,
    local_interface_addresses,
)

from .conftest import app_of

_IDENTIFY_XML = """<?xml version="1.0" encoding="UTF-8"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
  <Identify>
    <repositoryName>Test Repo</repositoryName>
    <earliestDatestamp>2000-01-01</earliestDatestamp>
    <granularity>YYYY-MM-DD</granularity>
  </Identify>
</OAI-PMH>"""


@pytest.fixture
def local_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """A client on an app that accepts loopback hosts only."""
    with TestClient(create_app(tmp_path / "data"), base_url="http://127.0.0.1") as c:
        yield c


# Host guard


def test_foreign_host_rejected(local_client: TestClient) -> None:
    response = local_client.get("/api/settings", headers={"Host": "evil.example"})
    assert response.status_code == 400
    assert "evil.example" in response.json()["detail"]


def test_loopback_hosts_accepted(local_client: TestClient) -> None:
    for host in ("127.0.0.1:8765", "127.9.9.9", "localhost:8765", "[::1]:8765"):
        response = local_client.get("/api/settings", headers={"Host": host})
        assert response.status_code == 200, host


def test_machine_hostname_accepted_with_remote(tmp_path: Path) -> None:
    hosts = sorted(compute_allowed_hosts("0.0.0.0", allow_remote=True))
    with TestClient(
        create_app(tmp_path / "data", allowed_hosts=hosts),
        base_url="http://127.0.0.1",
    ) as client:
        response = client.get("/api/settings", headers={"Host": socket.gethostname()})
    assert response.status_code == 200


def test_extra_allowed_host_accepted(tmp_path: Path) -> None:
    with TestClient(
        create_app(tmp_path / "data", allowed_hosts=["custom.test"]),
        base_url="http://127.0.0.1",
    ) as client:
        assert (
            client.get("/api/settings", headers={"Host": "custom.test"}).status_code
            == 200
        )
        assert (
            client.get("/api/settings", headers={"Host": "other.test"}).status_code
            == 400
        )


def test_allowed_hosts_env_var(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ALLOWED_HOSTS_ENV, "custom.test")
    with TestClient(
        create_app(tmp_path / "data"), base_url="http://127.0.0.1"
    ) as client:
        assert (
            client.get("/api/settings", headers={"Host": "custom.test"}).status_code
            == 200
        )
        assert (
            client.get("/api/settings", headers={"Host": "evil.example"}).status_code
            == 400
        )


def test_compute_allowed_hosts_scope() -> None:
    quiet = compute_allowed_hosts("127.0.0.1", allow_remote=False, extra=["box.test"])
    assert "box.test" in quiet
    assert socket.gethostname().lower() not in quiet
    remote = compute_allowed_hosts("0.0.0.0", allow_remote=True)
    assert socket.gethostname().lower() in remote
    assert set(local_interface_addresses()) & remote


def test_is_loopback_host() -> None:
    assert is_loopback_host("localhost")
    assert is_loopback_host("127.0.0.2")
    assert is_loopback_host("::1")
    assert not is_loopback_host("0.0.0.0")
    assert not is_loopback_host("example.com")


# Origin guard


def test_cross_origin_post_rejected(local_client: TestClient) -> None:
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "http://localhost:9/oai"},
        headers={"Origin": "http://evil.example"},
    )
    assert response.status_code == 403


def test_opaque_origin_rejected(local_client: TestClient) -> None:
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "http://localhost:9/oai"},
        headers={"Origin": "null"},
    )
    assert response.status_code == 403


def test_same_origin_post_passes(local_client: TestClient) -> None:
    # 422 from URL validation proves the origin guard let the request in.
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "file:///etc/passwd"},
        headers={"Origin": "http://127.0.0.1"},
    )
    assert response.status_code == 422


def test_post_without_origin_passes(local_client: TestClient) -> None:
    response = local_client.post(
        "/api/settings/oai/test", json={"name": "x", "endpoint": "file:///etc/passwd"}
    )
    assert response.status_code == 422


def test_safe_method_ignores_origin(local_client: TestClient) -> None:
    response = local_client.get(
        "/api/settings", headers={"Origin": "http://evil.example"}
    )
    assert response.status_code == 200


# OAI and harvest URL validation


def test_oai_non_http_scheme_rejected(local_client: TestClient) -> None:
    # The host is valid, so only the scheme check can reject the endpoint.
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "ftp://127.0.0.1/oai"},
    )
    assert response.status_code == 422


def test_oai_metadata_address_rejected(local_client: TestClient) -> None:
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "http://169.254.169.254/oai"},
    )
    assert response.status_code == 422


def test_oai_metadata_hostname_rejected(
    local_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A public address, so only the hostname itself can cause the rejection.
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        ],
    )
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "http://metadata.google.internal/oai"},
    )
    assert response.status_code == 422


def test_oai_unresolvable_host_rejected(local_client: TestClient) -> None:
    response = local_client.post(
        "/api/settings/oai/test",
        json={"name": "x", "endpoint": "http://no-such-host.invalid/oai"},
    )
    assert response.status_code == 422


def test_oai_localhost_accepted(tmp_path: Path, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="http://localhost:9/oai?verb=Identify", text=_IDENTIFY_XML
    )
    with TestClient(
        create_app(tmp_path / "data"), base_url="http://127.0.0.1"
    ) as client:
        response = client.post(
            "/api/settings/oai/test",
            json={"name": "x", "endpoint": "http://localhost:9/oai"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["repository_name"] == "Test Repo"


def test_oai_validated_redirect_followed(tmp_path: Path, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url="http://localhost:9/oai?verb=Identify",
        status_code=302,
        headers={"Location": "http://127.0.0.1:9/final"},
    )
    httpx_mock.add_response(url="http://127.0.0.1:9/final", text=_IDENTIFY_XML)
    with TestClient(
        create_app(tmp_path / "data"), base_url="http://127.0.0.1"
    ) as client:
        response = client.post(
            "/api/settings/oai/test",
            json={"name": "x", "endpoint": "http://localhost:9/oai"},
        )
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_oai_redirect_to_metadata_rejected(
    tmp_path: Path, httpx_mock: HTTPXMock
) -> None:
    httpx_mock.add_response(
        url="http://localhost:9/oai?verb=Identify",
        status_code=302,
        headers={"Location": "http://169.254.169.254/oai"},
    )
    with TestClient(
        create_app(tmp_path / "data"), base_url="http://127.0.0.1"
    ) as client:
        response = client.post(
            "/api/settings/oai/test",
            json={"name": "x", "endpoint": "http://localhost:9/oai"},
        )
    assert response.status_code == 422


def test_settings_save_validates_oai_endpoints(local_client: TestClient) -> None:
    rejected = local_client.put(
        "/api/settings/dashboard",
        json={"oai_repositories": [{"name": "x", "endpoint": "file:///etc/passwd"}]},
    )
    assert rejected.status_code == 422
    saved = local_client.put(
        "/api/settings/dashboard",
        json={
            "oai_repositories": [
                {"name": "local", "endpoint": "http://127.0.0.1:9000/oai"}
            ]
        },
    )
    assert saved.status_code == 200
    assert (
        saved.json()["oai_repositories"][0]["endpoint"] == "http://127.0.0.1:9000/oai"
    )


def test_harvest_rejects_unsafe_endpoint(local_client: TestClient) -> None:
    for endpoint in ("file:///etc/passwd", "http://169.254.169.254/oai"):
        response = local_client.post("/api/canon/harvest", json={"endpoint": endpoint})
        assert response.status_code == 422, endpoint


# CLI


def test_cli_refuses_non_loopback_host_without_allow_remote(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = cli_main(
        ["dashboard", "--host", "0.0.0.0", "--no-browser", "--skip-build"]
    )
    assert exit_code == 2
    assert "--allow-remote" in capsys.readouterr().err


# Stored body downloads


def _html_response() -> httpx.Response:
    """A stored source answer that a browser would render as a page."""
    request = httpx.Request("GET", "https://example.org/works/1")
    return httpx.Response(
        200,
        content=b"<html><body><script>alert(1)</script></body></html>",
        headers={"content-type": "text/html; charset=utf-8"},
        request=request,
    )


def test_security_headers_present_and_docs_unblocked(local_client: TestClient) -> None:
    for path in ("/api/settings", "/docs"):
        response = local_client.get(path)
        assert response.status_code == 200, path
        assert response.headers["x-frame-options"] == "DENY", path
        assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert response.headers["x-content-type-options"] == "nosniff", path


@pytest.mark.asyncio
async def test_safe_network_backend_pins_validated_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpcore  # noqa: PLC0415

    from bibliofabric_dashboard.security import (  # noqa: PLC0415
        SafeNetworkBackend,
        UnsafeEndpointError,
    )

    connected: list[tuple[str, int]] = []

    class _FakeStream(httpcore.AsyncNetworkStream):
        async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
            _ = (max_bytes, timeout)
            return b""

        async def write(self, buffer: bytes, timeout: float | None = None) -> None:
            _ = (buffer, timeout)

        async def aclose(self) -> None:
            return None

        async def start_tls(
            self,
            ssl_context: object,
            server_hostname: str | None = None,
            timeout: float | None = None,
        ) -> httpcore.AsyncNetworkStream:
            _ = (ssl_context, server_hostname, timeout)
            return self

        def get_extra_info(self, info: str) -> object:
            _ = info
            return None

    class _FakeBackend(httpcore.AsyncNetworkBackend):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,
            local_address: str | None = None,
            socket_options: object = None,
        ) -> httpcore.AsyncNetworkStream:
            _ = (timeout, local_address, socket_options)
            connected.append((host, port))
            return _FakeStream()

        async def connect_unix_socket(
            self,
            path: str,
            timeout: float | None = None,
            socket_options: object = None,
        ) -> httpcore.AsyncNetworkStream:
            _ = (path, timeout, socket_options)
            raise AssertionError("unix sockets must not be called")

        async def sleep(self, seconds: float) -> None:
            _ = seconds

    backend = SafeNetworkBackend(_FakeBackend())

    def _resolve_safe(_host: str, _port: int | None, type: int = 0):  # noqa: A002
        _ = type
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", _resolve_safe)
    await backend.connect_tcp("repo.example.org", 443)
    assert connected == [("93.184.216.34", 443)]

    def _resolve_rebind(_host: str, _port: int | None, type: int = 0):  # noqa: A002
        _ = type
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 80))]

    monkeypatch.setattr(socket, "getaddrinfo", _resolve_rebind)
    with pytest.raises(UnsafeEndpointError):
        await backend.connect_tcp("repo.example.org", 80)
    assert connected == [("93.184.216.34", 443)]


def test_stored_bodies_serve_as_safe_downloads(client: TestClient) -> None:
    """Both body endpoints serve octet-stream downloads, never the source's type.

    An HTML or SVG body served with its original content type would render
    in the dashboard's origin.
    """
    app = app_of(client)
    [exchange_id] = app.state.services.cache.insert_http(
        [
            {
                "client": "openalex",
                "method": "GET",
                "url": "https://example.org/works/1",
                "status": 200,
                "content_type": "text/html; charset=utf-8",
                "body": b"<html><body>hi</body></html>",
                "size": 26,
                "duration_ms": 12.0,
                "fetched_at": datetime.now(UTC),
            }
        ]
    )
    response_id = app.state.canon.store.add_response("openalex", _html_response())

    for url, filename in (
        (f"/api/http/{exchange_id}", f"exchange-{exchange_id}.bin"),
        (f"/api/canon/responses/{response_id}", f"response-{response_id}.bin"),
    ):
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.headers["content-type"] == "application/octet-stream", url
        assert response.headers["x-content-type-options"] == "nosniff", url
        assert response.headers["content-disposition"] == (
            f'attachment; filename="{filename}"'
        ), url
