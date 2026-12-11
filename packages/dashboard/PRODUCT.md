# Product

<!-- impeccable:product-schema 1 -->

## Platform

web (local tool: `uv run bibliofabric dashboard` serves it on 127.0.0.1)

## Users

Primary user: a metadata curator at a university library, a funder, or a
research information office. They compare what OpenAlex, Crossref, DataCite,
ORCID, ROR, OpenAIRE, Wikidata, the ISSN Portal, and repositories say about
one work, person, organization, journal, or grant. They need to decide which
value is right, explain that decision to a colleague, and report the wrong
values to the source that holds them. Many work in the Dutch Open Research
Information (ORI) programme, where PID adoption and metadata quality are
monitored across the sector.

Secondary user: a developer who uses the bibliofabric Python library and wants
to try a client call, see the typed result next to the raw response, and
export it.

## Product Purpose

The dashboard shows the best available record for an entity and the evidence
behind every value in it. bibliocanon fuses the records of several sources;
the dashboard makes that fusion checkable: each value names its source and
the rule that chose it, each disagreement lists every source's value and
where to report a fix, and each step of the resolution (which source was
asked for which identifier, which records were joined by which identifier)
is on screen. Success means a curator can answer "where does this value come
from, and do the sources agree?" for any field in under a minute, and export
the disagreements of a batch for follow-up.

## Positioning

Existing tools show one source at a time (each source's own website) or a
merged record without its evidence (aggregators, CRIS systems). This tool
shows the merged record and the evidence together, runs locally on open
data, and keeps every HTTP response it used. It is open source, part of the
bibliofabric project.

## Operating Context

- Runs on the user's own machine; one user, no login. Data, settings, and
  API keys stay in a local data folder.
- Used on a desktop or laptop screen for long sessions of comparison work.
  Tablet widths must work; phones are not a target.
- Sources are slow and rate-limited: the tool reuses stored answers and says
  when a value comes from storage and how old it is.

## Capabilities and Constraints

- Surfaces: canon home (resolve one or many identifiers, harvest an OAI-PMH
  repository), canon batch view, canon entity page, client explorer, history,
  settings.
- Every value shown outside a raw response carries its source and its
  retrieval date.
- Exports: JSON, NDJSON, CSV, Parquet, and pickle for client results; JSON,
  CSV, and Markdown for discrepancy lists.

## Brand Commitments

- Name: **bibliofabric dashboard**. The library name stays lower case.
- Visual language shared with Open Journal Browser (same author): signal
  orange accent on civic neutrals, Inter and Montserrat.

## Product Principles

- Evidence next to every value: source, date, rule.
- Disagreement is the interesting part: make it the easiest thing to find.
- Plain words for curators; exact names (field names, identifiers, URLs) one
  hover away for developers.
- Nothing hidden: the raw response behind a value is two clicks away.
