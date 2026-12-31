# Changelog

All notable changes to bibliocanon are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.9.0] - 2026-12-31

### Added

- `SourceFailure` has a `failure_class`, one of the new `FailureClass`
  values (`not-configured`, `auth`, `rate-limit`, `quota`, `network`,
  `upstream`, `changed`, `not-found`, `bug`). Each class brings `owner`, a
  `FailureOwner` that says who can resolve the failure, and `next_action`,
  one sentence that says what to do next. `SourceFailure.of()` derives the
  class from the exception, and a failure stored before this change gets
  its class from its error type when it loads. The dashboard trace shows
  the class and the next action.
- A work has `article_kind`, the role of its text (`research`, `review`,
  `case-report`, `guideline`, `comment`, `letter`, `editorial`, `news`,
  `correction`, `other`), apart from its form in `type`. When a source
  only implies the kind from a generic type, the work carries
  `article_kind_approximate`. A kind that a source declares beats one
  that it only implies. Two declared kinds that differ are a conflict,
  except a letter against a comment, which is minor. OpenAlex `paratext`
  sets `is_paratext`. Rows stored without these fields still load.
- Two `FailureClass` values, `blocked` and `withheld`, with the owner
  `none`. `blocked` means the source answered a bot challenge instead of
  the record, as DBLP does on every request. `withheld` means the source
  holds the record and refuses to serve it to this client. Neither is a
  miss, so a retry does not help, and `next_action` sends the caller to
  another source.
- `Ask.identifier_used` names the identifier a source reached a requested
  identifier through, as the PMCID it looked up for a DOI. The dashboard
  trace shows the count. The value is stored in `asks.identifier_used` and
  comes back as `StoredAsk.identifier_used`.
- `responses.sha256`, the SHA-256 of each stored body as received, taken
  before compression, read back as `ResponseMeta.sha256`. A store made
  before these two columns existed gets them when it opens; its old rows
  keep NULL for the digest and `{}` for the routed identifiers.
- `bibliocanon-qa` and `bibliocanon` answer a mistyped flag or subcommand
  with the closest known one (`--fromat: did you mean --format?`). The
  suggestion comes from the parser that took part in the parse, so it never
  names a flag of another subcommand. The parser is
  `bibliocanon.cli_parser.ArgumentParser`, ported from fetchpdf.
- The opt-in work source `europepmc_fulltext` reads the JATS full text
  Europe PMC serves for an open access article. Name it in `sources` to ask
  it. It accepts DOIs and PMCIDs and looks a DOI up for its PMCID first;
  `Ask.identifier_used` names the PMCID. It adds what only the full text
  states: authors with their ORCID iDs, ROR affiliations, and the new
  `PersonRef.corresponding` flag, the reference list with DOIs, funding,
  and keywords. Title, dates, and abstract stay with the other sources. A
  document without a body is a `withheld` failure, never a cached absence.

### Changed

- `enrich_references_from_lines` reads the year and the title of an
  OpenAlex reference line with `bibliofabric.references.parse_citation`
  instead of two regular expressions. The year is the same as before. A
  title now comes from lines that print it before the year, which the old
  pattern never matched. The title is kept only when it reads as one, so a
  journal abbreviation or an "et al." never becomes a title.
- A DataCite relation becomes a link only when it says that the record is
  another version of the named work, material of it (`IsSupplementTo`,
  `IsPartOf`, `IsDescribedBy`, `IsDocumentedBy`, `IsSupplementedBy`,
  `HasPart`), or a citation of it. `IsDescribedBy` and `IsDocumentedBy` are
  now `supplement` links. `bibliocanon.links` holds the rule
  (`owned_relation`, `is_supplement_document`) and Dryad's
  (`dryad_owned_relation`).
- Resolving, harvesting, and fusion run their store access and computation
  on worker threads, so the event loop stays free. A resolve round is stored
  in one transaction, also when the task is cancelled. Do not await a resolve
  inside `Store.transaction()`: it waits forever for the lock that the
  transaction holds.
- `Store.what_if` with `canonical_ids` loads only the records that can share
  a cluster with those ids. 10 ids in a store of 20,000 records take 0.01 s,
  down from 5 s.
