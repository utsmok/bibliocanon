# Changelog

All notable changes to bibliocanon are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `to_parquet(entities)` writes fused entities of any kind as one Apache
  Parquet file: one row per entity with its identifiers as `scheme`/
  `value` pairs and the full entity as a JSON `payload` column. It needs
  the new `parquet` extra (`pyarrow`), imported lazily with a clear
  error when the extra is not installed.
- Venues whose fused `has_apc` is false while a source lists APC prices
  are reported as one `has_apc.apc_prices` discrepancy, so DOAJ's
  diamond flag is read next to the OpenAlex price it contradicts.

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
