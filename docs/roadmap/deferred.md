---
title: "Deferred work"
---

# Deferred work

The December 2026 code review found the gaps listed below, grouped by
package. Each entry names the file that carries the gap and what remains. An
entry leaves this page only when it is done.

## bibliocanon (`packages/bibliocanon`)

| Item | Gap |
|---|---|
| Ask response ids | `resolver.py:153-157`: when no stored body names the pid, `response_ids_for` attaches every response of the round to the ask row, so `not_found` rows of per-pid sources grow with the batch. |
| Text comparator | `rules.py:64-72`: `compare_text` compares only the first value against the rest with a bare prefix match, so `"cat"` agrees with `"caterpillar"` and a conflict between later values is missed. |
| Venue comparator | `work.py:104-117`: `compare_venues` ignores `VenueRef.issn_l`, so a venue that carries only an ISSN-L compares by name alone. |
| Correction channels | `discrepancies.py:36-55`: the `CORRECTIONS` table lacks europepmc, opencitations, issn, doaj, nihreporter, ukrigtr, and nsfawards. |
| Project funder fetch | `sources/project.py:69-90` and `107-139`: the OpenAlex fetch returns nothing for an award pid whose funder is outside `FUNDERS`, even when the pid carries `fundref:`, and the OpenAIRE fetch stops at the first non-empty page before the funder filter runs. |
| Investigator dedup | `project.py:394-395`: `investigators` and `participants` union on `person_key` and `org_key`, so an entry with an ORCID or ROR and a name-only entry for the same person or organization both survive. |
| Location URL key | `rules.py:136-140`: `url_key` treats `dx.doi.org/...` and `doi.org/...` as different keys, so the same link survives fusion twice. |
| Funding award codes | `work.py:475` (`fuse_funding`): NIH award strings keep their program suffixes because `fuse_funding` keys on the `award_key` of the raw award string instead of the `award_code` form that the pid path uses. |
| Language mapping | `vocab.py:116-126`: `language_of` drops BCP-47 subtags (`en-US` maps to nothing) and covers only about 14 ISO 639-2 codes. |
| License family pick | `vocab.py:221-234`: `location_license` returns the first license of a family instead of preferring one that carries an SPDX id. |
| DataCite creators and rights | `adapters/work/datacite.py:211-262`: `split_name` runs on organizational creator names, `info:eu-repo/semantics/...` strings are treated as licenses, and `rightsUri` is tried only when the earlier fields are empty. |
| Crossref locations | `adapters/work/crossref.py:218-256`: every location, reader links included, is marked `primary=True`, and the publisher lands in `Location.host`. |
| OAI keywords | `adapters/work/oai.py:292-306`: a blank `dc:subject` contributes an empty keyword because `_split_keywords("")` returns `[""]`. |
| OAI work types | `adapters/work/oai.py` maps the DRIVER label `conferenceobject` to `PROCEEDINGS` while `adapters/work/openaire.py` maps the same label to `PROCEEDINGS_ARTICLE`, and OAI locations never set `is_oa` even when the record declares open access. |
| ORCID guards | `adapters/person/orcid.py`: fuzzy dates reach `int()` unguarded, and a malformed later external id can overwrite a valid DOI with `None`. |
| OpenAlex funder ids | `adapters/organization/openalex.py:164`: bare numeric `ids.crossref` values without the `10.13039/` prefix are dropped instead of read as FundRef ids. |
| Acronym split | `organization.py:81-84`: every single-word string counts as an acronym, so a long legal name such as `Bundesministerium` lands in the acronym bucket. |
| Domain keys | `organization.py:105`: `domains` unions on `text_key`, which strips dots, so distinct domains such as `a-b.nl` and `a.b.nl` collide. |
| Client reuse | Without `clients=`, every ask still builds a fresh default client through `spec.client()` (`resolver.py:273-280`), resetting its rate limiter between asks. `Canon` and `Resolver` accept `clients=` (a ready client or a zero-arg factory per source, the agency lookup included through the `doi.org` key), and bibliofabric 0.19 clients carry `add_response_listener`. |
| OpenCitations calls | `sources/work.py:129-165`: citations and references are fetched one after another per DOI instead of together. |
| Wikidata SPARQL | `sources/person.py:172-213`: one failing scheme aborts the whole gather because `run()` has no per-scheme error handling, VALUES lists are not chunked, and pid values reach the query unescaped. |
| Resolver concurrency | `resolver.py:549`: `_asks` is per-instance mutable state, so concurrent `resolve()` calls on one `Resolver` overwrite each other's traces. |
| BibTeX output | `export.py:120-181`: `issn` reads only `venue.issn_l`, `year` has no `published_print` fallback, `_cite_key` picks its title word without NFKD folding, and `\`, `~`, and `^` pass through unescaped. |
| Affiliation linking | Raw affiliation to ROR linking: the starting points are S2AFF (Apache-2.0) and dataesr/affiliation-matcher (MIT); the work belongs in bibliocanon. |
| MCP server | An MCP server over bibliocanon is out of scope, by decision of 12 December 2026. |

## Dashboard backend (`packages/dashboard`)

| Item | Gap |
|---|---|
| Long write transactions | `bibliocanon/store.py` inserts responses and asks without committing until the end of a run (`resolver.py:562-566`), so a concurrent writer on the dashboard's second connection can hit `database is locked` after the 5 s busy timeout. |
| Event loop blocking | `routes/canon.py` and `routes/cache.py`: the read routes run SQLite, zlib, and pydantic work inline on the event loop; only what-if and exports move to a worker thread. |
| Job registry | `jobs.py` and `routes/jobs.py`: there is no job listing endpoint, finished jobs are pruned only when the next job starts, and concurrent canon jobs are uncapped. |
| Cache housekeeping | `cache.py`: clearing runs no `VACUUM` or `wal_checkpoint`, there is no size or age retention, and every run row, including a full cache hit, stores a fresh compressed `inline_items` blob. |
| Exchange linking | `runner.py:719-731`: `_fresh_item` links an item to its HTTP exchange by raw byte substring of the item key with a last-exchange fallback, which mislinks on short numeric keys. |
| Stored records | `routes/canon.py`: stored records are reachable only by exact key within a run; no endpoint lists or searches everything in `canon.sqlite`. |
| Run detail size | `routes/canon.py:93` and `canon.py:951`: `GET /api/canon/runs/{run_id}` returns entities, agreement, and coverage in one unpaginated payload. |
| Identifier detection | `routes/identify.py`: `detect()` has no RAiD or award patterns. |
| Rebuild detection | `cli.py:150-165`: the staleness check misses `frontend/index.html`, `frontend/package.json`, `tsconfig*.json`, and `frontend/public/`. |
| Client pooling | `canon.py:827-834` and `canon.py:883-889`: every canon job builds a bare `Canon` and passes no `clients=`, so each job opens fresh default clients and its rate limiters start from zero. `Canon` and `Resolver` accept shared injected clients; the dashboard does not pass any yet. |
| Cached flag | `canon.py:1137` and `canon.py:908`: a multi-round source reports `cached=False` when one round used the cache, and harvest resolutions store `asks: []`, so harvest sources always report `cached=False`. |

## Dashboard frontend (`packages/dashboard/frontend`)

| Item | Gap |
|---|---|
| Settings input wiring | `src/pages/settings/Settings.tsx:335-348`: `SettingInput` does not accept the `id` and `aria-describedby` that `Field` clones onto its child, so clicking the label does not focus the input and hints and errors go unannounced. |
| ARIA structure | `src/pages/canon/components/FieldsTab.tsx:128`, `src/components/ComparisonPanel.tsx:97`, and `src/components/TraceWaterfall.tsx:40` declare `role="table"` without complete row and cell hierarchies, the download and column menus keep `role="menu"` without arrow-key focus management, and `src/components/Button.tsx:30` keeps `disabled:pointer-events-none`, which defeats the `not-allowed` cursor. |
| Overflow leftovers | `src/components/UnionMatrix.tsx:30-31` renders full source titles inside `w-14` column headers instead of the two-letter codes, and `src/components/InspectorPanel.tsx:26` picks `show()` or `showModal()` from the desktop breakpoint only when `open` changes, so resizing the window while the panel is open never moves it between the two modes. |
| TopBar reflow | `src/components/TopBar.tsx:29`: the single-row `h-12` header has no reflow below desktop widths; only the search field shrinks. |
| Font payload | `src/main.tsx:5-6`: the Montserrat 600 and 700 imports still ship 20 subset font files in `static/assets/`. |
| Clickable row class | `src/components/DataTable.tsx:96` discards a caller's `className` on clickable rows. |
| Optional list params | `src/lib/params.ts:102-108` rejects a whitespace-only optional list as required. |
| CopyButton timer | `src/components/CopyButton.tsx` never clears its timer and reads a ref during render. |
| RelativeTime interval | `src/components/RelativeTime.tsx:15` starts a 30-second interval per instance. |
| Tab DOM ids | `src/components/Tabs.tsx:82` builds global `tab-<id>` DOM ids that collide when two tab sets mount. |
| Multi-record sources | `src/pages/canon/CanonEntity.tsx:219` and `src/pages/canon/components/SourcesTab.tsx:49` open only the first record of a multi-record source. |
