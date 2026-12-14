---
title: "Venue model trial against journal-browser data"
---

# Venue model trial against journal-browser data

Before bibliocanon replaces the journal-browser's own venue fusion (the
DOAJ and OpenAlex `has_apc` cascade, the diamond and gold classification,
and the curation report), we ran bibliocanon's venue model against real
journal-browser data. The sections below record the method, the sample, the
agreement numbers, every disagreement with its cause, and a recommendation.

## Method

The journal-browser classifies each journal in its Postgres `journals`
table from harvested evidence. The evidence covers DOAJ membership and
DOAJ's `has_apc` answer (from the DOAJ CSV dump), OpenAlex `is_oa`,
`is_in_doaj`, and list prices, OpenAPC cost aggregates, OpenAIRE's
diamond flag per work, and the venue color observed in recent works. The
classification logic lives in `backend/src/journal_browser/services/search/classify.py`.

We exported a stratified sample of 61 journals from the live database
(`docker exec journal-browser-db-1 psql` on 2026-12-11) and kept the
journal-browser's own field values beside each record. We then resolved
every ISSN through `Canon.venue` on the published bibliofabric 0.16.0
clients, against the live APIs (ISSN Portal, DOAJ, Crossref, OpenAlex,
Wikidata), and recorded the raw HTTP bodies in a throwaway SQLite store.
Finally we compared field by field and traced each disagreement back to
the recorded payloads.

The strata were 14 diamond, 14 gold, 8 hybrid (deal covered), 6 generic
(open access with no model evidence), 12 subscription, 1 green-observed,
and 8 seeded-random extras. Selection within a stratum was deterministic
(ordered by an MD5 of the ISSN-L and a fixed seed). Manual overrides exist
only for `deals.cap_usage` (5 rows), so no journal-field overrides entered
the sample.

## Agreement

All 61 journals resolved successfully; no source failed for any of them,
and every fused ISSN-L matched the queried one.

| Field | Sample | Agreement | Disagreements |
|---|---|---|---|
| ISSN-L | 61 | 61 | 0 |
| DOAJ status (`in_doaj`) | 61 | 61 | 0 |
| `has_apc` (DOAJ-listed only) | 23 | 22 | 1 |
| APC amount and currency (DOAJ states one) | 11 | 11 | 0 |
| OA model, shared vocabulary | 61 | 49 | 12 |
| Title (exact string) | 61 | 7 | 54 |
| Publisher (exact string) | 61 | 12 | 49 |

The OA model needs vocabulary translation. bibliocanon's `oa_model` is
`diamond`, `gold`, `open`, or nothing, while the journal-browser also
classifies `hybrid`, `generic`, and `subscription`. With that translation,
the agreement count includes 9 diamond-to-diamond matches, 12
gold-to-gold matches, 7 generic-to-open matches, and the 21 hybrid and
subscription journals, for which bibliocanon correctly returns no model.
The remaining 12 disagreements split into 9 policy differences and 3
upstream conflicts (below).

DOAJ states 11 APC amounts, and all 11 agreed exactly, including
currency: 1500 CNY, 1200 EUR, 870 USD, 1660 USD, 2390 GBP, 420 EUR, 4170
USD, 1000 CHF, 1140 EUR, 400000 IDR, 3200 USD.

## Disagreements by class

### bibliocanon bugs: 0

We traced no disagreement back to a bibliocanon adapter or fusion rule.
The DOAJ adapter carries `has_apc` through faithfully, the fusion picks
DOAJ for charges, and `oa_model` returns diamond on every journal whose
DOAJ record declares no charges. The existing adapter and `oa_model`
tests already cover these paths, so no regression tests were added.

### Journal-browser issues: 2

- Stale DOAJ CSV: `2221-5239` (Islamic Banking and Finance Review) was
  harvested on 2026-12-06 with `has_apc = true` and 20000 PKR, while the
  DOAJ API on 2026-12-11 returns `has_apc: false`. The CSV snapshot can
  drift from the API between follow runs; a re-harvest fixes it.
