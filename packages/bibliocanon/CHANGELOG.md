# Changelog

All notable changes to bibliocanon are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
