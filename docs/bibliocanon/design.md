---
title: "bibliocanon design"
---

# bibliocanon design

bibliocanon turns the records that several bibliofabric clients return for
one work into one canonical, typed `Work`. Every field of that `Work` records
which source supplied it, which sources disagreed, and why the winner won.
This page explains the design and the measurements behind each rule. The
[roadmap page](../roadmap/canonical-fusion.md) describes the target
architecture; this page describes what version 0.1 builds and where it
deliberately departs from the roadmap.

## The evidence base

The rules below come from three inputs.

- **A live trial.** 74 University of Twente works with a DOI, sampled from
  OpenAlex across eight work types (articles, chapters, datasets, preprints,
  reviews, dissertations, books, other) and two years (2019 and 2024), were
  fetched from OpenAlex, Crossref, DataCite, OpenAIRE, OpenCitations Meta,
  Semantic Scholar, and Europe PMC on 2026-12-11. The scripts and the raw
  HTTP bodies stay outside the repository; the numbers quoted below come from
  them.
- **Seven earlier projects** that combined the same sources:
  ut-metadata, journal-browser, metamerger, data-retrieval, syntheca,
  ut-publication-dashboard, and the oa-paper monitor. Their lessons, and the
  mistakes they had to undo, set several defaults.
- **The roadmap's architecture**, which this design keeps where the data
  supports it.

Coverage in the trial followed the DOI registration agency. Crossref
registered 59 DOIs and DataCite 15; OpenAlex returned all 74, OpenAIRE 69,
Crossref 59, OpenCitations Meta 48, and DataCite 15.

## One typed facts model per source record

Each source adapter is one function from a typed bibliofabric model to a
`WorkFacts` object. `WorkFacts` has the same fields as the canonical `Work`,
and every field is optional. Fusion then works field by field over one
schema, instead of over seven source schemas.

This shape answers the question of how to combine many sources without
fragile per-source code paths. The adapter is the only place that knows a
source's quirks, and `ty` checks it against the client model. The trial
showed why that check is needed. A first comparison script read dumped
dictionaries and looked up Crossref author ORCIDs under the key `ORCID`. The
Crossref model names the field `orcid`, so the script found 0 Crossref ORCIDs
instead of 82, and nothing failed. An adapter that reads `author.orcid` from
the model cannot make that mistake silently.

The roadmap describes per-field `Claim` rows as the storage unit. bibliocanon
stores the `WorkFacts` of each record instead, and derives claims from it on
demand (`facts.claims()`). The two hold the same information, but a facts
object keeps the field types: a stored record loads back through the same
pydantic model, so offline re-fusion needs no per-field type registry.

## Identity: same, version, part, and related links

The roadmap proposes to merge any two records that share a hard identifier.
The trial shows that rule would merge different works.

OpenAIRE folds a whole version family into one research product and lists
every member's identifier on its instances:

- the version of record of `10.1038/s41467-019-10468-7` and its arXiv
  preprint `10.48550/arxiv.1902.06646`;
- a Zenodo concept DOI and its version DOIs;
- arXiv `1907.11034` together with an LNCS chapter
  (`10.1007/978-3-030-40914-2_10`) and a 2021 journal article
  (`10.1016/j.scico.2021.102678`): three publications with different dates
  and venues.

OpenAlex does the same in a smaller way. It puts `ids.arxiv` on the version
of record of three sampled articles, while the arXiv-only records in the
sample stay separate works.

So bibliocanon types every identifier link by what it asserts:

|Kind|Meaning|Examples|
|---|---|---|
|`same`|both identifiers name this record|a record's own DOI; OpenAlex `ids.pmid`, `ids.pmcid`, `ids.mag`|
|`version`|another version of the same work|OpenAIRE extra instance identifiers; OpenAlex `ids.arxiv`; Crossref `has-preprint`, `is-preprint-of`; DataCite `HasVersion`, `IsVersionOf`|
|`part`|a part of, or the container of, this record|Crossref `is-part-of`, `has-part`; DataCite `IsPartOf`, `HasPart`|
|`supplement`|supplementary material|DataCite `IsSupplementTo`, `IsSupplementedBy`|
|`related`|any other typed relation|reviews, comments, references|

