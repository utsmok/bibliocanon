# AGENTS.md for packages/dashboard

The local web dashboard (`uv run bibliofabric dashboard`). Same repo rules as
the root AGENTS.md: `uv run` only, stdlib logging, errors raise, `ty` gate
zero diagnostics with no ignore comments, ruff config at the root.

## Layout

- `src/bibliofabric_dashboard/` the FastAPI app: `app.py` (create_app,
  lifespan, static mount), `schemas.py` (the API contract, lead-owned), and
  one router per area in `routes/`.
- `registry.py` describes every client for the catalog endpoint; `pool.py`
  keeps one client instance per module; `runner.py` runs one method per API
  call with per-entity caching; `cache.py` is the SQLite store (HTTP
  exchanges, runs, entities, aliases); `settings.py` the settings store.
- `canon.py`, `routes/canon.py`, `routes/jobs.py`: the canon layer (SSE jobs).
- `exports.py` builds json/ndjson/csv/parquet/pickle exports through duckdb.
- `cli.py` runs the server and builds the frontend.
- `frontend/` the Vite + TypeScript SPA; its build lands in
  `src/bibliofabric_dashboard/static/` (git-ignored).
- `tests/` pytest with pytest-httpx; `conftest.py` isolates the environment
  and provides `client` (sync TestClient) and `api` (async) fixtures.

## Rules

- Do not rename or remove fields in `schemas.py`; the frontend depends on the
  OpenAPI document. Additions are allowed.
- Sync route handlers run in worker threads; anything touching the SQLite
  stores from a handler must be `async def` (loop thread) or the stores must
  open their connections with `check_same_thread=False`.
- The API serves JSON 404s; the SPA fallback (index.html) answers only when
  the client accepts HTML.

## Checks

```bash
uv run ruff check packages/dashboard && uv run ruff format --check packages/dashboard
uv run ty check packages/dashboard
uv run pytest packages/dashboard/tests
```
