---
title: "Canonical entity fusion architecture"
---

# Canonical entity fusion architecture

`bibliocanon` is an entity-resolution and fusion library layered above
`bibliofabric`. The first version lives in `packages/bibliocanon`, and
[the design page](../design.md) describes what it builds, the lab trial behind
each rule, and where it departs from this page. The sections below define the
target architecture.

## Design patterns from scholarly knowledge graphs

The design takes the following patterns from major scholarly knowledge graphs
and avoids the pitfall listed with each. The library runs locally and needs no
Spark cluster or RDF triplestore.

| System | Pattern adopted | Pitfall avoided |
|---|---|---|
| OpenAIRE Graph | Multi-stage deduplication (blocking, then similarity, then transitive closure) with explicit per-assertion provenance and trust scores (`0.0 to 1.0`). | Heavy Hadoop and Spark batch coupling; the library must serve both on-demand single-entity lookups (async) and local batch pipelines. |
| OpenAlex | Flat canonical Pydantic models built on ROR, ORCID, ISSN-L, and DOI identifiers; CC0 openness. | Silent winner-takes-all overwrites where callers cannot inspect which source supplied a field, or when. |
| OpenCitations Meta (OMID) | Internal stable IDs decoupled from external PIDs, plus versioned provenance snapshots. | Triplestore and Blazegraph operational overhead; the data model is implemented in Pydantic over SQLite and DuckDB instead. |
| Wikidata / Scholia | Claim-centric model of `(value, qualifiers, source, confidence)` so conflicting claims coexist. | Unbounded untyped schemas; `bibliocanon` keeps strict, type-checked Pydantic fields backed by a structured `claims` map. |
| CERIF / Research Graph | Temporal, role-typed relationships stored as typed edges (`Person` with an `[employed_at, 2020 to 2024]` edge to `Organization`). | CERIF-XML verbosity; edges are typed Pydantic models with optional export adapters. |
| CSL-JSON, BibTeX, Schema.org, Croissant | Standard lossy export projections for downstream tools. | Treating citation formats as the internal canonical schema (which drops affiliations, grants, OA policies, and provenance). |

## Layered architecture

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│                           Canonical Entity Fusion Library                            │
│  ┌────────────────────────┐  ┌────────────────────────┐  ┌────────────────────────┐  │
│  │  EntityResolver        │→ │  EnrichmentPlanner     │→ │   FusionEngine         │  │
│  │ (PID norm + RA         │  │ (Waterfall / Scatter   │  │ (Per-field policy,     │  │
│  │  routing + graph)      │  │  Gather + Budgets)     │  │  claims + license)     │  │
│  └────────────────────────┘  └────────────────────────┘  └─────────┬──────────────┘  │
│                                                                    ▼                 │
│  ┌────────────────────────┐  ┌────────────────────────┐  ┌────────────────────────┐  │
│  │  SourceAdapters        │  │  LocalCache and Store  │  │  ExportAdapters        │  │
│  │ (bibliofabric.openaire,│  │ (SQLite / DuckDB       │  │ (CSL-JSON, BibTeX,     │  │
│  │  bibliofabric.crossref,│  │  claims + ETag HTTP    │  │  Schema.org, RIS,      │  │
│  │  bibliofabric.openalex,│  │  + local snapshots)    │  │  Croissant, Parquet)   │  │
│  │  ror, orcid, doaj...)  │  └────────────────────────┘  └────────────────────────┘  │
│  └────────────────────────┘                                                          │
└──────────────────────────────────┬───────────────────────────────────────────────────┘
                                   ▼
┌──────────────────────────────────────────────────────────────────────────────────────┐
│           bibliofabric core (Async/Sync HTTP, Auth, Limiter, Retries, IDs)           │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

## Ten canonical entities

Every entity inherits from `CanonicalEntity`. The `canonical_id: str` field is
a deterministic internal URN (e.g. `urn:biblio:work:doi:10.1038/...`, or a
content-addressed hash `urn:biblio:work:sha256:...` when no hard PID exists).
The `identifiers: IdentifierSet` field is a normalized multi-PID registry
(`dict[PidScheme, list[PidValue]]` with primary flag and source provenance).
The `same_as: list[str]` field lists external canonical URIs (`ror.org`,
`orcid.org`, `wikidata.org`, `openalex.org`, `omid`). The
`claims: dict[str, list[Claim]]` field retains raw per-field assertions so
callers can audit results, re-run fusion offline, and filter by license. The
`provenance: EntityProvenance` field records per-source fetch timestamps,
fusion policy version, source degradations, `has_conflict: bool`, and the
effective minimum SPDX license.

