---
title: "bibliocanon"
---

# bibliocanon

bibliocanon asks several bibliofabric clients for the same works and fuses
their records into one typed `Work` per work. Each field of a `Work` names the
source that supplied it, the values of the other sources, and whether they
disagree. The package lives in this repository as a second workspace member
and is not published to PyPI.

This page shows how to use it. The [design page](design.md) explains the
rules and the trial data behind them, and the [API reference](reference.md)
lists every class.

## Resolve DOIs

`WorkResolver.resolve` takes DOIs in any common spelling and returns one
`FusionResult` per distinct DOI, in input order:

```python
import asyncio

from bibliocanon import WorkResolver


async def main() -> None:
    results = await WorkResolver().resolve(["10.1002/adma.201806590"])
    work = results[0].work
    print(work.title, work.issued, work.venue)
    print(sorted(work.records))


asyncio.run(main())
```

By default the resolver asks OpenAlex, Crossref, DataCite, OpenAIRE, and
OpenCitations Meta. It looks up the registration agency of each DOI first,
so Crossref is asked only for Crossref DOIs and DataCite only for DataCite
DOIs. Pass `sources=` to choose others; `bibliocanon.SOURCES` lists every
source it knows, including Europe PMC. Each client reads its usual
settings, so the `OPENALEX_API_KEY` and `CROSSREF_MAILTO` variables from
your `.env` apply.

A source that fails does not fail the call. `FusionResult.failures` lists
one `SourceFailure` per failed source, and `retryable` tells you whether
asking again later may help (rate limits, timeouts, server errors).

## Find disagreements

`Work.conflicts()` returns the fields where sources disagree, and
`Work.provenance` holds the entry for every field:

```python
for name, entry in work.conflicts().items():
    print(name, entry.chosen, entry.values)
```

Pass `include_minor=True` to see minor differences as well, such as an
online date and a print date one year apart, or a review that Crossref types
as an article. Citation counts and open-access status are never combined;
`work.metrics` keeps one `SourceMetrics` per source.

## Keep the raw data and re-fuse offline

With a `Store`, the resolver saves every HTTP response body and every source
record in one SQLite file:

```python
from bibliocanon import FusionPolicy, Store, WorkResolver

with Store("canon.sqlite") as store:
    results = await WorkResolver(store=store).resolve(dois)

with Store("canon.sqlite") as store:
    works = store.fuse(FusionPolicy(fields={"venue": ("openalex", "crossref")}))
```

`Store.fuse` rebuilds the works from the stored records without network
access, so you can try another `FusionPolicy` on the same data.
`Store.response_body(record.response_id)` returns the bytes the source sent
for a record.

## Change which source wins

A `FusionPolicy` holds the order of sources for each field. Fields without
an entry use `DEFAULT_AUTHORITY` (Crossref, DataCite, OpenAlex, OpenAIRE,
Europe PMC, OpenCitations Meta). Author ORCIDs use the `orcid` entry, which
defaults to `DEFAULT_ORCID_AUTHORITY`. Setting `fields` replaces the default
entries, so keep `orcid` when you add others:

```python
from bibliocanon import DEFAULT_ORCID_AUTHORITY, FusionPolicy

policy = FusionPolicy(
    fields={"orcid": DEFAULT_ORCID_AUTHORITY, "abstract": ("openalex", "crossref")}
)
```

## Export citations

`to_bibtex(work)` returns one BibTeX entry and `to_csl_json(work)` one
CSL-JSON item. Both drop provenance, funding, and conflicts.

## Fuse records you fetched yourself

The adapters in `bibliocanon.adapters` map one typed client model to a
`SourceRecord`. `fuse(records)` clusters the records on shared identifiers
and returns one `Work` per cluster:

```python
from datetime import UTC, datetime

from bibliocanon import fuse
from bibliocanon.adapters import crossref, openalex

now = datetime.now(UTC)
records = [openalex.to_record(oa_work, fetched_at=now)]
records += [crossref.to_record(cr_work, fetched_at=now)]
works = fuse(records)
```

The script `packages/bibliocanon/examples/resolve_dois.py` resolves a few
DOIs against the live APIs and prints their conflicts and BibTeX.