Clustering runs union-find over `same` links only. The other kinds become
edges between clusters, so a preprint and its version of record keep their
own dates, licenses, and venues while staying connected. The adapter decides
the kind, because the kind depends on both the source and the identifier
scheme: an OpenAlex `pmid` is the same article, an OpenAlex `arxiv` is not.

Crossref relations need this care too. One sampled article
(`10.1038/s41467-024-48145-z`) declares its Research Square preprint as
`has-part`. bibliocanon records the link with the kind the source asserted
and leaves the interpretation to the caller.

The canonical identifier of a cluster is
`urn:biblio:work:<scheme>:<value>`, built from the best identifier in the
cluster by scheme rank (`doi`, `pmid`, `pmcid`, `arxiv`, then source
identifiers). The identifier is deterministic, so a rebuild gives the same
ids. journal-browser used a mutable upstream identifier as its primary key and
needed re-key guards and orphan pruning; a cluster key rebuilt from links
avoids that.

## Fusion strategies per field

Every `Work` field has one strategy and, for `authority`, an ordered list of
sources. The order is data in a `FusionPolicy`, so you can change it and
re-fuse stored records without new requests.

|Strategy|Fields|Rule|
|---|---|---|
|`authority`|title, subtitle, type, dates, venue, volume, issue, pages, publisher, abstract, language|take the value of the highest-ranked source that has one|
|`union`|identifiers, licenses, funding, subjects|merge the values of every source, deduplicated, each item listing its sources|
|`per_source`|citation counts, reference counts, open-access status|keep one value per source side by side and never combine them|
|`any_true`|retracted|true when any source says true, with that source as evidence|

The default authority order for bibliographic fields is Crossref, DataCite,
OpenAlex, OpenAIRE, then OpenCitations Meta. A DOI is registered with exactly
one agency, so for each work only one of Crossref and DataCite answers and
the registration agency wins without a special case.

OpenCitations Meta ranks last because the trial measured wrong values in it.
Four of 33 venue comparisons disagreed on every ISSN: OpenCitations Meta
gives the venue of an *Advanced Materials* article as *Movement Disorders*,
of a *Nature Energy* article as *Dietetics*, and of a *Nature Communications*
article as *Sociology of Islam*. For one thesis it gives only the subtitle as
the title.

### Values that never combine

Citation counts differ by design. OpenAlex counted 1.0 to 1.6 times the
Crossref count for every sampled article that has both (for example 362
against 229 for `10.1002/adma.201806590`). Open-access status disagrees as
often: OpenAlex and OpenAIRE use different definitions, and 8 works that
OpenAlex calls `green` are `hybrid` in OpenAIRE. Both fields stay
`per_source`. ut-publication-dashboard and journal-browser reached the same
rule after merged counts produced wrong totals.

### Dates are several fields

OpenAlex `publication_date` is the earliest date it knows, usually the online
date. Crossref `issued` can be the print date. The trial's two year conflicts
(`10.1016/j.memsci.2019.117761`: 2019-12-23 online, 2020-03 print) are both
this case. `Work` therefore has `published_online`, `published_print`, and
`issued` as separate fields, and `year` follows `issued`. A year difference
of one between sources is recorded as a minor conflict; a larger one is a
conflict.

### Titles

Normalized titles agree well (Crossref and OpenAIRE 41 of 41). The
disagreements have two causes. OpenAlex joins title and subtitle with a
colon, where Crossref keeps the subtitle in its own field, and Crossref
titles can carry JATS markup such as `<scp>`. The title comparator strips
markup and treats a title that is a prefix of the other as agreement.

### Authors

`authors` comes from the highest-ranked source, and every other source adds
what it knows about the same person. Each author of another source is matched
by family name; position alone is never enough, a lesson from metamerger and
ut-metadata, where position-based pairing produced false matches. The match
handles "Family, Given" (OpenAIRE, DataCite) and "Given Family" (OpenAlex,
Crossref).