| Entity | Primary hard PIDs (anchors) | Secondary / crosswalk PIDs | Key canonical attributes |
|---|---|---|---|
| Work (articles, preprints, books, chapters, proceedings) | `doi`, `isbn13`, `arxiv`, `pmid`, `pmcid`, `handle`, `ark` | `openalex`, `openaire`, `s2`, `omid`, `wikidata`, `hal`, `oclc`, `lccn` | Title, subtitle, type (COAR/CSL), pub dates, abstract, language, ordered authorships (with CRediT roles and affiliations), venue ref, citations and references, OA status and URLs, SPDX license, retraction and correction status, funding links, subjects. |
| Person / Author | `orcid` | `isni`, `viaf`, `wikidata`, `gnd`, `lcnaf`, `idref`, `openalex`, `s2`, `scopus_author` | Canonical name and variants, bio, keywords, temporal employments and educations (ROR-linked), external profiles, disambiguated works. |
| Organization | `ror` | `lei`, `isni`, `wikidata`, `grid`, `fundref`, `ringgold`, `gnd`, `eter`, `deqar`, `openalex` | Canonical name with aliases, acronyms, and translations; types; geo (country, city, coordinates, continent); domains; temporal parent, child, and successor links; corporate ownership (LEI). |
| Venue / Source (journals, series, conferences, repos) | `issn_l`, `issn_p`, `issn_e` | `doaj`, `openalex`, `crossref_journal`, `jufo`, `kanalregister`, `mirabel`, `wikidata`, `isbn_prefix` | Key title and title history (predecessor and successor), venue type, publisher ref, OA model (diamond, gold, hybrid, closed), APC and currency, DOAJ Seal, Keepers preservation, green OA policy, namespaced national ratings (HK-dir, JUFO). |
| Publisher | `ror`, `lei`, `crossref_member` | `doi_prefix[]`, `isbn_prefix[]`, `isni`, `wikidata`, `kanalregister`, `jufo` | Canonical name, corporate parent (LEI or ROR), owned DOI and ISBN prefixes, imprint hierarchy, default archiving policies. |
| Funder (Organization role) | `ror` (2026 primary) | `fundref` (legacy `10.13039/...`), `wikidata`, `crossref_funder`, `openalex` | Organization core, funder type (government, philanthropy, industry), country, OA mandate policy (Open Policy Finder), funded grants count. |
| Grant / Project | `raid`, `doi` (grant DOI), `(funder_ror, award_number)` | `cordis`, `nih_core_project`, `nsf_award`, `ukri_gtr`, `arc_grant`, `snsf`, `openaire_project` | Title, abstract, funder ref, award number, start and end dates, budget and currency, PIs (ORCID), administering and partner organizations (ROR), linked outputs. |
| Dataset | `doi`, `accession` (Identifiers.org CURIE), `ark` | `zenodo`, `dryad`, `figshare`, `openaire`, `openalex` | Work core, version chain (`isVersionOf`), files and distributions, checksums, format, and size, SPDX license, funding, `isSupplementTo`, Croissant ML-structure fields. |
| Software | `doi`, `swhid`, `repo_url` | `ascl`, `rrid`, `openaire`, `wikidata` | Name, version and release, repository URL, languages, SPDX license, authors and maintainers (ORCID), `CITATION.cff` and CodeMeta metadata, linked papers. |
| Concept / Subject | Canonical URI (`mesh:`, `lcsh:`, `anzsrc:`, `unesco:`, `oecd_fos:`, `openalex_topic:`) | `wikidata`, `gnd`, `skos:exactMatch` or `closeMatch` | Preferred multilingual labels, altLabels, taxonomy scheme, broader and narrower hierarchy, tree code. |

## Identity clustering and guarded links

Entity resolution maintains a bipartite equivalence graph that links each
`EntityCluster` to the `(PidScheme, normalized_value)` pairs it contains:

