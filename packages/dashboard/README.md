# bibliofabric dashboard

The dashboard is a local web tool for the bibliofabric clients. You call any
client method from a form, inspect the typed result next to the raw HTTP
responses it came from, export results, and keep settings and a reuse cache
in one folder. The canon section (bibliocanon) resolves identifiers into
fused records and shows where the sources disagree.

## Starting it

```bash
uv sync --all-packages --all-groups
uv run bibliocanon dashboard
```

The server binds to 127.0.0.1:8765 and opens a browser window. Flags:

- `--port` (default 8765) and `--host` (default 127.0.0.1)
- `--data-dir` to use a different data folder
- `--no-browser` to skip opening the browser
- `--allow-remote` to bind to a non-loopback address; see below
- `--allowed-host NAME` to accept one more Host header; repeatable
- `--skip-build` to not run the frontend build on start
- `--reload` to restart the server on Python changes

On start the CLI builds the frontend when `frontend/` exists and the built
`static/` folder is missing or older than `frontend/src` (it runs `npm ci`
first when `node_modules` is missing). When npm is missing and `static/` is
absent, the CLI prints a message and serves only the API. The API also works
on its own. Every endpoint lives under `/api`, and `/docs` shows the OpenAPI
UI.

## Remote access

The dashboard has no authentication. By default it binds to 127.0.0.1, and
the API answers only requests whose Host header names the local machine:
`localhost` and any loopback address. To serve the LAN, pass
`--allow-remote`; the CLI prints a warning about the missing
authentication. It then also accepts the machine's host name, its FQDN,
the bound address, and every local interface address. Pass
`--allowed-host NAME` for anything else, for example a DNS name that
points at this machine; the flag is repeatable and works together with
`--allow-remote`.

Two more guards run on every request. A request with a foreign Host
header gets a 400, so a DNS rebinding attack cannot reach the API
through an attacker's domain. A POST, PUT, PATCH, or DELETE with an
Origin header that does not match the request's host and port gets a
403, so a web page you visit cannot drive the API from your browser.

OAI-PMH endpoints must use http or https, must resolve, and must not
point at link-local addresses, where cloud metadata services live
(169.254.0.0/16 and fe80::/10, plus the well-known metadata addresses).
Loopback and private LAN hosts stay allowed so that a local CRIS instance
works. The same validation applies when the OAI test follows a redirect.
Every redirect target is validated before it is fetched.

`uv run bibliocanon openapi` prints the OpenAPI JSON of the API; the
frontend generates its TypeScript types from it.

## Where data lives

Everything the dashboard stores sits in one folder:
`$BIBLIOFABRIC_DASHBOARD_DIR`, else `$XDG_DATA_HOME/bibliofabric`, else
`~/.local/share/bibliofabric`. Override the folder per start with
`--data-dir`.

| File | Contents |
|---|---|
| `settings.json` | saved client values (API keys), OAI-PMH repositories, canon and cache options; written with mode 0600 |
| `cache.sqlite` | every HTTP response, every run, and the cached entities; WAL mode |
| `canon.sqlite` | the bibliocanon store |

Saved client values are also written into the environment
(`OPENALEX_API_KEY` and so on) so that the bibliofabric clients and
bibliocanon see them. A value that already existed in the environment before
the dashboard started is shown as coming from the environment and is never
written to `settings.json` unless you save it from the settings page.

`OPENALEX_API_KEY` matters most for canon runs. OpenAlex meters unkeyed
traffic at $0.10 per day per IP and refuses cursor paging past the first
page; a free key from https://openalex.org/settings/api raises the daily
budget to $1 and lifts that limit. Save the key on the settings page (or
export it before starting the dashboard) and bibliocanon reads it through
bibliofabric's OpenAlex settings in every source ask.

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
