# AGENTS.md

Guidelines for AI agents and contributors working in the bibliocanon
repository.

## Rules

- Use `uv` for everything (`uv run`, `uv sync`); never bare `python` or `pip`.
- Follow `TESTS.md` at the repository root whenever you create or modify a
  test: it defines what a test must protect and which assertions to avoid.
- Conventional commits (`feat:`, `fix:`, `docs:`, `chore:`, ...), short and
  imperative. No AI attribution in commits.
- Never print or commit secrets; credentials come from `.env` files that are
  git-ignored.
- Both packages are async only and use stdlib `logging` only.
- The API clients come from the published
  [bibliofabric](https://github.com/utsmok/bibliofabric) package. Every call
  to an external metadata API goes through a bibliofabric client. A change
  that needs a new client feature lands in bibliofabric first, then this
  repository raises its `bibliofabric>=` bound.
- Errors raise; there are no raw-dict fallbacks.
- `ty` gate is zero diagnostics and zero ignore comments. Fix findings by
  declaring attributes properly; never suppress.

## Layout

|Path|Contents|
|---|---|
|`packages/bibliocanon/`|the fusion layer: `canon.py` (`Canon`, one method per kind), `model.py` and `record.py` (shared types, `SourceRecord`), one module per kind (`work.py`, `person.py`, `organization.py`, `venue.py`, `project.py`: facts and canonical classes), `rules.py` (field rules, source orders, `FusionPolicy`), `adapters/<kind>/` (one client model to facts per source), `sources/<kind>.py` (how to fetch), `identity.py`, `fusion.py`, `discrepancies.py`, `curation.py` (dismissals, pins, what-if), `harvest.py` (OAI-PMH), `store.py` (SQLite), `resolver.py`, `export.py`|
|`packages/dashboard/`|the local web dashboard: FastAPI app in `src/bibliofabric_dashboard/` (routers under `routes/`, SQLite cache, settings, runner, canon jobs), Vite SPA in `frontend/` built into `src/bibliofabric_dashboard/static/`; served by `uv run bibliocanon dashboard`|
|`docs/`|usage (`index.md`), design (`design.md`), API reference (`reference.md`), and changelog (`changelog.md`)|
|`docs/roadmap/`|the fusion roadmap|

## Commands

Run everything from the repository root:

```bash
uv sync --all-packages --all-groups   # install both packages and the dev group
uv run pre-commit install             # ruff on commit
uv run pytest                         # both test suites
uv run ruff check                     # lint
uv run ruff format --check            # formatting gate
uv run ty check packages              # type gate
uv run bibliocanon dashboard          # serve the dashboard on 127.0.0.1:8765
cd packages/dashboard/frontend && npm run check && npm test   # frontend gates
```

Changes to a bibliofabric client model can break its adapters in
`packages/bibliocanon/src/bibliocanon/adapters/`; run the bibliocanon tests
after raising the bibliofabric bound.

Tests must pass with and without the credentials of `.env` exported in the
shell. Build settings in a test with every credential field explicit, for
example `OrcidSettings(_env_file=None, access_token=None)`.

## Release

The `publish` job in `.github/workflows/ci.yml` releases
`packages/bibliocanon` to PyPI from a tag. The dashboard is not published.

To cut a release:

1. Set `version` in `packages/bibliocanon/pyproject.toml`.
2. Run `uv lock` so the lockfile carries the new version.
3. Add a `## [X.Y.Z] - YYYY-MM-DD` section to
   `packages/bibliocanon/CHANGELOG.md`. The release job uses it as the
   GitHub Release notes.
4. Push `main`.
5. Push the tag `vX.Y.Z` that matches the version.
6. The publish job validates the tag against the pyproject version, builds
   the wheel and sdist, and uploads both with trusted publishing. A second
   job creates the GitHub Release.
7. Check the files on PyPI and their provenance at
   `https://pypi.org/integrity/bibliocanon/<version>/<file>/provenance`.