ORCIDs are a union: the trial found 816 distinct ORCIDs over all sources,
577 in OpenAlex, 475 in OpenAIRE, 325 in OpenCitations Meta, and 82 in
Crossref. OpenAlex alone would miss 239 of them. OpenAIRE marks 157 of its
ORCIDs `orcid_pending`, meaning the ORCID holder has not confirmed the claim.

When sources give one author different ORCIDs, the provenance records a
conflict and the `orcid` source order picks the winner. That order differs
from the bibliographic one. The trial looked up the ORCID record of both
candidates in 7 such disagreements between OpenAlex and OpenAIRE. The work
was listed in the OpenAIRE candidate's record 4 times and in the OpenAlex
candidate's record never. In one case the OpenAIRE candidate was a different
person with the same family name, and that claim was pending. The default
order is therefore Crossref, DataCite, OpenAIRE, Europe PMC, OpenAlex, then
OpenCitations Meta, and a pending claim loses to every confirmed one. With
that rule, the 4 verified cases resolve to the ORCID that lists the work.

### Funding

Sources name funders with different identifiers: OpenAlex gives ROR ids,
Crossref gives FundRef DOIs, and OpenAIRE gives a funder name with a project
code. A FundRef id maps to ROR through the ROR registry, but the mapping is
many-to-one (ROR lists 5 FundRef ids for the ERC and dozens for the NSFC), so
bibliocanon keeps the source identifier and adds the ROR one beside it rather
than replacing it.

Award codes are dirty: `CRG /2022/006973` and `CRG/2022/006973` are the same
award, and values such as `HORIZON2020` and OpenAIRE's `unidentified` are not
awards. The award key strips spaces and case, and a short list of known
non-award values is dropped. OpenAlex also attaches one award to every funder
of a work (`15204` appears under both KWF and STW), so funding is matched on
the award code first and the funder second.

### Licenses

The same license arrives as `cc-by` (OpenAlex), a Creative Commons URL
(Crossref), `CC BY` (OpenAIRE), and `cc-by-4.0` (DataCite). bibliocanon maps
these forms to SPDX ids and keeps the raw value next to the mapped one.
Publisher text-and-data-mining licenses have no SPDX id and stay raw.

### Types

Each source has its own type vocabulary, and the mapping is a table, not
code: Crossref `posted-content` and DataCite `Preprint` are preprints;
OpenAIRE `Part of book or chapter of book` is a chapter. Crossref calls
reviews `journal-article`, and OpenAIRE leaves the instance type empty for
11 of 26 sampled articles, so the source type is kept next to the canonical
one. A disagreement among article, review, and preprint is minor, because
Crossref files reviews as articles and an OpenAIRE product can hold a
preprint and its published version together.

### Labels of identified entities

Venue and publisher names label an entity whose identity lies in an ISSN or
a registry id. Different names are a minor conflict; only disjoint ISSNs make
a venue conflict. OpenAlex names the venue of book chapters "Springer
eBooks" or "Wiley eBooks" where Crossref gives the book title, OpenAlex says
"arXiv" where OpenAIRE says "CoRR", and Crossref's "Springer Singapore" is
"Springer Science And Business Media Llc" in OpenCitations Meta.

## Provenance and conflicts

Every fused field of a `Work` has a `FieldProvenance` entry: the chosen
source and record, the other sources and their values, and a conflict level
(`none`, `minor`, `conflict`). `Work.conflicts()` lists the fields where
sources disagree. Nothing is overwritten silently, and nothing is discarded:
the losing values stay in the provenance.

## Raw payloads

The ut-metadata audit found that storing model dumps instead of raw JSON made
it impossible to tell an upstream change from a client bug, and that one
client synthesized empty values for 170,653 records. The trial confirms that
a dump is not the raw payload. A pydantic dump turns a null `issn` into `[]`
in OpenAlex and nine null fields into `[]` in OpenAIRE, and Crossref input
aliases such as `ORCID` and `references-count` come back as `orcid` and
`references_count`.

bibliocanon therefore stores the HTTP body itself. The core client gained one
public method for this, `BaseApiClient.add_response_listener`, which calls a
function with every response before status errors raise. The resolver
registers a listener that writes each body to the store, and a record links
to the first successful response whose body mentions its DOI.

