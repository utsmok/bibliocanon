"""The FastAPI application: routers, services, static frontend."""

from __future__ import annotations

import logging
import mimetypes
import os
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.gzip import GZipMiddleware

from . import __version__
from .cache import Cache, DashboardHttpCache
from .canon import CanonService
from .paths import resolve_data_dir, storage_paths
from .pool import ClientPool
from .routes import (
    Services,
    cache as cache_routes,
    canon as canon_routes,
    catalog as catalog_routes,
    history as history_routes,
    http as http_routes,
    identify as identify_routes,
    jobs as jobs_routes,
    openalex as openalex_routes,
    runs as runs_routes,
    settings as settings_routes,
)
from .runner import Runner
from .security import check_host, check_origin, normalize_host
from .settings import SettingsStore

logger = logging.getLogger(__name__)

_MODE_PRIVATE_DIR = 0o700
"""File mode of the data directory; it holds settings with plaintext keys."""

ALLOWED_HOSTS_ENV = "BIBLIOFABRIC_DASHBOARD_ALLOWED_HOSTS"
"""Comma separated Host names the app accepts when built without arguments.

The dashboard command sets it for ``--reload``, where uvicorn rebuilds the
app in a subprocess that only sees the environment.
"""

#: The /api routers.
API_ROUTERS: list[APIRouter] = [
    catalog_routes.router,
    runs_routes.router,
    http_routes.router,
    history_routes.router,
    settings_routes.router,
    cache_routes.router,
    identify_routes.router,
    canon_routes.router,
    jobs_routes.router,
    openalex_routes.router,
]

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Some systems map .js to text/plain; browsers refuse scripts served as
# anything but a JavaScript type.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

_NOT_BUILT_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>bibliofabric dashboard</title></head>
<body>
<h1>The frontend is not built yet</h1>
<p>The API works. Build the frontend with:</p>
<pre><code>cd packages/dashboard/frontend &amp;&amp; npm ci &amp;&amp; npm run build</code></pre>
<p>or start the server with <code>--skip-build</code> if you only need the API.</p>
</body>
</html>"""


def create_app(
    data_dir: Path | None = None,
    *,
    allowed_hosts: Sequence[str] | None = None,
) -> FastAPI:
    """Build the app; ``data_dir`` overrides where settings and cache live.

    ``allowed_hosts`` names the ``Host`` headers the app accepts besides
    loopback. When ``None``, the names come from ``$ALLOWED_HOSTS_ENV``.
    With neither, only loopback hosts are accepted.
    """
    app = FastAPI(
        title="bibliofabric dashboard", version=__version__, lifespan=_lifespan
    )
    app.state.data_dir = Path(data_dir) if data_dir is not None else None
    app.state.allowed_hosts = _resolve_allowed_hosts(allowed_hosts)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    for router in API_ROUTERS:
        app.include_router(router)
    _add_cache_headers(app)
    _add_security_headers(app)
    _mount_api_fallback(app)
    _mount_frontend(app)
    _add_request_guards(app)
    return app


def _resolve_allowed_hosts(allowed_hosts: Sequence[str] | None) -> frozenset[str]:
    """The Host allowlist: explicit argument, then the environment, then none."""
    if allowed_hosts is not None:
        return frozenset(normalize_host(host) for host in allowed_hosts if host)
    if env := os.environ.get(ALLOWED_HOSTS_ENV):
        return frozenset(normalize_host(host) for host in env.split(",") if host)
    return frozenset()


def _add_request_guards(app: FastAPI) -> None:
    """Reject foreign Host headers and cross-origin unsafe methods."""

    @app.middleware("http")
    async def request_guards(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        rejected = check_host(request, app.state.allowed_hosts) or check_origin(request)
        if rejected is not None:
            return rejected
        return await call_next(request)


def _mount_api_fallback(app: FastAPI) -> None:
    """Answer every unmatched /api path with a JSON 404, never the SPA."""

    @app.get("/api/{path:path}", include_in_schema=False)
    async def api_not_found(path: str) -> Response:
        _ = path
        return JSONResponse(status_code=404, content={"detail": "Not Found"})


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None]:
    data_dir = app.state.data_dir or resolve_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    if data_dir.stat().st_mode & 0o777 != _MODE_PRIVATE_DIR:
        data_dir.chmod(_MODE_PRIVATE_DIR)
    paths = storage_paths(data_dir)
    cache = Cache(Path(paths.cache_db))
    http_cache = DashboardHttpCache(Path(paths.http_cache_db))
    settings_store = SettingsStore(data_dir)
    settings_store.load()
    pool = ClientPool(http_cache=http_cache)
    canon = CanonService(paths.canon_db, pool)
    app.state.canon = canon
    app.state.services = Services(
        data_dir=data_dir,
        settings_store=settings_store,
        cache=cache,
        pool=pool,
        runner=Runner(pool, cache, settings_store),
        canon_cache=canon,
        http_cache=http_cache,
    )
    logger.info("Dashboard data directory: %s", data_dir)
    try:
        yield
    finally:
        await canon.jobs.aclose()
        canon.close()
        await pool.aclose()
        http_cache.close()
        cache.close()


def _mount_frontend(app: FastAPI) -> None:
    """Serve the built SPA as low-priority routes; API routes always win."""
    if (STATIC_DIR / "index.html").is_file():
        app.frontend("/", directory=str(STATIC_DIR), fallback="auto")
    else:

        @app.get("/{path:path}", include_in_schema=False)
        async def index_fallback(path: str) -> Response:
            _ = path
            index = STATIC_DIR / "index.html"
            if index.is_file():
                return HTMLResponse(
                    index.read_text(encoding="utf-8"),
                    headers={"Cache-Control": "no-cache"},
                )
            return HTMLResponse(_NOT_BUILT_HTML, status_code=404)


def _add_cache_headers(app: FastAPI) -> None:
    """Immutable hashed assets, no-cache HTML responses, nothing for the API."""

    @app.middleware("http")
    async def cache_headers(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response: Response = await call_next(request)
        path = request.url.path
        if path.startswith("/assets/"):
            response.headers.setdefault(
                "Cache-Control", "public, max-age=31536000, immutable"
            )
        elif not path.startswith("/api") and (
            response.headers.get("content-type", "").startswith("text/html")
        ):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response


def _add_security_headers(app: FastAPI) -> None:
    """Set clickjacking and MIME-sniffing headers without breaking Swagger UI."""

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response
