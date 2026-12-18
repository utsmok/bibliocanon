---
title: "Dashboard"
---

# Dashboard

The dashboard is a local web tool for the bibliofabric clients and the
bibliocanon fusion. Start it from the repository root:

```bash
uv sync --all-packages --all-groups
uv run bibliocanon dashboard
```

It serves `http://127.0.0.1:8765` and opens a browser window. The full
reference, including remote access and its guards, lives in
`packages/dashboard/README.md`.

## What it does

- **Call a client**: pick a client, fill the form, and read the typed
  result next to the raw HTTP exchanges it came from. Results are cached,
  and exports go to CSV or JSON.
- **Canon**: resolve identifiers into fused records. The entity views show
  per-field provenance, where the sources disagree, the stored source
  records, and the raw response behind every ask. Stored response bodies
  download as files; they never render in the dashboard's origin.
- **Settings**: saved client values (API keys) and OAI-PMH repositories,
  written to `settings.json` with mode 0600. Save `OPENALEX_API_KEY` here
  or export it before starting: unkeyed OpenAlex traffic carries a small
  daily budget, and paging past the first page needs the key (see
  [Usage](index.md#choose-the-sources)).

## Where data lives

Everything sits in one folder: `$BIBLIOFABRIC_DASHBOARD_DIR`, else
`$XDG_DATA_HOME/bibliofabric`, else `~/.local/share/bibliofabric`.
Override it per start with `--data-dir`. The folder holds `settings.json`
(saved values), `cache.sqlite` (client runs and HTTP responses), and
`canon.sqlite` (the bibliocanon store).