- Junk OpenAlex title: `2786-9377` carries an issue-level label ("Vol 3
  No 4 (2024) Plant Science...") as its OpenAlex `display_name`. The
  bibliocanon title from the ISSN Portal is the correct journal name.
  The journal-browser shows OpenAlex titles, so it displays the
  issue-level string. Two sampled journals also had no OpenAlex publisher
  at all, while bibliocanon supplies one from DOAJ or the ISSN Portal.

### Upstream disagreements: 3

- DOAJ against OpenAlex on charges (2): `1433-8351` (Living Reviews in
  Relativity) and `1867-4828` (Journal of Internet Services and
  Applications) are declared `has_apc: false` by DOAJ, while OpenAlex
  carries an APC price (960 to 1490 USD). The journal-browser's gold
  split counts any OpenAlex price as charge evidence, so both show as
  gold; bibliocanon follows DOAJ's explicit no-fee declaration and
  returns diamond.
- DOAJ CSV against DOAJ API (1): the `2221-5239` case above is also an
  upstream conflict between the two DOAJ channels.

### Policy differences: 9 plus two systematic

- Observed diamond (9): these journals are absent from DOAJ (the API
  returns no record, which matches the journal-browser's `doaj_in_doaj =
  false`), yet recent works publish there without charges, and the
  journal-browser's `oa_status_observed` marks them diamond.
  bibliocanon has no works-observed channel, so its `oa_model` says
  `open` (open access, model unknown). Both are correct within their own
  evidence base.
- Hybrid (8): bibliocanon's `oa_model` does not model hybrid journals;
  `open_access` is true only for fully open venues, so a hybrid journal
  correctly yields no model. The journal-browser classifies them from
  deal coverage, which bibliocanon does not know about.
- Title and publisher source order (54 titles, 49 publishers, all
  stylistic): bibliocanon's authority order picks the ISSN Portal key
  title (trailing periods, original-language forms such as "Pesquisa
  odontológica brasileira") and the DOAJ or Portal publisher; the
  journal-browser shows OpenAlex display names and publisher lineage
  roots ("Elsevier BV" against "Elsevier"). Neither record is wrong, but
  the display differs on most journals.
- Charge evidence order (2, the upstream cases above): the
  journal-browser deliberately treats an OpenAlex list price as charge
  evidence even when DOAJ declares the journal free. If that is not
  wanted, the `_CHARGED` clause in `classify.py` could defer to an
  explicit DOAJ no-fee declaration first.

One gap remains on the bibliocanon side. When DOAJ declares no charges
but OpenAlex carries a price, fusion leaves `has_apc = false` beside an
`apc` amount from OpenAlex. `oa_model` still returns diamond because it
checks `has_apc` first, so the classification is right, but the pair
reads oddly. Suppressing the OpenAlex amount when `has_apc` is false
would make the entity self-consistent.

## Recommendation

bibliocanon can replace the DOAJ and OpenAlex `has_apc` cascade and the
diamond and gold classification now. On every field where the two systems
read the same registries, the sample agreed exactly: DOAJ status 61 of
61, `has_apc` 22 of 23 (the one miss is stale harvest data on the
journal-browser side), APC amounts 11 of 11, ISSN-L 61 of 61, and no
unresolved journals.

Three parts of the journal-browser's venue fusion must stay local:

- The works-observed OA color (`oa_status_observed`) supplies the
  diamond and gold evidence for journals outside DOAJ. bibliocanon has
  no works channel, and 9 of the 61 sample journals were classified only
  through it.
- Deal-based hybrid classification and the curation report depend on
  institution-scoped deal data that bibliocanon does not model.
- Display titles and publishers stay local unless the caller passes a
  `FusionPolicy` with OpenAlex first for `venue.name` and
  `venue.publisher`; bibliocanon's default order picks ISSN Portal and
  DOAJ forms.

To adopt the fused venue model, call `Canon.venues` with a
journal-browser policy (OpenAlex first for display fields, defaults for
charges) over the ISSNs that the journal-browser already holds, and keep
the local observed color and deal logic beside the fused `has_apc` and
`oa_model`. The polite run took about 5 minutes for 61 journals, mostly
ISSN Portal calls (2 to 3 per journal). A full sweep of the 177k-journal
table should therefore go through the store in batches, not as one live
run.