- `fuse_authors` finds authors by family name. A work with 500 authors in
  4 sources takes 0.02 s, down from 1.2 s.
- The resolver matches the requested identifiers against each captured
  response once, with a compiled prefix-trie regex, and drops the body
  text at once instead of keeping every lowercased body in memory. For
  1,000 identifiers the flush takes 0.11 s instead of 1.7 s; for 10,000,
  1.3 s instead of 204 s.

### Fixed

- A record a source withholds (`WithheldError`) counted as "not found" in
  the ISSN Portal, JUFO, OpenCitations and Europe PMC fetchers, so a later
  run reused it as a cached absence. It is now a `withheld` failure, and a
  failed ask is never reused.
- A bot challenge (`BlockedError`) counted as `changed`, which sent the
  caller to the maintainers. It is now `blocked`.
- A figshare "Journal contribution" that supplements another work was
  typed `article` with the kind `research`. It is now `other` with no
  article kind, and its `IsSupplementTo` link names the article it
  supplements.
- An unrelated deposit that `IsDerivedFrom` three papers linked each of
  them. A relation that names somebody's work about a record, such as
  `IsDerivedFrom`, `IsCompiledBy` or `Reviews`, links nothing now.
- BibTeX exports percent-encode braces, backslashes, and spaces in `doi` and
  `url` and drop control characters. A value from a source could close its
  field and add BibTeX of its own.

## [0.8.0] - 2026-12-20

### Added

- `authority()` takes a `check` that rejects values that cannot be right.
  A rejected value never becomes the canonical value; it stays in
  `FieldProvenance.rejected` with its reason, and `discrepancies()` lists
  it at conflict level with the reason in `Discrepancy.rejected`. The
  correction drafts name the reason.
- Venue and organization `country` reject codes outside ISO 3166-1, such
  as the ISSN Portal's `II`. Venue `homepage` rejects Google Books pages,
  library catalogue links (OCLC FirstSearch, WorldCat, EBSCO), and
  link-resolver addresses.

### Changed

- `vocab.country_of()` returns `None` for a two-letter code that ISO
  3166-1 does not assign.
- `vocab.country_of()` reads the ISO 3166 country names that DOAJ prints,
  such as "Trinidad and Tobago", "Côte d'Ivoire", and "Brunei Darussalam".

## [0.7.4] - 2026-12-20

### Changed

- `compare_urls` counts two hosts of one site as a minor difference, not a
  conflict: `link.springer.com` and `springer.com` name one site. The new
  `rules.site_key()` maps a host to its site. A journal homepage, an
  organization website, and a project URL all use this comparison.

## [0.7.3] - 2026-12-20

### Added

- `CORRECTIONS` has a JUFO channel: the Publication Forum takes
  corrections to a channel's information as a change proposal in the JUFO
  portal. Disagreements where JUFO dissents now carry a `fix_at` entry.

## [0.7.2] - 2026-12-20

### Fixed

- The JUFO adapter reports `country` as an ISO 3166-1 alpha-2 code. JUFO
  prints country names such as "UNITED STATES", which disagreed with every
  other source's code. A name it cannot map, such as "INTERNATIONAL",
  leaves `country` empty. The new `vocab.country_of()` does the mapping.
- A JUFO search hit no longer reports its JUFO portal link as the journal
  homepage.

## [0.7.1] - 2026-12-20

### Changed

- `correction_payload()` writes drafts a person can send: prices read as
  "4,170 USD", booleans as "yes" or "no", sources by their display names,
  fields in words ("whether DOAJ lists the journal"), and the entity by its
  name and identifier ("Materials Today Advances (ISSN-L 2590-0498)")
  instead of raw JSON and the internal `urn:biblio` id.

## [0.7.0] - 2026-12-20

### Added

- OpenAlex topic enrichment: `bibliocanon.ontology` (re-exported from
  `bibliocanon` with `resolve_topics_ols()`, `ResolvedTerm`, and
  `DEFAULT_OLS_ONTOLOGIES`) resolves controlled-vocabulary topics to IRIs
  and labels through the OLS client (BC-71).