An injected `http_client` would also see every response, but it replaces the
client's own timeouts, connection limits, and User-Agent, so each source's
settings would have to be copied by hand.

## Storage

The store is one SQLite file with three tables:

- `responses(id, source, url, status, body, fetched_at)` holds every HTTP
  body as received;
- `records(source, record_id, response_id, fetched_at, facts)` holds one
  `WorkFacts` per source record;
- `links(source, record_id, kind, scheme, value)` holds every typed identifier
  link.

Fusion reads only `records` and `links`, so `store.fuse(policy)` rebuilds
every `Work` under another policy without network access.

## Resolution flow

`WorkResolver.resolve(dois)` runs four steps:

1. Normalize the DOIs with `bibliofabric.ids.normalize_doi`.
2. Ask the DOI registration agency for each DOI with one batched
   `doi.org/ra` call, so Crossref is asked only for Crossref DOIs and
   DataCite only for DataCite DOIs.
3. Fetch every source concurrently with batch calls where the client has
   them (`batch_get_by_doi` for OpenAlex, Crossref, and OpenAIRE). Each source
   runs inside its own timeout and error boundary.
4. Cluster the records, fuse each cluster, and return one `FusionResult` per
   input DOI.

A `FusionResult` holds the `Work`, the sources that answered, and a
`SourceFailure` for each source that failed, with the error type and whether
a retry may help. A failing source degrades the result; it does not fail the
call. The trial showed why: Europe PMC answered 53 of 74 requests with 503,
and the Semantic Scholar key in use was rejected with 403 on every request.

## Exports

`to_csl_json(work)` and `to_bibtex(work)` write the two citation formats from
a fused `Work`. Both are lossy by design: they drop provenance, funding, and
conflicts.

## First run results

The resolver ran over the 74 trial DOIs on 2026-12-11 with the default
sources. It took 31 seconds, returned a `Work` for all 74 DOIs, and had no
source failures. 42 works combined four sources, 24 three, and 8 two. No two
input DOIs resolved to the same work.

18 fields across the 74 works carry a `conflict`, and each one traces to a
wrong or different value in one source:

|Field|Works|Cause|
|---|---|---|
|authors|6|OpenAlex and OpenAIRE give one author different ORCIDs (see Authors)|
|venue|4|OpenCitations Meta names an unrelated journal|
|type|4|OpenAIRE types University of Twente dissertations as articles|
|title|2|OpenCitations Meta drops spaces or keeps only the subtitle|
|issued|1|OpenAIRE gives 2020 for a 2024 article; it holds the arXiv preprint of the article in the same product|
|pages|1|OpenCitations Meta gives `1-21` for pages 415 to 435|

The fused works hold 1,201 authors, 797 of them with an ORCID. 234 of those
ORCIDs come from OpenAlex alone, 97 from OpenCitations Meta alone, and 66
from OpenAIRE alone, so every source in the default set adds ORCIDs that the
others lack. 30 of the 151 funding entries merge claims from more than one
source. 35 of the 115 licenses map to SPDX ids and 15 more to a Creative
Commons family without a version; the other 65 are publisher
text-and-data-mining licenses or unmapped URLs, kept raw.

The minor conflicts (30 `issued`, 20 `type`, 10 `venue`, 10 `publisher`)
are the online and print dates, the review and article types, and the label
differences described above. Counted as conflicts, they would flag about two
thirds of the works, which is why the minor level exists.

## What version 0.1 leaves out

- **Entities beyond works.** Persons, organizations, venues, and funders
  appear as typed references (ORCID, ROR, ISSN, FundRef) inside a `Work`.
  Fusing them as entities of their own needs their registries (ORCID, ROR,
  ISSN Portal, DOAJ) and follows the same facts pattern.
- **Works without a DOI.** Title-and-year matching produced the false merges
  that ut-metadata had to retract, so version 0.1 clusters on identifiers
  only. Fuzzy candidates, when added, should be candidates for review, never
  automatic merges.
- **Version links from title similarity.** Version links come only from
  source assertions.
- **License governance.** Sources carry a license field, but filtering
  sources by license is not implemented yet.
- **A sync API.** The resolver is async only; the fusion, store, and exports
  do no I/O and work from sync code.
