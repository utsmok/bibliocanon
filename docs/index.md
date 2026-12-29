---
title: "bibliocanon"
---

# bibliocanon

bibliocanon asks several bibliofabric clients about the same entity and
fuses their records into one canonical record. It handles five kinds of
entity: works, persons, organizations (funders included), venues, and
projects. Each field of a canonical record names the source that supplied
it, the values of the other sources, and whether they disagree. The package
is published on PyPI (`uv add bibliocanon`) and depends on bibliofabric.

The examples below show how to use the package. The [design page](design.md)
explains the rules and the trial data behind them, and the [API
reference](reference.md) lists every class. The [changelog](changelog.md)
lists the releases.

## Resolve one entity

`Canon` has one method per kind. Each takes an identifier the way you would
paste it, a resolver URL, a `scheme:value` string, or a bare value whose
format identifies its scheme:

```python
import asyncio

from bibliocanon import Canon


async def main() -> None:
    async with Canon() as canon:
        work = await canon.work("https://doi.org/10.1002/adma.201806590")
        person = await canon.person("0000-0002-1825-0097")
        university = await canon.organization("https://ror.org/006hf6230")
        funder = await canon.organization("10.13039/501100003246")
        journal = await canon.venue("0028-0836")
        grant = await canon.project("award:EC/101057699")
    print(work.title, person.name, university.name, journal.title)


asyncio.run(main())
```

Each method returns `None` when no source has a record for the identifier.

| Kind | Method | Identifiers | Key of the canonical record |
|---|---|---|---|
| Work | `work`, `works` | DOI, PMID, PMCID, arXiv id, OpenAlex W-id, Wikidata item | DOI when there is one |
| Person | `person`, `persons` | ORCID iD, OpenAlex A-id, Wikidata item | ORCID iD |
| Organization | `organization`, `organizations` | ROR id, Funder Registry DOI, Wikidata item | ROR id |
| Venue | `venue`, `venues` | ISSN, ISSN-L, OpenAlex S-id, Wikidata item | ISSN-L |
| Project | `project`, `projects` | `award:<FUNDER>/<CODE>`, grant DOI, OpenAlex id | funder and award code |

An award code is unique only within one funder, so a project identifier
always names the funder: `award:EC/101057699`, `award:NIH/R01CA258298`.
`bibliocanon.FUNDERS` lists the funder codes and the ROR ids that the
adapters map to them. NIH codes drop the application type and the support
year, so every year of one NIH grant is one project.

## Resolve many identifiers

The plural methods take many identifiers of one kind and return one
`Resolution` per distinct identifier, in input order:

```python
async with Canon() as canon:
    results = await canon.persons(["0000-0002-1825-0097", "0000-0001-5109-3700"])
for result in results:
    print(result.query, result.entity, result.sources_answered)
    for failure in result.failures:
        print("  ", failure.source, failure.failure_class, failure.next_action)
```

A source that fails does not fail the call. `Resolution.failures` lists one
`SourceFailure` per failed source. `failure_class` says what kind of failure
it is (`auth`, `rate-limit`, `network`, `upstream`, `changed`, and so on),
`owner` who can resolve it, and `next_action` what to do next. `retryable`
tells you whether asking again later may help (rate limits, timeouts, server
errors).

After the first answers, the resolver asks the sources again for the
identifiers that other sources added to the entity. A person found by ORCID iD
in OpenAlex also has an OpenAlex id, and a Wikidata item also has an ISNI.
Pass `rounds=1` to `Canon` to skip the second round.

## Choose the sources

`bibliocanon.SOURCES` lists every source per kind. Without `sources=`,
`Canon` asks the default sources of each kind:

```python
from bibliocanon import Canon, EntityKind

canon = Canon(
    sources={
        EntityKind.WORK: ["crossref", "openalex"],
        EntityKind.PERSON: ["orcid", "openalex"],
    }
)
```

