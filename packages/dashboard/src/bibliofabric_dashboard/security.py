"""Request guards and OAI endpoint validation.

Three defenses for a dashboard that may serve a LAN:

- a Host allowlist, so DNS rebinding cannot reach the API through a
  foreign hostname;
- an Origin check on unsafe methods, so a web page the user visits
  cannot drive the API from the browser;
- URL validation for OAI-PMH endpoints, so a saved or tested endpoint
  cannot point the server at link-local addresses, where cloud metadata
  services live. Loopback and private LAN hosts stay allowed so local
  CRIS instances keep working.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import ssl
from collections.abc import Iterable, Sequence
from urllib.parse import urlparse

import httpcore
import httpx
from fastapi import HTTPException, Request
from httpcore._backends.anyio import AnyIOBackend
from httpcore._backends.base import SOCKET_OPTION
from starlette.responses import JSONResponse, Response

#: Names that always address this machine, next to any loopback IP.
_LOOPBACK_NAMES = frozenset({"localhost"})

#: Hostnames of cloud metadata services; they never host an OAI-PMH endpoint.
_METADATA_HOSTNAMES = frozenset({"metadata.google.internal"})

#: Addresses of cloud metadata services. Most sit in the link-local ranges
#: ``169.254.0.0/16`` and ``fe80::/10``; these are the exceptions.
_METADATA_ADDRESSES = frozenset(
    (
        ipaddress.IPv4Address("169.254.169.253"),  # AWS VPC DNS fallback
        ipaddress.IPv4Address("168.63.129.16"),  # Azure platform
        ipaddress.IPv4Address("100.100.100.200"),  # Alibaba Cloud
        ipaddress.IPv6Address("fd00:ec2::254"),  # AWS over IPv6
    )
)

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_host(value: str) -> str:
    """Lowercase a host name, drop a trailing dot and IPv6 brackets."""
    value = value.strip().lower()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    return value.removesuffix(".")


def host_header_hostname(header: str) -> str:
    """The host name of a ``Host`` header value, without port or brackets."""
    value = header.strip()
    if value.startswith("["):
        end = value.find("]")
        if end != -1:
            return normalize_host(value[1:end])
    # A single colon separates host and port; an IPv6 literal in a Host
    # header always carries brackets, so several colons mean no port.
    if value.count(":") == 1:
        host, _, port = value.rpartition(":")
        if port.isdigit():
            return normalize_host(host)
    return normalize_host(value)


def is_loopback_host(hostname: str) -> bool:
    """True for ``localhost`` and every IPv4 or IPv6 loopback address."""
    name = normalize_host(hostname)
    if name in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def local_interface_addresses() -> list[str]:
    """The IP addresses of this machine's network interfaces, best effort."""
    addresses: set[str] = set()
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None)
        addresses.update(
            entry for info in infos if isinstance(entry := info[4][0], str)
        )
    except OSError:
        pass
    # A UDP connect reads the routing table without sending a packet; it
    # finds the primary outbound address when getaddrinfo cannot.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 53))
            addresses.add(probe.getsockname()[0])
    except OSError:
        pass
    return sorted(addresses)


def compute_allowed_hosts(
    bound_host: str, *, allow_remote: bool, extra: Sequence[str] = ()
) -> frozenset[str]:
    """Every non-loopback host name the dashboard accepts.

    Loopback names and addresses are allowed regardless of this list.
    With ``allow_remote`` the machine's own names, its interface
    addresses, and the bound address join them. Entries from ``extra``
    (``--allowed-host``) are always allowed.
    """
    allowed: set[str] = set(_LOOPBACK_NAMES)
    if allow_remote:
        for candidate in (socket.gethostname(), socket.getfqdn(), bound_host):
            if candidate:
                allowed.add(candidate)
        allowed.update(local_interface_addresses())
    allowed.update(extra)
    return frozenset(normalize_host(host) for host in allowed if host)


def check_host(request: Request, allowed_hosts: frozenset[str]) -> Response | None:
    """A 400 response when the request's ``Host`` is foreign, else ``None``."""
    header = request.headers.get("host")
    if header is None:
        return _reject(400, "the request carries no Host header")
    hostname = host_header_hostname(header)
    if is_loopback_host(hostname) or hostname in allowed_hosts:
        return None
    return _reject(400, f"requests addressed to {hostname!r} are not allowed")