1. **Hard 1:1 merges (Union-Find).** Hard PIDs are normalized `doi`, `orcid`,
   `ror`, `issn_l`, `lei`, `raid`, `swhid`, `pmid`, and `wikidata` QID. Two
   records sharing any hard PID merge deterministically into one equivalence
   cluster.
2. **Guarded merges and version links (never collapsed destructively).** Print
   and electronic ISSN merge only through an authoritative ISSN-L from ISSN
   Portal or DOAJ, never blindly on title similarity. A preprint and its
   version of record (VoR) link via explicit `hasVersion` and `isVersionOf`
   edges rather than a destructive merge. An arXiv ID or bioRxiv DOI and its
   published journal DOI then keep distinct dates, licenses, and abstracts.
   ISBN-10 and ISBN-13 edition-level identifiers group under a parent Work
   cluster.
3. **Composite fallback keys.**
   - Grants without a DOI or RAiD anchor on
     `(funder_ror, normalized_award_code)`.
   - Works without hard PIDs anchor on `(normalized_title_hash, year,
     first_author_surname)`, verified with fuzzy matching (Jaro-Winkler or
     Levenshtein similarity of at least 0.92) before clustering.

## Per-field source authority matrix

| Entity | Field group | Winning authority hierarchy (first choice, then fallbacks) | Resolution strategy |
|---|---|---|---|
| Work | Bibliographic core (title, dates, container, issue and pages, type) | Crossref for journal and book DOIs or DataCite for datasets, software, and preprints, then DOI ConNeg (JaLC/mEDRA), then OpenAlex, then OpenAIRE, then Semantic Scholar | `authority_priority` |
| Work | Abstracts | PubMed or Europe PMC, then Crossref (JATS), then OpenAIRE, then Semantic Scholar, then OpenAlex | `authority_priority` |
| Work | Citations and references | The union of OpenCitations, Crossref, OpenAlex, Semantic Scholar, and OpenAIRE (keep per-index counts separate) | `union_with_dedup` |
| Work | OA status, URLs, and license | The union of OpenAlex OA, DOAJ, Crossref, and OpenAIRE (normalized via SPDX) | `union_with_dedup` and `authority_priority` |
| Work | Retractions, corrections, and expressions of concern | Retraction Watch (Crossref), then Crossref Crossmark, then PubMed, then OpenAlex | `safety_monotonic` (`any_true_with_evidence`) |
| Work | Funding links | The union of Crossref, OpenAIRE, NIH RePORTER, UKRI GtR, and OpenAlex | `union_with_dedup` (tagged with confidence) |
| Person | Name, bio, temporal affiliations, curated works | ORCID, then Wikidata, then Lobid-GND, VIAF, IdRef, or LCNAF, then OpenAlex, then Semantic Scholar | `authority_priority` and `union_with_dedup` |
| Organization | Name, hierarchy, geo, domains, corporate parent | ROR v2, then GLEIF LEI (legal form and parent corporation), then Wikidata, then DEQAR or ETER, then OpenAlex | `authority_priority` |
| Venue / Journal | ISSN-L, key title, title history, preservation | ISSN Portal (ISSN-L and Keepers), then DOAJ, then Crossref Journals, then OpenAlex Sources | `authority_priority` |
| Venue / Journal | OA model, APC, journal license, peer review | DOAJ, then Mir@bel, then OpenAlex | `authority_priority` |
| Venue / Journal | Green OA, self-archiving, and embargo policies | Open Policy Finder (Jisc) (tagged `CC-BY-NC-ND-4.0`), then Mir@bel, then DOAJ | `authority_priority` (license-gated) |
| Venue / Journal | National quality ratings and book publisher tiers | HK-dir (Kanalregisteret) and JUFO (stored as explicit namespaced ratings) | `namespaced_map` |
| Grant / Project | Award budget, dates, PIs, linked outputs | The native funder API (NIH, NSF, UKRI, ARC, SNSF, CORDIS), then RAiD, then OpenAIRE Projects, then Crossref Grants | `authority_priority` |
| Dataset / Software | Versions, checksums, files, license | DataCite, Zenodo, or Software Heritage, then OpenAIRE, then Crossref, then OpenAlex | `authority_priority` and `spdx_normalize` |