For works, the resolver looks up the registration agency of each DOI first,
so Crossref is asked only for Crossref DOIs and DataCite only for DataCite
DOIs. Each client reads its usual settings, so the `OPENALEX_API_KEY`,
`CROSSREF_MAILTO`, and ORCID credentials from your `.env` apply.

The OpenAlex key deserves a note. Without one, OpenAlex meters unkeyed
traffic at $0.10 per day per IP, and cursor paging past the first page of
results is refused. A free key from https://openalex.org/settings/api raises
the daily budget to $1 and lifts the paging limit. bibliocanon reads it
through bibliofabric: `OpenAlexClient` resolves an explicit `api_key`
argument first, then the `OPENALEX_API_KEY` environment variable (or the
same name in your `.env`). Set it once and every source ask uses it.

Some sources are opt-in and answer only when you name them. For works,
`europepmc_fulltext` reads the JATS full text Europe PMC serves for an open
access article. It accepts DOIs and PMCIDs, looks a DOI up for its PMCID
first, and adds what only the full text states: ORCID iDs with ROR
affiliations, the corresponding-author flag, the reference list with DOIs,
funding, and keywords. Title, dates, and abstract stay with the other
sources. A document without a body is a failed ask, not a cached absence.

```python
canon = Canon(
    sources={EntityKind.WORK: ["crossref", "openalex", "europepmc_fulltext"]}
)
```

## Find disagreements

`Canon.discrepancies` lists every field on which the sources of an entity
disagree. It takes entities or resolutions of any kind:

```python
from bibliocanon import Canon, to_csv, to_markdown

found = Canon.discrepancies(results)
for item in found:
    print(item.canonical_id, item.field, item.values, item.dissent)
print(to_markdown(found))
```

Each `Discrepancy` holds each source's value, the source whose value the
canonical record uses, the sources that disagree with it, and, for each of
those, where to report a fix (`fix_at`). Four kinds of discrepancy appear:

- A field conflict: two sources give different values for one field.
- `identity.<scheme>`: a record carries two values of a scheme that names
  one entity only, such as an OpenAlex author with two ORCID iDs. The
  records are not merged, and the discrepancy names the record that
  carried both.
- `possible_duplicate`: two works with no shared identifier have the same
  title, first author, and year. Pass `include_minor=True` to list these.
- `has_apc.apc_prices`: a venue whose fused `has_apc` is false while a
  source lists an APC price, such as DOAJ's diamond flag beside an
  OpenAlex price.

Pass `include_minor=True` to see minor differences as well, such as an
online date and a print date one year apart. Filter with `fields=["title"]` or
with `sources=["openalex"]`, which keeps the discrepancies in which OpenAlex
disagrees.

`agreement(entities)` counts, for each pair of sources and each field, how
often their values agree. A low rate points at a field that one source maps
or curates differently:

```python
from bibliocanon import agreement

for row in agreement(entities):
    print(row.kind, row.field, row.left, row.right, row.agreed, row.compared)
```

Counts such as citations and works, and open-access status, are never
combined; `entity.metrics` keeps one value per source.

### Render a correction for the source's channel

`correction_payload` turns one discrepancy into the text each channel
takes. ROR gets the body of a `ror-community/ror-updates` issue,
Wikidata gets QuickStatements lines that set the canonical value with a
`stated in` reference, OpenAlex gets a ticket draft in its four-part
format (what is wrong, where, what it should be, evidence), and every
other channel gets a short human-readable paragraph. Nothing is posted;
the texts go into the source's own form:

```python
from bibliocanon import Canon, correction_payload

async with Canon() as canon:
    org = await canon.organization("ror:05xg72x27")
    for item in Canon.discrepancies([org]):
        for source, text in correction_payload(item, entity=org).items():
            print(f"--- {source} ---\n{text}")
```

Pass the entity so the channels that need identifiers (the ROR id and
name, the Wikidata item id, the OpenAlex record id) can read them; a
channel whose data is missing raises `ValueError` instead of producing
an incomplete form.

## Harvest a repository

`Canon.harvest` reads records from an OAI-PMH endpoint and fuses them with
what the other sources say about the same works:

