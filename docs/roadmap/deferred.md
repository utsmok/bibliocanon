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
| Ask response ids | `resolver.py:124-128`: when no stored body names the pid, `response_ids_for` attaches every response of the round to the ask row, so `not_found` rows of per-pid sources grow with the batch. |
| Text comparator | `rules.py:62-80`: `compare_text` compares only the first value against the rest with a bare prefix match, so `"cat"` agrees with `"caterpillar"` and a conflict between later values is missed. |
| Venue comparator | `work.py:104-117`: `compare_venues` ignores `VenueRef.issn_l`, so a venue that carries only an ISSN-L compares by name alone. |
| Correction channels | `discrepancies.py:36-63`: the `CORRECTIONS` table lacks europepmc, opencitations, issn, doaj, nihreporter, ukrigtr, and nsfawards. |
| Followed fields | `fusion.py:424-443`: fields fused by `follows` receive no `FieldProvenance` entry, so they stay invisible in provenance and discrepancy views. |
| Project funder fetch | `sources/project.py:108-132`: the OpenAlex fetch returns nothing for an award pid whose funder is outside `FUNDERS`, even when the pid carries `fundref:`, and the OpenAIRE fetch stops at the first non-empty page before the funder filter runs. |
| Investigator dedup | `project.py:394-395`: `investigators` and `participants` union on `person_key` and `org_key`, so an entry with an ORCID or ROR and a name-only entry for the same person or organization both survive. |
| Location URL key | `rules.py:243-247`: `url_key` treats `dx.doi.org/...` and `doi.org/...` as different keys, so the same link survives fusion twice. |
| Funding award codes | `work.py` (`fuse_funding`): NIH award strings keep their program suffixes because `fuse_funding` keys on the raw award value instead of the `award_code` normalization that `project.py` uses. |
| Language mapping | `vocab.py:116-125`: `language_of` drops BCP-47 subtags (`en-US` maps to nothing) and covers only about 14 ISO 639-2 codes. |
| License family pick | `vocab.py:246-259`: `location_license` returns the first license of a family instead of preferring one that carries an SPDX id. |
| Empty venue refs | `adapters/work/datacite.py` and `adapters/work/openaire.py`: a container with only volume, issue, or pages still yields `VenueRef(name=None, issns=[])`, which can override a real venue during fusion. |
| DataCite creators and rights | `adapters/work/datacite.py:226-264`: `split_name` runs on organizational creator names, `info:eu-repo/semantics/...` strings are treated as licenses, and `rightsUri` is tried only when the earlier fields are empty. |
| Crossref locations | `adapters/work/crossref.py:220-249`: every location, reader links included, is marked `primary=True`, and the publisher lands in `Location.host`. |
| OAI keywords | `adapters/work/oai.py:292-306`: a blank `dc:subject` contributes an empty keyword because `_split_keywords("")` returns `[""]`. |
| OAI work types | `adapters/work/oai.py` maps the DRIVER label `conferenceobject` to `PROCEEDINGS` while `adapters/work/openaire.py` maps the same label to `PROCEEDINGS_ARTICLE`, and OAI locations never set `is_oa` even when the record declares open access. |
| ORCID guards | `adapters/person/orcid.py`: fuzzy dates reach `int()` unguarded, and a malformed later external id can overwrite a valid DOI with `None`. |
| OpenAlex funder ids | `adapters/organization/openalex.py:164`: bare numeric `ids.crossref` values without the `10.13039/` prefix are dropped instead of read as FundRef ids. |
| Acronym split | `organization.py:81-84`: every single-word string counts as an acronym, so a long legal name such as `Bundesministerium` lands in the acronym bucket. |
| Domain keys | `organization.py:105`: `domains` unions on `text_key`, which strips dots, so distinct domains such as `a-b.nl` and `a.b.nl` collide. |
| Client reuse | `resolver.py:206`: every source in every round opens and closes a fresh HTTP client, resetting its rate limiter; `Resolver` and `Canon` accept no client factory or pool. |
| OpenCitations calls | `sources/work.py:109-123`: citations and references are fetched one after another per DOI instead of together. |
| Wikidata SPARQL | `sources/person.py:167-201`: one failing scheme aborts the whole gather because `run()` has no per-scheme error handling, VALUES lists are not chunked, and pid values reach the query unescaped. |
| Resolver concurrency | `resolver.py:465`: `_asks` is per-instance mutable state, so concurrent `resolve()` calls on one `Resolver` overwrite each other's traces. |
| BibTeX output | `export.py:120-176`: `issn` reads only `venue.issn_l`, `year` has no `published_print` fallback, `_cite_key` picks its title word without NFKD folding, and `\`, `~`, and `^` pass through unescaped. |

## Dashboard backend (`packages/dashboard`)

| Item | Gap |
|---|---|
| Long write transactions | `bibliocanon/store.py` inserts responses and asks without committing until the end of a run (`resolver.py:470-498`), so a concurrent writer on the dashboard's second connection can hit `database is locked` after the 5 s busy timeout. |
| Event loop blocking | `routes/canon.py` and `routes/cache.py`: the read routes run SQLite, zlib, and pydantic work inline on the event loop; only what-if and exports move to a worker thread. |
| Job registry | `jobs.py` and `routes/jobs.py`: there is no job listing endpoint, finished jobs are pruned only when the next job starts, and concurrent canon jobs are uncapped. |
| Cache housekeeping | `cache.py`: clearing runs no `VACUUM` or `wal_checkpoint`, there is no size or age retention, and every run row, including a full cache hit, stores a fresh compressed `inline_items` blob. |
| Exchange linking | `runner.py:719-731`: `_fresh_item` links an item to its HTTP exchange by raw byte substring of the item key with a last-exchange fallback, which mislinks on short numeric keys. |
| Stored records | `routes/canon.py`: stored records are reachable only by exact key within a run; no endpoint lists or searches everything in `canon.sqlite`. |
| Run detail size | `routes/canon.py:93` and `canon.py:951`: `GET /api/canon/runs/{run_id}` returns entities, agreement, and coverage in one unpaginated payload. |
| Identifier detection | `routes/identify.py`: `detect()` has no RAiD or award patterns. |
| Rebuild detection | `cli.py:150-165`: the staleness check misses `frontend/index.html`, `frontend/package.json`, `tsconfig*.json`, and `frontend/public/`. |
| Client pooling | `canon.py` and `resolver.py`: each job builds a new `Canon`, and each source in each round opens a fresh HTTP client, so rate limiter state resets between jobs; neither class accepts a client factory or pool. |
| Cached flag | `canon.py:1137` and `canon.py:908`: a multi-round source reports `cached=False` when one round used the cache, and harvest resolutions store `asks: []`, so harvest sources always report `cached=False`. |
| Site pages | `mkdocs.yml`: the site has no pages for the dashboard. |

## Dashboard frontend (`packages/dashboard/frontend`)

| Item | Gap |
|---|---|
| Settings input wiring | `src/pages/settings/Settings.tsx:335-348`: `SettingInput` does not accept the `id` and `aria-describedby` that `Field` clones onto its child, so clicking the label does not focus the input and hints and errors go unannounced. |
| ARIA structure | `src/pages/canon/components/FieldsTab.tsx:128`, `src/components/ComparisonPanel.tsx:97`, and `src/components/TraceWaterfall.tsx:40` declare `role="table"` without complete row and cell hierarchies, the download and column menus keep `role="menu"` without arrow-key focus management, and `src/components/Button.tsx:30` keeps `disabled:pointer-events-none`, which defeats the `not-allowed` cursor. |
| Overflow leftovers | `src/components/UnionMatrix.tsx:31` renders full source titles inside `w-14` column headers instead of the two-letter codes, and `src/components/InspectorPanel.tsx:22-33` calls `show()` or `showModal()` without a `dialog.open` guard and never re-checks the desktop breakpoint while open. |
| TopBar reflow | `src/components/TopBar.tsx:29`: the single-row `h-12` header has no reflow below desktop widths; only the search field shrinks. |
| Font payload | `src/main.tsx:5-6`: the Montserrat 600 and 700 imports still ship 20 subset font files in `static/assets/`. |
| Clickable row class | `src/components/DataTable.tsx:96` discards a caller's `className` on clickable rows. |
| Optional list params | `src/lib/params.ts:102-108` rejects a whitespace-only optional list as required. |
| CopyButton timer | `src/components/CopyButton.tsx` never clears its timer and reads a ref during render. |
| RelativeTime interval | `src/components/RelativeTime.tsx:15` starts a 30-second interval per instance. |
| Tab DOM ids | `src/components/Tabs.tsx:82` builds global `tab-<id>` DOM ids that collide when two tab sets mount. |
| Multi-record sources | `src/pages/canon/CanonEntity.tsx:219` and `src/pages/canon/components/SourcesTab.tsx:49` open only the first record of a multi-record source. |
