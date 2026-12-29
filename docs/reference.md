---
title: "bibliocanon API reference"
---

# bibliocanon API reference

## Canon

::: bibliocanon.canon

## Resolver

::: bibliocanon.resolver

An `Ask` carries `identifier_used`, the identifier each source reached a
requested pid through, keyed by the pid, both as `scheme:value`. It is empty
when every pid was asked for directly.

Every `SourceFailure` has a `failure_class`, a `FailureClass` from a closed
set: `not-configured`, `auth`, `rate-limit`, `quota`, `network`, `upstream`,
`changed`, `not-found`, `blocked`, `withheld`, `bug`. `blocked` means the
source answered a bot challenge instead of the record. `withheld` means the
source holds the record and refuses to serve it to this client. Neither is a
miss, a retry does not help either, and both have the owner `none`.

## Discrepancies

::: bibliocanon.discrepancies

## Citation edges

::: bibliocanon.edges

## Version groups

::: bibliocanon.versions

## Topic merge

::: bibliocanon.topics

## Curation

::: bibliocanon.curation

## Shared model

::: bibliocanon.model

## Source records

::: bibliocanon.record

## Works

::: bibliocanon.work

## Persons

::: bibliocanon.person

## Person matching

::: bibliocanon.person_match

## Organizations

::: bibliocanon.organization

## Venues

::: bibliocanon.venue

## Projects

::: bibliocanon.project

## Identity

::: bibliocanon.identity

## Fusion

::: bibliocanon.fusion

## Fusion rules

::: bibliocanon.rules

## Repository harvest

::: bibliocanon.harvest

## Store

::: bibliocanon.store

Two columns are added to a store made before they existed, the next time it
opens. `asks.identifier_used` keeps the routed identifiers of an ask as a
JSON object, read back as `StoredAsk.identifier_used`. `responses.sha256`
keeps the SHA-256 of the body as received, taken before compression, read
back as `ResponseMeta.sha256`. Rows written before a column existed keep
its default: `{}` for `identifier_used` and NULL for `sha256`.

## Sources

::: bibliocanon.sources

## Deposit ownership

::: bibliocanon.links

## Vocabularies

::: bibliocanon.vocab

## Ontology resolution

::: bibliocanon.ontology

## Exports

::: bibliocanon.export

## Offline quality tools

::: bibliocanon.trust

::: bibliocanon.benchmarks

::: bibliocanon.dedup