```python
async with Canon() as canon:
    works = await canon.harvest(
        "https://api.archives-ouvertes.fr/oai/hal/", from_date="2026-12-01", limit=100
    )
```

Repository records rank last for bibliographic fields, because their Dublin
Core is checked loosely, and first for what only they hold, such as
full-text locations. A repository record without a DOI stays its own work.
Pass `enrich=False` to fuse the harvested records without asking other
sources.

### CERIF repositories

Dutch CRIS repositories such as Pure expose the OpenAIRE CERIF-XML profile
under the `oai_cerif_openaire` metadata prefix. CERIF-XML carries structured
authors with ORCID iDs and affiliations, funding, DOIs, handles, and
open-access statements that Dublin Core cannot. For a CERIF repository, pass
the prefix:

```python
works = await canon.harvest(
    "https://ris.utwente.nl/ws/oai",
    metadata_prefix="oai_cerif_openaire",
    set_spec="openaire_cris_publications",
    limit=100,
)
```

`oai_dc` stays the default prefix for every repository. Under the CERIF
prefix, publications become works, products (datasets and software) become
works of that type, and person and organization-unit records become person
and organization records; a project record is logged and skipped, because
projects come from the dedicated project sources. COAR URIs for resource
types map to the canonical work types, and COAR URIs for access rights set
`is_oa`.

## Keep the raw data and fuse again offline

With a store, `Canon` saves every HTTP response body and every source record
in one SQLite file:

```python
from bibliocanon import Canon, EntityKind, FusionPolicy, Store

async with Canon(store="canon.sqlite") as canon:
    await canon.works(dois)

with Store("canon.sqlite") as store:
    policy = FusionPolicy(fields={"work.venue": ("openalex", "crossref")})
    works = store.fuse(policy, kind=EntityKind.WORK)
```

`Store.fuse` rebuilds the entities from the stored records without network
access, so that you can try another `FusionPolicy` on the same data.
`Store.response_body(record.response_id)` returns the bytes the source sent
for a record. `Store.response_meta(id)` returns the method, URL, status,
and fetch time of one stored response, and `Store.stats()` counts the rows
per table and per source.

## Reuse stored answers

Every ask of a source is saved in the store with its outcome: which records
it found, that the identifier was unknown, or that it failed. Each ask also
keeps the failures it carried (fetch errors, adapter failures, and
non-fatal notes), and an answer served from the store carries the same
notes as when it was fresh. Pass
`max_age` to `Canon` or `Resolver` to skip sources whose saved answer is
newer than `max_age`:

```python
from datetime import timedelta

async with Canon(store="canon.sqlite", max_age=timedelta(days=7)) as canon:
    await canon.works(dois)
```

A source whose latest answer for an identifier is younger than `max_age`
answers from the store, and its `Ask` carries `cached=True`. Failed asks are
never reused; the source is asked again. Without `max_age`, every resolve
fetches as before. `Store.forget()` deletes stored asks, records,
and the responses that nothing refers to anymore, filtered by `source`,
`kind`, or `older_than`, and returns how many rows it removed.

The store also answers questions offline. `Store.keys_linking(pid)` returns
the record keys whose links carry one identifier, narrowed by link kind or
entity kind; feed the keys back through `Store.records_by_keys()` to get the
full records without touching the network:

```python
from bibliocanon import LinkKind, Pid, Store

with Store("canon.sqlite") as store:
    keys = store.keys_linking(Pid.of("doi", "10.1038/nature12373"), kind=LinkKind.SAME)
    records = store.records_by_keys(keys)
```

By default every ask builds its clients through each source's own factory.
Pass `clients=` to `Canon` or `Resolver` to control that: a source name
mapped to a ready client is shared across every ask and is never closed by
bibliocanon, and a name mapped to a zero-arg factory is built per ask. Use
it for a per-user API key, an `add_response_listener` hook, or one shared
paced client (a ready client keeps its rate limit between asks):