- OpenAlex work enrichment helpers (re-exported from `bibliocanon`):
  `enrich_references_from_lines()` fills missing DOI, raw string, year, and
  title values on reference entries from OpenAlex `reference_lines`, and
  `classify_text_aboutness()` classifies text with the OpenAlex `/text`
  endpoint, both strictly opt-in (BC-72).
- CERIF project adapter that maps `cerif:Project` records to
  `ProjectFacts` (BC-73).
- Thirteen opt-in bibliofabric sources and adapters across works, persons,
  organizations, and venues: `openapc`, `jufo`, `jct`, `pubmed`, `icite`,
  `rxiv`, `dblp`, `zenodo`, `semanticscholar`, `viaf`, `lobidgnd`, `gleif`,
  and `re3data` (BC-74). `Canon.resolve()` stays fast by default; opt-in
  sources are enabled per source spec.
- Offline QA tooling with the `bibliocanon-qa` entry point:
  `bibliocanon.dedup` (DuckDB-backed duplicate-candidate finder with
  optional Splink scoring behind the `splink` extra, `DuplicateCandidate`,
  BC-76), `bibliocanon.benchmarks` (offline matching benchmark harness with
  explicit license checks, BC-77), and `bibliocanon.trust` (TruthFinder
  style per-field source trust report, BC-78).
- Dashboard OpenAlex surface (BC-75): `/api/openalex/rate-limit` for the
  daily budget, `/api/openalex/query` and `/api/openalex/translate` for
  OQL and OQO queries, and `/api/openalex/pdf-links` listing works with an
  open copy via the typed `has_content.pdf` filter; the dashboard floor
  rises to `bibliofabric>=0.25.0`.

## [0.6.0] - 2026-12-20

### Added

- Configurable person-name matching module (`bibliocanon.person_match`,
  re-exported from `bibliocanon`) with `PersonMatchPolicy` (including
  `balanced()`, `strict()`, and `permissive()` presets plus JSON
  round-tripping), `PersonCandidate`, `PersonMatch`, `PersonAggregate`,
  `match_person()`, `score_person_pair()`, and
  `aggregate_person_matches()`.
- Fixes the seven name-matching faults that surfaced in downstream
  author-identity work:
  - Romanized Family-Given order: a dedicated `name-reversed` rung queues
    such a match for review unless `balanced()` corroborates it.
  - `fold_text()` and `norm_text()` strip diacritics only from Latin,
    Greek, and Cyrillic bases and keep Han, NFC-composed Hangul, Japanese
    kana voicing marks, Arabic, Devanagari, Thai, and Hebrew intact,
    where comparison previously collapsed those scripts to empty strings.
  - Vietnamese `Đ`/`đ` and other non-decomposing Latin letters (`ø`, `ł`,
    `ß`, `æ`, `œ`, `ð`, `þ`, `ı`, `ħ`, `ŧ`, `ŋ`, `ƒ`, `ĳ`) are
    transliterated before comparison.
  - Hyphenated versus joined given names (`"Wei-Ming"` versus
    `"Weiming"`) through the `name-joined-given` rung.
  - Expanded surname guard tables for Chinese, Korean, Vietnamese, Han
    script, and Hangul names (removing the `"zhuy"` typo), particle-aware
    prefix skipping so that Dutch `"van Erp"` is not guarded by `"van"`,
    and opt-in given-as-surname checking.
  - Length-aware fuzzy thresholds: `indel_ratio()` (pure Python) scales
    the Levenshtein InDel floor to surname length, 2 to 5+ characters,
    requires matching first initials, and checks full-given conflicts on
    the `name-initials` rung.
  - A dedicated `mononym-exact` rung that by default never matches a
    mononym against a person with a full name, and normalization of
    Malay, Indonesian, Arabic, and Tamil patronymic connectors (`binti`,
    `binte`, `bt`, `bin`, `ibn`, `ibnu`, `anak`, `a/l`, `a/p`, `s/o`,
    `d/o`, `w/o`) with gender-conflict protection.
- Documented `bibliocanon.person_match` in `docs/reference.md`.

### Changed

- Added a dependabot ignore rule for `typescript` `semver-major`
  updates in `.github/dependabot.yml` (keeping TypeScript on 5.x until
  `openapi-typescript` supports TypeScript 7).