def check_origin(request: Request) -> Response | None:
    """A 403 response for cross-origin unsafe methods, else ``None``.

    Requests without an ``Origin`` header (curl, server to server) pass.
    Origins are compared as ``(host, port)`` with default ports filled
    in; an opaque origin (``null``) never matches.
    """
    if request.method not in _UNSAFE_METHODS:
        return None
    header = request.headers.get("origin")
    if header is None:
        return None
    origin = _origin_authority(header)
    if origin is None:
        return _reject(403, f"the opaque or unreadable Origin {header!r} is rejected")
    if origin != _request_authority(request):
        return _reject(403, f"cross-origin request from {header} is rejected")
    return None


def _reject(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


def _request_authority(request: Request) -> tuple[str, int | None]:
    """The ``(host, port)`` the request addresses, default port filled in."""
    header = request.headers.get("host")
    if header is None:
        return ("", None)
    hostname = host_header_hostname(header)
    port: int | None = None
    value = header.strip()
    if value.startswith("["):
        end = value.find("]")
        tail = value[end + 1 :] if end != -1 else ""
        if tail.startswith(":") and tail[1:].isdigit():
            port = int(tail[1:])
    elif value.count(":") == 1:
        _, _, tail = value.rpartition(":")
        if tail.isdigit():
            port = int(tail)
    if port is None:
        port = _DEFAULT_PORTS.get(request.url.scheme)
    return hostname, port


def _origin_authority(header: str) -> tuple[str, int | None] | None:
    """The ``(host, port)`` of an ``Origin`` value, or ``None`` when opaque."""
    parsed = urlparse(header)
    if parsed.scheme not in _DEFAULT_PORTS or not parsed.hostname:
        return None
    return normalize_host(parsed.hostname), (
        parsed.port or _DEFAULT_PORTS[parsed.scheme]
    )


_MAX_OAI_REDIRECTS = 5
"""Redirect hops allowed for OAI-PMH requests; each hop is validated first."""


class UnsafeEndpointError(httpcore.ConnectError):
    """Raised when an OAI-PMH endpoint fails URL or DNS safety validation."""


def _validate_oai_host(hostname: str, port: int | None) -> list[str]:
    """Validate ``hostname`` and return its safe resolved IP strings.

    Rejects metadata hostnames, unresolvable hosts, and any resolved address
    that is link-local or a cloud metadata address. Raises
    :class:`UnsafeEndpointError` on rejection.
    """
    normalized = normalize_host(hostname)
    if normalized in _METADATA_HOSTNAMES:
        raise UnsafeEndpointError(
            f"the OAI endpoint {hostname!r} is a cloud metadata service"
        )
    try:
        infos = socket.getaddrinfo(normalized, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise UnsafeEndpointError(
            f"the OAI endpoint host {hostname!r} does not resolve"
        ) from None
    addresses: list[str] = []
    seen: set[str] = set()
    for info in infos:
        entry = info[4][0]
        if not isinstance(entry, str):
            continue
        raw_ip = entry.split("%", 1)[0]
        address = ipaddress.ip_address(raw_ip)
        if address.is_link_local or address in _METADATA_ADDRESSES:
            raise UnsafeEndpointError(
                f"the OAI endpoint host {hostname!r} resolves to "
                f"{address}, a link-local or cloud metadata address"
            )
        ip_str = str(address)
        if ip_str not in seen:
            seen.add(ip_str)
            addresses.append(ip_str)
    if not addresses:
        raise UnsafeEndpointError(
            f"the OAI endpoint host {hostname!r} does not resolve"
        )
    return addresses


def validate_oai_url(raw: str) -> None:
    """Reject URLs an OAI-PMH endpoint must not use, with a 422.

    The scheme must be http or https, the host must resolve, and no
    resolved address may be link-local or a cloud metadata address.
    Loopback and private LAN hosts stay allowed.
    """
    parsed = urlparse(raw)
    if parsed.scheme not in _DEFAULT_PORTS:
        raise HTTPException(
            status_code=422, detail="an OAI endpoint must use http or https"
        )
    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(
            status_code=422, detail=f"the OAI endpoint {raw!r} carries no host name"
        )
    try:
        _validate_oai_host(hostname, parsed.port)
    except UnsafeEndpointError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


class SafeNetworkBackend(httpcore.AsyncNetworkBackend):
    """Network backend that validates DNS and connects to the pinned IP.

    Eliminates check-then-fetch DNS rebinding: resolution happens right before
    connecting, every returned address is checked against link-local and cloud
    metadata blocks, and TCP connects directly to the validated IP. Because
    ``httpcore`` runs TLS over the returned stream using the original hostname,
    TLS SNI and certificate verification stay intact.
    """

    def __init__(self, inner: httpcore.AsyncNetworkBackend | None = None) -> None:
        self._inner: httpcore.AsyncNetworkBackend = (
            inner if inner is not None else AnyIOBackend()
        )

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await asyncio.to_thread(_validate_oai_host, host, port)
        last_error: Exception | None = None
        for ip in addresses:
            try:
                return await self._inner.connect_tcp(
                    ip,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, OSError) as error:
                last_error = error
        if last_error is not None:
            raise last_error
        raise UnsafeEndpointError(f"the OAI endpoint host {host!r} does not resolve")

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        _ = (path, timeout, socket_options)
        raise httpcore.ConnectError("unix sockets are not allowed for OAI endpoints")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def safe_async_transport(
    *,
    verify: ssl.SSLContext | str | bool = True,
    backend: httpcore.AsyncNetworkBackend | None = None,
) -> httpx.AsyncHTTPTransport:
    """Build an ``AsyncHTTPTransport`` that pins DNS to validated IPs.

    Subclasses/returns ``httpx.AsyncHTTPTransport`` with a custom
    ``httpcore.AsyncConnectionPool`` network backend so ``pytest-httpx``
    continues to intercept requests during tests while production traffic
    stays protected against DNS rebinding and bypasses env proxies.
    """
    transport = httpx.AsyncHTTPTransport(verify=verify, trust_env=False)
    ssl_context = httpx.create_ssl_context(verify=verify, trust_env=False)
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=ssl_context,
        network_backend=SafeNetworkBackend(backend),
    )
    return transport


class SafeOaiHttpClient(httpx.AsyncClient):
    """``httpx.AsyncClient`` that pins DNS and validates every redirect hop."""

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        max_redirects: int = _MAX_OAI_REDIRECTS,
    ) -> None:
        super().__init__(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            transport=safe_async_transport(),
        )
        self._max_oai_redirects = max_redirects

    async def send(
        self,
        request: httpx.Request,
        *,
        stream: bool = False,
        auth: httpx._types.AuthTypes | httpx._client.UseClientDefault | None = None,
        follow_redirects: bool | httpx._client.UseClientDefault = False,
    ) -> httpx.Response:
        _ = follow_redirects
        await asyncio.to_thread(validate_oai_url, str(request.url))
        send_auth = httpx.USE_CLIENT_DEFAULT if auth is None else auth
        response = await super().send(
            request,
            stream=stream,
            auth=send_auth,
            follow_redirects=False,
        )
        hops = 0
        while response.is_redirect:
            if hops >= self._max_oai_redirects:
                raise httpx.TooManyRedirects(
                    f"more than {self._max_oai_redirects} redirects from {request.url}"
                )
            location = response.headers.get("location")
            if not location:
                break
            target = response.url.join(location)
            await asyncio.to_thread(validate_oai_url, str(target))
            await response.aclose()
            next_request = self.build_request("GET", target)
            response = await super().send(
                next_request,
                stream=stream,
                auth=send_auth,
                follow_redirects=False,
            )
            hops += 1
        return response


def stored_body_response(body: bytes, filename: str) -> Response:
    """Serve a stored response body as a download, never as a page.

    A stored body keeps the content type its source sent, so serving it
    as received would render an HTML or SVG body in the dashboard's
    origin. It goes out as ``application/octet-stream`` with ``nosniff``
    and an ``attachment`` disposition. The dashboard's own body viewer
    fetches the bytes as text, which does not read the content type.
    """
    return Response(
        content=body,
        media_type="application/octet-stream",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