## `Claim` provenance, conflict resolution, and license governance

Every ingested upstream field is recorded as an immutable `Claim`:

```python
Claim(
    field="title",
    value="...",
    source="crossref",
    source_record_id="10.1038/s41586-020-2649-2",
    retrieved_at=datetime(...),
    source_updated_at=datetime(...),
    confidence=1.0,
    license_spdx="CC0-1.0",
)
```

### Resolution strategies (declarative `FusionPolicy`)

1. **`authority_priority`:** Choose the claim from the highest-ranked source
   for that field; ties break by `confidence`, then `source_updated_at`.
2. **`freshest_timestamp`:** Choose the claim with the latest
   `source_updated_at` for mutable operational metadata such as APCs, live OA
   URLs, and current employment flags.
3. **`union_with_dedup`:** Merge normalized sets across sources (PIDs, aliases,
   OA locations, funding awards, references, subject terms) and keep the
   supporting sources per item. Never average incompatible citation counts
   across indexes; expose per-source counts side by side.
4. **`safety_monotonic` (`any_true_with_evidence`):** For retractions,
   expressions of concern, and errata, the fused entity carries any verified
   positive claim from an authoritative source, with its evidence, even when
   other claims disagree.
5. **`confidence_weighted`:** For inferred links such as an affiliation string
   matched to a ROR id or text-mined grants, accept claims at or above the
   threshold (e.g. ROR `chosen=True` or OpenAIRE trust of at least 0.8) and
   keep lower-confidence matches in `tentative_claims`.
6. **Raw claim retention and conflict marking:** Non-winning claims stay in
   `entity.claims[field]`, and `provenance.has_conflict` becomes `True` when
   high-tier sources disagree (e.g. publication years that differ by more than
   1, conflicting retractions, or a mismatched ISSN-L).

### License governance (`FusionPolicy`)

Upstream sources publish under different licenses. ROR, DOAJ, GLEIF, Wikidata,
Lobid-GND, OpenAlex, Crossref bibliographic facts, DataCite, OpenCitations, and
NIH/NSF release their data under CC0 or the public domain. Open Policy Finder is
`CC-BY-NC-ND-4.0`, the ORCID Public API carries non-commercial terms, and
Google Books restricts persistent redistribution, so each `FusionPolicy`
declares the licenses and sources it allows:

```python
policy = FusionPolicy(
    commercial_safe=True,
    allowed_licenses={"CC0-1.0", "CC-BY-4.0", "ODC-By-1.0", "OGL-UK-3.0"},
)
```

Planning skips disallowed sources, which saves API quota; offline re-fusion and
export strip their claims instead. Every fused entity records its effective
minimum license in `entity.provenance`.

## Hybrid waterfall and scatter-gather execution engine

A pure scatter-gather wastes API quota; querying Crossref for a DataCite DOI is
one example. A pure sequential waterfall is too slow. The planner therefore
runs a staged DAG with three built-in profiles (`fast`, `standard`, `deep`):

1. **Stage 0: local and static resolution (0 HTTP calls).** Normalize PIDs via
   `bibliofabric.ids`, query the local SQLite/DuckDB cache (with per-source
   TTLs, e.g. ROR/ISSN 30d, Work metadata 7d, Citations 1d), and consult static
   vocabularies (SPDX, CRediT, OECD FOS, ANZSRC) plus optional local ROR/DOAJ
   dumps (`<1 ms`).
2. **Stage 1: fast anchor and routing call (1 call).**
   - For a DOI, check the local prefix cache or call `doi.org/ra/{doi}`
     (batchable) to route the DOI to Crossref (`bibliofabric.crossref`),
     DataCite, or ConNeg.
   - Fetch the primary anchor record (Crossref or DataCite for Work, ORCID for
     Person, ROR for Organization, ISSN or DOAJ for Venue) to harvest secondary
     PIDs (`orcid`, `ror`, `issn`, `pmid`, `grant_id`).
3. **Stage 2: bounded async scatter-gather (`run_bounded`).**
   - Fan out in parallel across the complementary sources that the Stage 1
     PIDs make reachable.
   - Apply single-flight request coalescing so that a batch of 50 works
     sharing 1 journal ISSN or 3 ROR ids fires only 1 upstream fetch per
     unique anchor.
