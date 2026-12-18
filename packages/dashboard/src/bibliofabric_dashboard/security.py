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

import ipaddress
import socket
from collections.abc import Sequence
from urllib.parse import urlparse

from fastapi import HTTPException, Request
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
    if normalize_host(hostname) in _METADATA_HOSTNAMES:
        raise HTTPException(
            status_code=422,
            detail=f"the OAI endpoint {hostname!r} is a cloud metadata service",
        )
    try:
        infos = socket.getaddrinfo(hostname, parsed.port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise HTTPException(
            status_code=422,
            detail=f"the OAI endpoint host {hostname!r} does not resolve",
        ) from None
    for info in infos:
        entry = info[4][0]
        if not isinstance(entry, str):
            continue
        address = ipaddress.ip_address(entry.split("%", 1)[0])
        if address.is_link_local or address in _METADATA_ADDRESSES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"the OAI endpoint host {hostname!r} resolves to "
                    f"{address}, a link-local or cloud metadata address"
                ),
            )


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