## [0.5.0] - 2026-12-19

### Added

- `to_parquet(entities)` writes fused entities of any kind as one Apache
  Parquet file: one row per entity with its identifiers as `scheme`/
  `value` pairs and the full entity as a JSON `payload` column. It needs
  the new `parquet` extra (`pyarrow`), imported lazily with a clear
  error when the extra is not installed.
- Venues whose fused `has_apc` is false while a source lists APC prices
  are reported as one `has_apc.apc_prices` discrepancy, so DOAJ's
  diamond flag is read next to the OpenAlex price it contradicts.
- `AffiliationSuggestion` and async `suggest_affiliation_rors()` (plus
  `Canon.suggest_affiliation_rors()`) query ROR's `match_affiliation`
  for unlinked `OrgRef` entries, returning chosen, provenance-marked
  suggestions without mutating fused fields.
- Opt-in offline Retraction Watch adapter and source
  (`adapters/work/retraction_watch.py`, `retraction_watch_source`,
  registered in `rules.py` and `CORRECTIONS`). Filters strictly to
  `retraction_nature == "Retraction"` and validates DOIs via `Pid.of`.
- `check_work_references()` (plus `Canon.check_references()`) wraps
  `bibliofabric.references.check_references`, mapping major/not-found
  issues to `ConflictLevel.CONFLICT` and minor issues to `MINOR` while
  keeping transport errors distinct.
- Registered `@as_record.register(Work)` and `@as_venue.register(Venue)`
  so fused entities work directly with `bibliofabric.export` writers.
- `pid_for()` now recognizes `raid.org` and `raid.org.au` project URLs.
- Added unit and conformance tests for arXiv, Wikidata, and RAiD
  adapters, multi-page OAI harvest `response_id` attribution,
  `to_csl_json` validated against the vendored `csl-data.json` schema,
  and SKG-IF 1.1.0 output across all five entity kinds.
- Dashboard: `GET /api/jobs` listing, `GET /api/canon/records` search
  endpoint, optional `limit`/`offset` pagination on run detail,
  `GET /api/canon/aggregates` via read-only DuckDB `ATTACH`, HTTP
  `SqliteCache` with cache-hit tracking, RAiD/award identifier
  detection, retention limits and SQLite compaction, `httpx2` and offline
  `schemathesis` property tests.

### Changed

- `SKG_IF_CONTEXT` is pinned to
  `https://w3id.org/skg-if/context/1.1.0/skg-if.json`.
- `Store.add_response` and `Store.add_records` accept keyword-only
  `commit=True`; `Store.transaction()` wraps atomic writes. `Resolver`
  buffers responses during network I/O and flushes once per round so
  SQLite write locks are no longer held across HTTP calls.
- Dashboard security: global `X-Frame-Options: DENY`,
  `Content-Security-Policy: frame-ancestors 'none'`, and
  `X-Content-Type-Options: nosniff` headers; DNS-pinning
  `SafeNetworkBackend` and `SafeOaiHttpClient` prevent DNS rebinding on
  OAI checks and harvests.
- Dashboard backend offloads blocking store/cache calls to threads with
  a dedicated `CanonService._db_lock`, caps concurrent canon jobs at 8
  (HTTP 429), and bounds `offset` query params to prevent SQLite integer
  overflows.
- Dashboard frontend: ARIA table/menu structure with arrow-key navigation
  and focus restoration, neutral disabled buttons, `SettingInput` ARIA
  forwarding, responsive `InspectorPanel` and `TopBar`, compact
  `SourceChip` in `UnionMatrix`, Montserrat font assets removed,
  `DataTable` row class preservation, optional blank `string_list`
  params, `CopyButton` timer cleanup and state parity, shared
  `RelativeTime` timer, `<TabGroup>` scoped IDs, and multi-record
  switching in `RecordInspector`/`SourcesTab`.

### Fixed

- Per-call `_RunState` isolates concurrent `Resolver` runs.
- `Resolver._Capture` matches decoded request URLs for non-2xx
  responses. `harvest()` tracks `Identify`'s response id explicitly,
  and `get_records()` supports `store=` and `client=`.
- `Store._migrate()` gates the `responses.size` backfill to legacy
  schema migration only.
