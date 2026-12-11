"""The FastAPI application: routers, services, static frontend."""

from __future__ import annotations

import logging
import mimetypes
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.gzip import GZipMiddleware

from . import __version__
from .cache import Cache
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
    runs as runs_routes,
    settings as settings_routes,
)
from .runner import Runner
from .settings import SettingsStore

logger = logging.getLogger(__name__)

_MODE_PRIVATE_DIR = 0o700
"""File mode of the data directory; it holds settings with plaintext keys."""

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


def create_app(data_dir: Path | None = None) -> FastAPI:
    """Build the app; ``data_dir`` overrides where settings and cache live."""
    app = FastAPI(
        title="bibliofabric dashboard", version=__version__, lifespan=_lifespan
    )
    app.state.data_dir = Path(data_dir) if data_dir is not None else None
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    for router in API_ROUTERS:
        app.include_router(router)
    _add_cache_headers(app)
    _mount_api_fallback(app)
    _mount_frontend(app)
    return app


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
    settings_store = SettingsStore(data_dir)
    settings_store.load()
    pool = ClientPool()
    canon = CanonService(paths.canon_db)
    app.state.canon = canon
    app.state.services = Services(
        data_dir=data_dir,
        settings_store=settings_store,
        cache=cache,
        pool=pool,
        runner=Runner(pool, cache, settings_store),
        canon_cache=canon,
    )
    logger.info("Dashboard data directory: %s", data_dir)
    try:
        yield
    finally:
        await canon.jobs.aclose()
        canon.close()
        await pool.aclose()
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
