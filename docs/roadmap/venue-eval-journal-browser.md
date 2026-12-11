---
title: "Venue model trial against journal-browser data"
---

# Venue model trial against journal-browser data

Before bibliocanon replaces the journal-browser's own venue fusion (the
DOAJ and OpenAlex `has_apc` cascade, the diamond and gold classification,
and the curation report), we ran bibliocanon's venue model against real
journal-browser data. This note records the method, the sample, the
agreement numbers, every disagreement with its cause, and a
recommendation.

## Method

The journal-browser classifies each journal in its Postgres `journals`
table from harvested evidence: DOAJ membership and DOAJ's `has_apc`
answer (from the DOAJ CSV dump), OpenAlex `is_oa`, `is_in_doaj`, and list
prices, OpenAPC cost aggregates, OpenAIRE's diamond flag per work, and
the venue color observed in recent works. The classification case lives
in `backend/src/journal_browser/services/search/classify.py`.

We exported a stratified sample of 61 journals from the live database
(`docker exec journal-browser-db-1 psql` on 2026-12-11), keeping the
journal-browser's own field values beside each record. We then resolved
every ISSN through `Canon.venue`, running on the published bibliofabric
0.16.0 clients, against the live APIs (ISSN Portal, DOAJ, Crossref,
OpenAlex, Wikidata), with the raw HTTP bodies recorded in a throwaway
SQLite store. Finally we
compared field by field and traced each disagreement back to the recorded
payloads.

The sample strata: 14 diamond, 14 gold, 8 hybrid (deal covered), 6
generic (open access with no model evidence), 12 subscription, 1
green-observed, and 8 seeded-random extras. Selection within a stratum
was deterministic (ordered by an MD5 of the ISSN-L and a fixed seed).
Manual overrides exist only for `deals.cap_usage` (5 rows), so no
journal-field overrides entered the sample.

## Agreement

All 61 journals resolved; no source failed for any of them, and every
fused ISSN-L matched the queried one.

| Field | Sample | Agreement | Disagreements |
|---|---|---|---|
| ISSN-L | 61 | 61 | 0 |
| DOAJ status (`in_doaj`) | 61 | 61 | 0 |
| `has_apc` (DOAJ-listed only) | 23 | 22 | 1 |
| APC amount and currency (DOAJ states one) | 11 | 11 | 0 |
| OA model, shared vocabulary | 61 | 49 | 12 |
| Title (exact string) | 61 | 7 | 54 |
| Publisher (exact string) | 61 | 12 | 49 |

The OA model needs vocabulary translation: bibliocanon's `oa_model` is
`diamond`, `gold`, `open`, or nothing, while the journal-browser also
classifies `hybrid`, `generic`, and `subscription`. Counted as agreement:
9 diamond to diamond, 12 gold to gold, 7 generic to open, and the 21
hybrid and subscription journals where bibliocanon correctly returns no
model. The 12 remaining split into 9 policy differences and 3 upstream
conflicts (below).

The 11 APC amounts that DOAJ states agreed exactly, including currency:
1500 CNY, 1200 EUR, 870 USD, 1660 USD, 2390 GBP, 420 EUR, 4170 USD,
1000 CHF, 1140 EUR, 400000 IDR, 3200 USD.

## Disagreements by class

### Bibliocanon bugs: 0

No disagreement traced back to a bibliocanon adapter or fusion rule. The
DOAJ adapter carries `has_apc` through faithfully, the fusion picks DOAJ
for charges, and `oa_model` returns diamond on every journal whose DOAJ
record declares no charges. The existing adapter and `oa_model` tests
already cover these paths, so no regression tests were added.

### Journal-browser issues: 2

- Stale DOAJ CSV: `2221-5239` (Islamic Banking and Finance Review) was
  harvested on 2026-12-06 with `has_apc = true` and 20000 PKR, while the
  DOAJ API on 2026-12-11 returns `has_apc: false`. The CSV snapshot can
  drift from the API between follow runs; a re-harvest fixes it.
- Junk OpenAlex title: `2786-9377` carries an issue-level label ("Vol 3
  No 4 (2024) Plant Science...") as its OpenAlex `display_name`. The
  bibliocanon title from the ISSN Portal is the correct journal name.
  The journal-browser shows OpenAlex titles, so it displays the junk
  string. Two sampled journals also had no OpenAlex publisher at all,
  where bibliocanon supplies one from DOAJ or the ISSN Portal.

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
  returns no record, matching the journal-browser's `doaj_in_doaj =
  false`), yet recent works publish there without charges, and the
  journal-browser's `oa_status_observed` marks them diamond.
  Bibliocanon has no works-observed channel, so its `oa_model` says
  `open` (open access, model unknown). Both are correct within their own
  evidence base.
- Hybrid (8): bibliocanon's `oa_model` does not model hybrid journals;
  `open_access` is only true for fully open venues, so a hybrid journal
  correctly yields no model. The journal-browser classifies them from
  deal coverage, which bibliocanon does not know about.
- Title and publisher source order (54 titles, 49 publishers, all
  stylistic): bibliocanon's authority order picks the ISSN Portal key
  title (trailing periods, original-language forms such as "Pesquisa
  odontológica brasileira") and the DOAJ or Portal publisher; the
  journal-browser shows OpenAlex display names and publisher lineage
  roots ("Elsevier BV" against "Elsevier"). No wrong records, but the
  display differs on most journals.
- Charge evidence order (2, the upstream cases above): the
  journal-browser deliberately treats an OpenAlex list price as charge
  evidence even when DOAJ declares the journal free. If that is not
  wanted, the `_CHARGED` clause in `classify.py` could defer to an
  explicit DOAJ no-fee declaration first.

A smaller wart on the bibliocanon side: when DOAJ declares no charges
but OpenAlex carries a price, fusion leaves `has_apc = false` beside an
`apc` amount from OpenAlex. `oa_model` still returns diamond because it
checks `has_apc` first, so the classification is right, but the pair
reads oddly. Suppressing OpenAlex amounts when `has_apc` is false would
make the entity self-consistent.

## Recommendation

Bibliocanon can replace the DOAJ and OpenAlex `has_apc` cascade and the
diamond and gold classification now. On every field where the two systems
read the same registries the sample agreed exactly: DOAJ status 61 of 61,
`has_apc` 22 of 23 (the one miss is stale harvest data on the
journal-browser side), APC amounts 11 of 11, ISSN-L 61 of 61, and no
unresolved journals.

Three parts of the journal-browser's venue fusion must stay local:

- The works-observed OA color (`oa_status_observed`), which supplies the
  diamond and gold evidence for journals outside DOAJ. Bibliocanon has
  no works channel; 9 of the 61 sample journals classified only through
  it.
- Deal-based hybrid classification and the curation report, which depend
  on institution-scoped deal data bibliocanon does not model.
- Display titles and publishers, unless the caller passes a
  `FusionPolicy` with OpenAlex first for `venue.name` and
  `venue.publisher`; bibliocanon's default order picks ISSN Portal and
  DOAJ forms.

A practical adoption path: call `Canon.venues` with a journal-browser
policy (OpenAlex first for display fields, defaults for charges) over the
ISSNs the journal-browser already holds, and keep the local observed
color and deal logic beside the fused `has_apc` and `oa_model`. Note the
request volume: the polite run took about 5 minutes for 61 journals,
mostly ISSN Portal calls (2 to 3 per journal), so a full sweep of the
177k-journal table should go through the store in batches, not one live
run.