4. **Stage 3: optional recursive graph expansion (`depth=1..N`).** Expand
   linked `Author`, `Organization`, `Venue`, and `Grant` stubs into full
   canonical entities on demand.

### Partial failure tolerance

Every adapter runs inside a per-source timeout and an isolated error boundary
(`on_error="degrade"` by default, `"raise"` optional). A per-source circuit
breaker opens after consecutive `5xx`, `429`, or timeout failures, so that a
throttled registry such as VIAF or LoC never stalls the pipeline. Each
resolution returns `FusionResult[E]`:

- `entity: E` is the best canonical entity built from all succeeded sources.
- `sources_succeeded: list[str]`
- `source_errors: dict[str, SourceFailure]` carries a typed status, a retryable
  flag, and a sanitized message.
- `completeness: float` is the fraction of target field groups populated.

## Local caching, persistence, and bulk snapshots

Persistence is organized into three tiers:

### Tier 1: raw HTTP ETag/TTL cache (SQLite)

Tier 1 stores one row per `(source, canonical_request_key)`, holding `etag`,
`last_modified`, `status`, `gzip_json`, `fetched_at`, and `ttl`, so that
revalidation can send `If-None-Match` requests to slow-changing authorities
(ROR, Wikidata, MeSH, SPDX).

### Tier 2: claim and entity graph store (SQLite OLTP and DuckDB OLAP)

Tier 2 defines four tables: `entities(canonical_id, entity_type, payload_json,
updated_at, schema_version)`, `identifiers(scheme, value, canonical_id,
primary_flag, source)`, `claims(canonical_id, field, value_json, source,
source_record_id, confidence, license_spdx, retrieved_at)`, and
`relations(src_id, rel_type, dst_id, qualifiers_json, source, confidence)`.
The `identifiers` table is indexed for O(1) PID crosswalk and Union-Find
cluster lookups, and the `relations` table holds CERIF-style typed temporal
edges. Because the `claims` table retains raw claims, callers can re-run
`FusionEngine` offline under a different `FusionPolicy` (e.g. with
`commercial_safe=True` toggled or source priority changed) without re-querying
any API. A DuckDB bridge provides zero-copy SQL analytics and Parquet export
over millions of fused entities and claims.

### Tier 3: local bulk snapshot loaders

The loaders ingest compact open dumps with high lookup volume: the ROR Zenodo
dump (about 115k organizations), the DOAJ journal dump (about 21k journals),
and the Retraction Watch daily GitLab CSV (over 50k rows), plus static SPDX,
CRediT, and ANZSRC tables. They turn the most frequent lookups into `<1 ms`
calls that touch no network.

## Lossy export adapters

All exporters live under `exports/`, do no network I/O, and run optional
license-compliance validation before serialization:

| Exporter | Output format | Primary target |
|---|---|---|
| `to_csl_json(work)` | CSL-JSON | Pandoc, Zotero, Citeproc (`id`, `type`, `DOI`, `ISSN`, `ISBN`, `author`, `issued.date-parts`, `container-title`) |
| `to_bibtex(work)` | BibTeX / BibLaTeX | LaTeX workflows (deterministic citekeys, LaTeX escaping, `@article`, `@inproceedings`, `@book`, `@software`, `@dataset`) |
| `to_schema_org(entity)` | Schema.org JSON-LD | Web, SEO, and knowledge graphs (`ScholarlyArticle`, `Person`, `Organization`, `Periodical`, `Grant`, `SoftwareSourceCode`, `Dataset` with `@id` and `sameAs`) |
| `to_croissant(dataset)` | MLCommons Croissant JSON-LD | ML-ready dataset metadata (`schema.org/Dataset` with `cr:distribution`, `cr:recordSet`, `cr:field`) |
| `to_ris(work)` | RIS | Legacy reference managers and systematic review tools (EndNote, RefWorks, Rayyan, Covidence) |
| `to_parquet(entities)` | Apache Parquet / Arrow | Columnar bibliometrics and ML pipelines (flattened entities, PID crosswalks, and edge tables via PyArrow/DuckDB) |