```python
from bibliofabric.openalex import OpenAlexClient

client = OpenAlexClient()  # reads OPENALEX_API_KEY like any other ask

async with Canon(store="canon.sqlite", clients={"openalex": client}) as canon:
    await canon.works(dois)
```

Every HTTP client goes through this mapping: the per-source clients, the
`doi.org` registration-agency lookup under the `"doi.org"` key, and the
OAI-PMH harvest client under the `"oai"` key of `Canon.harvest`.

### Inject a per-source HTTP cache

A factory can build the client with the cache settings of the embedding
application. Explicit keyword arguments override the environment, and the
remaining settings (credentials such as `OPENALEX_API_KEY`, pacing) are
still read from the environment as usual:

```python
from bibliofabric.crossref import CrossrefClient, CrossrefSettings


def crossref_factory():
    return CrossrefClient(
        CrossrefSettings(
            cache_enabled=True,
            cache_sqlite_path="cache/crossref.sqlite3",
            cache_ttl=604800,
        )
    )


async with Canon(clients={"crossref": crossref_factory}) as canon:
    await canon.works(dois)
```

This replaces the older pattern of pointing clients at a shared cache
through `{PREFIX}CACHE_SQLITE_PATH` environment variables (for example
`OPENALEX_CACHE_SQLITE_PATH`): a factory names the cache in code, keeps
the env-based credentials, and never leaks into other processes.

## Follow the trace

Each ask of one source in one round is an `Ask` with the identifiers it
covered, what was found, what failed, how long it took, the ids of the
stored responses, and `identifier_used`, the identifier a source reached a
requested identifier through (for example the PMCID it looked up for a DOI).
You can read them in two ways:

```python
from bibliocanon import Canon

canon = Canon(on_ask=print)
results = await canon.works(dois)
results[0].asks  # the asks that involved this entity's identifiers
```

`on_ask` runs as each ask completes, so that a dashboard can stream the
asks as they happen. `Resolution.asks` holds the asks that involved the
identifiers of the resolved entity, or of the query when no entity was
found.

## Explain the fusion rules

`explain(kind, field)` returns a `RuleInfo` that says, in one sentence, how
the value of a field is chosen, with the source order, the comparison
function, and its rule:

```python
from bibliocanon import EntityKind, explain

info = explain(EntityKind.WORK, "title")
info.description  # "Takes the value of the first source in the order ..."
```

`explain_all(kind)` lists every fused field in field order.
`join_evidence(records)` lists, for the records of one cluster, which
shared identifier joins each pair as a `JoinEdge`.

## Change which source wins

A `FusionPolicy` holds the order of sources per kind and per field. Kinds
without an entry in `kinds` use `DEFAULT_ORDER`, and fields without an
entry in `fields` use their kind's order or `DEFAULT_FIELD_ORDER`. Field
keys are `<kind>.<field>`:

```python
from bibliocanon import EntityKind, FusionPolicy

policy = FusionPolicy(
    kinds={EntityKind.PERSON: ("openalex", "orcid", "openaire", "wikidata")},
    fields={"work.abstract": ("openalex", "crossref")},
)
```

## Export citations

`to_bibtex(work)` returns one BibTeX entry and `to_csl_json(work)` one
CSL-JSON item. Both drop provenance, funding, and conflicts. The `_many`
variants join them for a list of works, and `to_skg_if(entities)` writes any
mix of entity kinds as one RDA SKG-IF JSON-LD document, with each entity's
canonical id as its `local_identifier`.

`to_parquet(entities)` writes the same mix as one Apache Parquet file: one
row per entity with its identifiers as `scheme`/`value` pairs and the full
entity as a JSON `payload` column, for DuckDB and dataframe pipelines. It
needs the `parquet` extra (`pip install 'bibliocanon[parquet]'`).

## Curate the fused data

Fusion leaves two judgments to a person: it keeps reporting disagreements
that a person has already triaged, and it cannot tell which source has the
right value. Curated state lives in the `Store`, so it survives later
fusion runs:

```python
from bibliocanon import Dismissal, EntityKind, Pin, Store

with Store("canon.sqlite") as store:
    store.add_dismissal(
        Dismissal(
            kind=EntityKind.WORK,
            field="title",
            sources=("crossref", "openalex"),
            level="conflict",
            reason="known_difference",
        )
    )
    store.add_pin(
        Pin(
            kind=EntityKind.WORK,
            canonical_id=work.canonical_id,
            field="title",
            source="openalex",
            note="OpenAlex has the corrected title",
        )
    )
```

A dismissal names a field, the source pair it is between (empty for any
pair), and a level. Dismissing a conflict also covers minor disagreements
of the same field. `discrepancies(entities, dismissals=...)` drops the
matching items; `store.dismissals()` lists what is stored. A pin sets one
field of one entity to one source's value, or to an explicit value.
`store.fuse()` applies the stored pins after fusion; pass `curated=False`
to see the raw fusion.
Every pinned field's provenance carries `pinned=True` and the chosen source
(`["curator"]` for explicit values), so reports can show what a person set.

`store.what_if(policy, kind)` answers "what would another policy change?" It
fuses the stored records with the default policy and with `policy`, both with
pins applied, and returns one `FusionChange` per changed field with the
before and after values and their sources. `FusionPolicy.to_json()` and
`FusionPolicy.from_json()` carry a policy through JSON, which is what the
dashboard's what-if form sends.

## Fuse records you fetched yourself

The adapters in `bibliocanon.adapters.<kind>` map one typed client model to
a `SourceRecord`. `fuse(records)` clusters the records on shared
identifiers, kind by kind, and returns one canonical entity per cluster.
`Canon.enrich(records)` does the same after asking the sources about the
records' identifiers.

`doi_map(client, openalex_ids)` maps OpenAlex work ids to bare DOIs in
batched `works.batch_get` calls (100 ids per call), so edges named by
OpenAlex id can meet edges named by DOI:

```python
from bibliocanon import doi_map

dois = await doi_map(openalex_client, work.referenced_works)
```

The script `packages/bibliocanon/examples/resolve_dois.py` resolves a few
DOIs and prints their discrepancies and BibTeX.
`packages/bibliocanon/examples/resolve_entities.py` resolves one entity of
each kind and writes a discrepancy report as Markdown and CSV.

## Merge citation edges and version groups

`merge_edges` turns per-source citation observations into one edge per
work pair. Each merged edge lists the sources that reported it (its
`confidence`), and an edge read from the citing work's own reference
list outranks one inferred from a citation list:

```python
from bibliocanon import EdgeObservation, merge_edges

edges = merge_edges(
    [
        EdgeObservation("W1", "W2", "openalex", from_reference_list=True),
        EdgeObservation("W1", "W2", "opencitations"),
    ]
)
edges[0].confidence  # 2: two sources agree on this edge
```

A preprint and its version of record stay two works joined by a version
link. `version_groups(works)` collects the groups, and `rollup_edges`
maps both ends of every edge to its group's representative (the member
with the latest year), so a citation of the preprint counts for the
version of record without merging the two works:

```python
from bibliocanon import rollup_edges, version_groups

groups = version_groups(fused_works)
display_edges = rollup_edges(edges, groups)
```

## Group topics from different schemes

One work carries topics from several schemes (OpenAlex topics, MeSH,
SDG keywords). `group_topics` merges the chips that are the same term:
first identical normalized labels, then a crosswalk of known links,
then embedding similarity at a threshold, each chip keeping how it
joined its group. `coassignment_counts` counts, over many works, which
term pairs from different schemes co-occur, and
`association_measures` turns one count into P(B|A), PMI, and Jaccard.
Those numbers decide which pairs enter the crosswalk:

```python
from bibliocanon import coassignment_counts, group_topics

pairs = coassignment_counts(works_topics)
groups = group_topics(work.topics, crosswalk=crosswalk)
```

Labels are compared with `normalize_label` (casefolded, diacritics
folded, punctuation dropped), the same rule fusion uses to merge
topics.
