# bibliofabric dashboard

A local web tool for the bibliofabric clients: call any client method from a
form, inspect the typed result next to the raw HTTP responses it came from,
export results, and keep settings and a reuse cache in one folder. The canon
section (bibliocanon) resolves identifiers into fused records and shows where
the sources disagree.

## Starting it

```bash
uv sync --all-packages --all-groups
uv run bibliofabric dashboard
```

The server binds to 127.0.0.1:8765 and opens a browser window. Flags:

- `--port` (default 8765) and `--host` (default 127.0.0.1)
- `--data-dir` to use a different data folder
- `--no-browser` to skip opening the browser
- `--skip-build` to not run the frontend build on start
- `--reload` to restart the server on Python changes

On start the CLI builds the frontend when `frontend/` exists and the built
`static/` folder is missing or older than `frontend/src` (it runs `npm ci`
first when `node_modules` is missing). When npm is missing and `static/` is
absent it says so clearly and serves only the API. The API also works on its
own: every endpoint lives under `/api`, and `/docs` shows the OpenAPI UI.

`uv run bibliofabric openapi` prints the OpenAPI JSON of the API; the
frontend generates its TypeScript types from it.

## Where data lives

Everything the dashboard stores sits in one folder:

`$BIBLIOFABRIC_DASHBOARD_DIR`, else `$XDG_DATA_HOME/bibliofabric`, else
`~/.local/share/bibliofabric` (override per start with `--data-dir`).

| File | Contents |
|---|---|
| `settings.json` | saved client values (API keys), OAI-PMH repositories, canon and cache options; written with mode 0600 |
| `cache.sqlite` | every HTTP response, every run, and the cached entities; WAL mode |
| `canon.sqlite` | the bibliocanon store |

Saved client values are also written into the environment
(`OPENALEX_API_KEY` and so on) so the bibliofabric clients and bibliocanon
see them. A value that already existed in the environment before the
dashboard started is shown as coming from the environment and is never
written to `settings.json` unless you save it from the settings page.

## Developing the frontend

The frontend is a Vite + React 19 + TypeScript app in `packages/dashboard/frontend`:

```bash
cd packages/dashboard/frontend
npm ci
npm run dev       # dev server on Vite's port, /api proxied to 127.0.0.1:8765
npm run generate  # regenerate src/api/schema.d.ts from the API
npm run check     # typecheck
npm run test      # vitest, pure functions only
npm run build     # typecheck and build into ../src/bibliofabric_dashboard/static
```

After changing a model in
`src/bibliofabric_dashboard/schemas.py`, restart the server and run
`npm run generate` in `frontend/` to regenerate `src/api/schema.d.ts` from
the OpenAPI document. Then rebuild with `npm run build` and restart the
server, or use `npm run dev` while developing.