- Wikidata person SPARQL asks validate GND shapes and QIDs, chunk
  `VALUES`, escape literals, and isolate per-chunk errors.
- Project sources map `fundref:`/`ror:` pids in OpenAlex and filter per
  variant in OpenAIRE.
- Fusion and adapter fixes: pairwise `compare_text`, `VenueRef.issn_l`
  in `compare_venues`, funder-aware award matching in `fuse_funding`,
  `dx`/`hx.doi.org` normalization in `url_key`, name-only investigator/
  participant merging, BCP-47 subtag splitting and expanded ISO 639-2
  table, SPDX license representative preference, empty venue refs in
  DataCite/OpenAIRE, DataCite organizational creators and rights order,
  Crossref primary URL and `host`/`host_org`, OAI blank keywords /
  `PROCEEDINGS_ARTICLE` / `is_oa`, guarded ASCII `int()` parses and
  non-overwriting ORCID DOIs, numeric OpenAlex funder Crossref IDs,
  tightened `split_acronyms`, and raw organization domain keys.
- `bibliocanon.export.to_bibtex` / `to_bibtex_many` escape `\`, `^`,
  `~` cleanly while keeping `doi`/`url` verbatim, deduplicate colliding
  cite keys with bijective base-26 suffixes, NFKD-fold title words,
  brace single-part authors, fall back to `issns[0]`, and normalize
  en-dashes in pages.
- Dashboard: truthful `cached` flag on resolved and harvested asks,
  `Job._notify_tasks` leak fixed, structural exchange matching in
  `runner.py`, and `index.html`/`package.json`/`tsconfig*.json` added to
  frontend rebuild detection.

## [0.4.2] - 2026-12-19

### Fixed

- UKRI projects resolve again. UKRI retired the Gateway to Research GTR-2
  API in December 2026, and every request to it answers HTTP 410. The UKRI
  project source now searches the GTR-3 awards (`client.v3.awards`) by
  grant reference and maps the award record to project facts.

## [0.4.1] - 2026-12-18

### Fixed

- `apply_pins` validates a source pin's value against the field's
  annotation, like an explicit value. Before, a source pin on a structured
  field such as a venue's `apc` stored the plain dict from provenance, and
  reading the entity raised `AttributeError`.

## [0.4.0] - 2026-12-18

### Added

- Correction channels for Europe PMC, OpenCitations, the ISSN Portal,
  DOAJ, NIH RePORTER, UKRI Gateway to Research, and NSF awards.
  `Correction.format` names the payload shape each channel takes.
- `correction_payload()` renders a discrepancy as the payload its channel
  takes: a ROR curation issue, a QuickStatements edit with a `stated in`
  reference, a four-part OpenAlex ticket, or a short paragraph.
- `bibliocanon.edges` merges citation-edge claims from several sources and
  rolls them up over version groups; `bibliocanon.versions` builds version
  groups from `VERSION` cluster links; `bibliocanon.topics` groups topics
  across schemes and computes association measures. These modules come
  from journal-browser's prototypes.
- `doi_map()` in the OpenAlex work adapter maps OpenAlex work ids to DOIs
  in batches of 100.
- `harvest()` takes `client=`, a ready client or a factory, and
  `Canon.harvest` passes the `oai` entry of its `clients` mapping, so the
  OAI-PMH harvest takes injected clients like every other source.
- The store keeps the failures of each ask: fetch errors, adapter
  failures, and non-fatal notes. `StoredAsk.failures` returns them, and an
  answer served from the store reports the same notes as when it was
  fresh. Stores made by older versions gain the column on open.

## [0.3.2] - 2026-12-18

### Added

- The OpenAlex work adapter emits a `related` link for each entry of
  `related_works` (#5).
- `Fetched.warnings` carries non-fatal failures: the source answered, but
  part of its answer failed. The resolver reports each one as a
  `SourceFailure` and keeps the records.

### Fixed

- The resolver removes its response capture listener after each ask. A
  client passed through `clients=` and reused across asks stored every
  response again on each later ask.
- The DOI registration-agency lookup uses an injected `doi.org` client
  instead of always building its own.
- Works looked up by Wikidata QID are found again. Since the May 2025
  Wikidata graph split, scholarly articles live on
  `query-scholarly.wikidata.org`, and the work source now queries that
  endpoint.
- The ISSN Portal source treats only a 404 as "no record". Transport,
  authentication, and server errors now surface as source failures instead
  of looking like missing data.
- The OpenCitations work source asks both Index routes concurrently and
  reports a failed route as a non-fatal note instead of logging it only.
- Followed fields, such as `source_type`, now get a provenance entry.
- A field that only barred sources state now gets a provenance entry with
  an empty `chosen` list. When those values differ, the field shows up as
  a conflict in `discrepancies()`.

### Changed

- Requires `bibliofabric>=0.20.0` and `pydantic>=2.10.0`. Pydantic 2.9
  cannot build the record models.

## [0.3.1] - 2026-12-15

### Added

- `Store.keys_linking(pid, kind=..., entity=...)` returns the keys of the
  stored records whose links carry `pid`, optionally only through links of
  one kind (for example `LinkKind.VERSION`) and only for one entity kind.
  Callers no longer need the store's private SQLite handle to find the
  other versions of a work.

## [0.3.0] - 2026-12-15

### Added

- `Resolver` and `Canon` accept `clients`, a mapping from source name to a
  bibliofabric client or a zero-arg client factory. Use it for a per-user
  API key, a response listener, or one shared paced client between runs.
  The resolver never closes an injected client; factory-built and default
  clients are built and closed per ask, as before (#4).

### Fixed

- The Europe PMC work source fetches DOIs in OR-query chunks (15 per
  request, 25 results per page) instead of one search per DOI, and matches
  the answers back to the requested DOIs by their normalized value (#1).
- The resolver's timeout now limits each HTTP request instead of a
  source's whole batch, so one slow request fails only its own
  identifiers (#1).
- A failed doi.org agency lookup retries twice with a short backoff, and
  `Resolution` reports the degraded routing as `routing="all-sources"`
  with the error in `routing_error`, instead of failing silently (#2).
- Round 2 of the resolver no longer re-asks a source for identifiers that
  the source's own records already hold (#3).

### Changed

- Requires bibliofabric 0.19.0, whose OpenAIRE client sends DOI lookups
  over `pids.value`, so OpenAIRE answers DOI asks again after the Graph v4
  filter rename.
- The test suite matches bibliofabric 0.19: the Crossref adapter tests
  unwrap single-work fixtures through the singleton route, and the NSF
  not-found fixture answers the empty `response.award` envelope the API
  really sends.

## [0.2.0] - 2026-12-11

### Added

- `metadata_prefix="oai_cerif_openaire"` in `Canon.harvest`, `harvest`, and
  `get_records`: OpenAIRE CERIF-XML records (Dutch CRIS repositories such as
  Pure) map to works with structured authors, ORCID iDs, affiliations,
  venue with ISSNs, volume, issue, pages, publisher, funding, COAR types
  and access rights, and DOI/handle/PMCID identifiers. Person and
  organization-unit records map to person and organization records;
  project records are skipped with a log line. `oai_dc` stays the default.

### Changed

- Requires bibliofabric 0.18.0 or later, which parses CERIF-XML.

## [0.1.0] - 2026-12-11

### Added

- First release on PyPI. `Canon` resolves works, persons, organizations
  (funders included), venues, and projects through bibliofabric clients and
  fuses their records into typed canonical records with per-field
  provenance.
- Lookup by DOI, PMID, PMCID, arXiv id, OpenAlex id, Wikidata item, ORCID iD,
  ROR id, Funder Registry DOI, ISSN, ISSN-L, and `award:<FUNDER>/<CODE>`.
- `Canon.discrepancies` lists every disagreement between sources with the
  place to report a correction upstream.
- `Store` keeps raw response bodies in SQLite, so that you can fuse again
  offline.
- Curation: dismissals, pinned values, comparison-only sources,
  `allowed_licenses`, and policy previews (`Store.fuse(policy=...)`).
- `Canon.harvest` maps a bounded OAI-PMH harvest (`oai_dc`) to works.
- Exports to BibTeX, CSL-JSON, and SKG-IF JSON-LD.
