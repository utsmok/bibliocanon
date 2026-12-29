---
title: "bibliocanon design"
---

# bibliocanon design

bibliocanon turns the records that several bibliofabric clients return for
one entity into one canonical, typed record. It handles five kinds of entity:
works, persons, organizations (funders included), venues, and projects.
Every field of a canonical record names the source that supplied it, the
sources that disagreed, and why the winner won. The sections below explain
the design and the measurements behind each rule. The
[roadmap page](roadmap/canonical-fusion.md) describes the target
architecture; bibliocanon departs from that roadmap in several places
described here.

## The evidence base

The rules below come from four inputs.

- **A works trial.** 74 University of Twente works with a DOI, sampled from
  OpenAlex across eight work types (articles, chapters, datasets, preprints,
  reviews, dissertations, books, other) and two years (2019 and 2024), were
  fetched from OpenAlex, Crossref, DataCite, OpenAIRE, OpenCitations Meta,
  Semantic Scholar, and Europe PMC on 2026-12-11.
- **An entities trial.** On the same day, 30 ORCID iDs, 40 ROR ids, 30
  funders, 40 ISSNs, and 30 award codes taken from those works were fetched
  from every bibliofabric client that holds the kind, and 83 work DOIs were
  looked up in the OAI-PMH endpoints of Zenodo, arXiv, HAL, and the
  University of Twente. Findings below cite the numbers of this trial.
- **Seven earlier projects** that combined the same sources:
  ut-metadata, journal-browser, metamerger, data-retrieval, syntheca,
  ut-publication-dashboard, and the oa-paper monitor. Their lessons, and the
  mistakes that they had to undo, set several defaults.
- **Published practice** on entity resolution for scholarly metadata:
  the matching rules of OpenAlex, OpenAIRE, and Crossref, ROR's affiliation
  matching, and the ISSN-L and Funder Registry documentation.

The scripts and the raw HTTP bodies of both trials stay outside the
repository. Coverage of works followed the DOI registration agency. Crossref
registered 59 of the 74 DOIs and DataCite 15; OpenAlex returned all 74,
OpenAIRE 69, Crossref 59, OpenCitations Meta 48, and DataCite 15.

## One typed facts model per kind

Each kind has a facts class (`WorkFacts`, `PersonFacts`,
`OrganizationFacts`, `VenueFacts`, `ProjectFacts`) with the same fields as
its canonical class, and every field is optional. Each source adapter is one
function from a typed bibliofabric model to a `SourceRecord` that holds one
facts object. Fusion then works field by field over one schema per kind,
instead of over the schema of each source.

The adapter is the only place that handles the quirks of a source, and `ty`
checks it against the client model. The works trial showed why that check is
needed. A first comparison script read dumped dictionaries and looked up
Crossref author ORCIDs under the key `ORCID`. The Crossref model names the
field `orcid`, so the script found 0 Crossref ORCIDs instead of 82, and
nothing failed. An adapter that reads `author.orcid` from the model cannot
make that mistake silently.

The fusion rule of each field sits on the field itself, as `Annotated`
metadata from `bibliocanon.rules`. `authority(compare)` takes the value of
the best-ranked source that has one, and `compare` checks whether the other
values agree, differ in a minor way, or conflict. `union(key)` merges the
items of every source, and `key` identifies items that match. Counts sit in
a separate `metrics` field with one value per source. One generic
`fuse_cluster` serves all five kinds; only work authors need their own
merge, described below.

`authority(compare, check)` also takes an optional `check`, which returns
the reason a value cannot be right whatever the other sources say. The
venue and organization `country` fields reject codes outside ISO 3166-1,
such as the `II` that the ISSN Portal gives for about a hundred journals.
The venue `homepage` field rejects Google Books pages, library catalogue
links, and link-resolver addresses. A rejected value never becomes the
canonical value and does not count toward the conflict level. It stays in
`FieldProvenance.rejected` with its reason, and `discrepancies()` lists it
at conflict level with the reason in `Discrepancy.rejected`, so that it can
be reported to its source.

The roadmap describes per-field `Claim` rows as the storage unit. bibliocanon
stores the facts of each record instead, and derives claims from them on
demand (`facts.claims()`). The two hold the same information, but a facts
object keeps the field types. A stored record loads back through the same
Pydantic model, so offline re-fusion needs no per-field type registry.

## Identity: same, version, part, and related links

The roadmap proposes to merge any two records that share a hard identifier.
The trial shows that such a rule would merge different works.

OpenAIRE folds a whole version family into one research product and lists
every member's identifier on its instances:

- the version of record of `10.1038/s41467-019-10468-7` and its arXiv
  preprint `10.48550/arxiv.1902.06646`;
- a Zenodo concept DOI and its version DOIs;
- arXiv `1907.11034` together with an LNCS chapter
  (`10.1007/978-3-030-40914-2_10`) and a 2021 journal article
  (`10.1016/j.scico.2021.102678`), which are three publications with
  different dates and venues.

OpenAlex does the same in a smaller way. It puts `ids.arxiv` on the version
of record of three sampled articles, while the arXiv-only records in the
sample stay separate works.

So bibliocanon types every identifier link by what it asserts:

|Kind|Meaning|Examples|
|---|---|---|
|`same`|both identifiers name this record|a record's own DOI; OpenAlex `ids.pmid`, `ids.pmcid`, `ids.mag`|
|`version`|another version of the same work|OpenAIRE extra instance identifiers; OpenAlex `ids.arxiv`; Crossref `has-preprint`, `is-preprint-of`; DataCite `HasVersion`, `IsVersionOf`|
|`part`|a part of, or the container of, this record|Crossref `is-part-of`, `has-part`; DataCite `IsPartOf`, `HasPart`|
|`supplement`|supplementary material|DataCite `IsSupplementTo`, `IsSupplementedBy`, `IsDescribedBy`, `IsDocumentedBy`|
|`related`|any other typed relation|Crossref reviews, comments, references; DataCite `References`, `IsCitedBy`, `IsReferencedBy`|

Clustering runs union-find over `same` links only. The other kinds become
edges between clusters, so a preprint and its version of record keep their
own dates, licenses, and venues while staying connected. The adapter sets
the link kind because that kind depends on both the source and the
identifier scheme. An OpenAlex `pmid` names the same article, whereas an
OpenAlex `arxiv` link does not.

Crossref relations need this care too. One sampled article
(`10.1038/s41467-024-48145-z`) declares its Research Square preprint as
`has-part`. bibliocanon records the link with the kind that the source
asserted and leaves the interpretation to the caller.

DataCite relations take an allowlist. A relation becomes a link when it
says that the record is another version of the named work, material of it
(`bibliocanon.links.OWNED_RELATIONS`), or a citation of it. Every other
relation names somebody's work about the record and links nothing. A 2024
figshare deposit by an unrelated author `IsDerivedFrom` three papers;
reading every relation as ownership filed it as each paper's supplement.
One paper-typed record is material as well. figshare exports a publisher's
"Journal contribution", typically a Word or PDF supplement, with the
general type `JournalArticle`. When it says `IsSupplementTo` another work
and does not call itself a version of that work, bibliocanon types it
`other` with no article kind, not `article` (787,356 such records,
2026-11). Dryad registers its own paper with DataCite as `IsCitedBy`, which
is no ownership. `bibliocanon.links.dryad_owned_relation` reads Dryad's own
`relatedWorks` instead: `primary_article` and `preprint` are the dataset's
paper, a lone `article` is too, and one `article` among several is another
paper that cites the data.

The canonical identifier of a cluster is
`urn:biblio:<kind>:<scheme>:<value>`, built from the highest-ranked
identifier in the cluster. Each kind has its own scheme rank: `doi`,
`pmid`, `pmcid`, `arxiv`, and source identifiers for works; `orcid` first
for persons; `ror` for organizations; `issnl` for venues; and `award` for
projects. The identifier is deterministic, so a rebuild gives the same ids.
journal-browser used a mutable upstream identifier as its primary key and
needed re-key guards and orphan pruning; a cluster key rebuilt from links
avoids that.

### Identifiers that must stay unique

Union-find over shared identifiers merges transitively, so one wrong link
merges two entities. The entities trial found such links in every kind
except organizations:

- 8 of 30 ORCID iDs map to more than one OpenAlex author, and one maps to 9.
  One ORCID iD sits on two Wikidata items.
- An award code alone names awards of several funders. OpenAlex returns the
  SSHRC grant `13681` for a work that NWO funded under VENI `13681`.
- JUFO answers the print ISSN as the ISSN-L when asked with the e-ISSN, on 3
  of 37 journals.

So each kind names the schemes that hold one value per entity
(`Canonical.UNIQUE`): ORCID for persons, ROR for organizations, ISSN-L for
venues, DOI and PMID for works. Clustering never joins two values of such a
scheme, and every record registers its own unique values before any records
join, so a shared scheme that ranks earlier cannot merge records
whose unique values conflict. The record that would join them stays with
the cluster of its own value, and
each cluster involved reports an `IdentityConflict` that names the record.
A wrong split is easier to see and to fix than a wrong merge; OpenAlex's
work matcher states the same principle. A DOI names one work, so an
OpenCitations Meta row that folds a preprint and a republication under one
OMID keeps only its own (asked-for or first) DOI as a `same` link; its
other DOIs arrive as `version` or `related` links. A project's `award` identifier
includes the funder (`EC/101057699`), so two funders' awards with one code
never share an identifier.

### Works without a strong identifier

A repository record without a DOI, PMID, PMCID, or arXiv id would otherwise
stay an orphan cluster. bibliocanon pairs such a cluster with any work of
the same normalized title (20 characters or more), the same family name of
the first author, and a year at most one apart, and lists each pair as a
`DuplicateCandidate`. The pairs never merge. OpenAlex's former rule of title
plus first author's family name joined correctly 77% of the time, which is
good enough to show a candidate and too weak to merge on.

## Works: fusion per field

Every field has one strategy and, for `authority`, an ordered list of
sources. The order is data in a `FusionPolicy`, per kind and per field, so
that you can change it and re-fuse stored records without new requests. The
table lists the work fields; the other kinds use the same strategies.

|Strategy|Fields|Rule|
|---|---|---|
|`authority`|title, subtitle, type, dates, venue, volume, issue, pages, publisher, abstract, language, open-access status, retraction notice|take the value of the highest-ranked source that has one|
|`union`|identifiers, licenses, funding, keywords, topics, locations, references, citing works|merge the values of every source, deduplicated, each item listing its sources|
|`per_source`|citation counts, reference counts, each source's own open-access label, FWCI|keep one value per source side by side and never combine them|
|`any_true`|retracted, free to read|true when any source says true, with that source as evidence|

When several sources name the same union item, fusion collapses them into
one entry: a location is keyed by URL, a topic by name and scheme (MeSH,
OpenAlex topics, SDGs), and a reference by DOI. The highest-ranked source's
values for the item stay, and each later source fills the fields that the
earlier source left empty. A repository copy that OpenAlex lists without a
license gets the license from OpenAIRE, and the item's `sources` lists both.
Locations can also upgrade. When a later source serves the full text on a
URL that another source listed as a landing page, the location becomes a PDF.
References have one exception. OpenAlex names cited works by their OpenAlex
id alone, which cannot match the DOIs that other sources give, so its
`referenced_works` entries drop out when a DOI-bearing source lists
references and stay when none does.

The opt-in `europepmc_fulltext` source donates union fields only: authors,
references, funding, and keywords. It gives no title, date, abstract, type,
or venue, so it can never change an authority value. It adds the byline
details and the reference list that only the full text states.

The default authority order for bibliographic fields is Crossref, DataCite,
OpenAlex, OpenAIRE, then OpenCitations Meta. A DOI is registered with exactly
one agency, so for each work only one of Crossref and DataCite answers and
the registration agency wins without a special case.

OpenCitations Meta ranks last because the trial measured wrong values in it.
Four of 33 venue comparisons disagreed on every ISSN. OpenCitations Meta
gives the venue of an *Advanced Materials* article as *Movement Disorders*,
of a *Nature Energy* article as *Dietetics*, and of a *Nature Communications*
article as *Sociology of Islam*. For one thesis it gives only the subtitle as
the title.

### Counts and labels that never combine

Citation counts differ by design. OpenAlex counted 1.0 to 1.6 times the
Crossref count for every sampled article that has both (for example 362
against 229 for `10.1002/adma.201806590`). Open-access status disagrees as
often. OpenAlex and OpenAIRE use different definitions, and 8 works that
OpenAlex calls `green` are `hybrid` in OpenAIRE. Counts therefore stay
`per_source`, and so does each source's own open-access label in
`metrics`. ut-publication-dashboard and journal-browser reached the same rule
after merged counts produced wrong totals. The fused `oa_status` takes
OpenAlex's value first, because OpenAlex derives it from Unpaywall, which
checks every location; a source that disagrees shows up as a conflict on the
field. One promotion overrides the chosen value. A work whose sources say
`closed` while a repository serves a free copy becomes `green`, because the
status describes where the work is readable.

### Dates are several fields

OpenAlex `publication_date` is the earliest date that OpenAlex holds,
usually the online date. Crossref `issued` can be the print date. The
trial's two year conflicts (`10.1016/j.memsci.2019.117761`: 2019-12-23
online, 2020-03 print) are both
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
the details that it holds for the same person. Each author of another source
is matched by family name; position alone is never enough, a lesson from
metamerger and
ut-metadata, where position-based pairing produced false matches. The match
handles "Family, Given" (OpenAIRE, DataCite) and "Given Family" (OpenAlex,
Crossref).

ORCID iDs are merged as a union. The trial found 816 distinct ORCID iDs over
all sources: 577 in OpenAlex, 475 in OpenAIRE, 325 in OpenCitations Meta,
and 82 in Crossref. OpenAlex alone would miss 239 of them. OpenAIRE marks
157 of its ORCID iDs `orcid_pending`, meaning the ORCID holder has not
confirmed the claim.

When sources give one author different ORCID iDs, the provenance records a
conflict and the `work.author_orcid` source order picks the winner. That
order differs
from the bibliographic one. The trial looked up the ORCID record of both
candidates in 7 such disagreements between OpenAlex and OpenAIRE. The work
was listed in the OpenAIRE candidate's record 4 times and in the OpenAlex
candidate's record never. In one case the OpenAIRE candidate was a different
person with the same family name, and that claim was pending. The default
order is therefore Crossref, DataCite, the JATS full text Europe PMC serves,
OpenAIRE, Europe PMC, OpenAlex, then OpenCitations Meta, and a pending claim
loses to every confirmed one. With
that rule, the 4 verified cases resolve to the ORCID iD that lists the work.

The opt-in `europepmc_fulltext` source reads the JATS document Europe PMC
serves for an open access article. It donates the byline as the publisher
typeset it: ORCID iDs, affiliations with ROR ids, and a `corresponding` flag
on each author. The flag comes from any source that states it, a source that
says nothing leaves it empty, and the address is never kept. The document
also donates its reference list with DOIs, its funding, and its keywords.
Title, dates, and abstract stay with the registration agency and the Europe
PMC search record. A document without a body, such as the stub NCBI serves
when the publisher withholds the full text, is a `withheld` failure, never a
cached absence.

### Funding

Sources name funders with different identifiers: OpenAlex gives ROR ids,
Crossref gives FundRef DOIs, and OpenAIRE gives a funder name with a project
code. A FundRef id maps to ROR through the ROR registry, but the mapping is
many-to-one (ROR lists 5 FundRef ids for the ERC and dozens for the NSFC), so
bibliocanon keeps the source identifier and adds the ROR one beside it rather
than replacing it.

Award codes are dirty. `CRG /2022/006973` and `CRG/2022/006973` are the same
award, and values such as `HORIZON2020` and OpenAIRE's `unidentified` are
not awards. The award key strips spaces and case, and a short list of known
non-award values is dropped. OpenAlex also attaches one award to every funder
of a work (`15204` appears under both KWF and STW), so funding is matched on
the award code first and the funder second.

### Licenses

The same license arrives as `cc-by` (OpenAlex), a Creative Commons URL
(Crossref), `CC BY` (OpenAIRE), and `cc-by-4.0` (DataCite). bibliocanon maps
these forms to SPDX ids and keeps the raw value next to the mapped one.
Publisher text-and-data-mining licenses have no SPDX id and stay raw.

### Types

Each source has its own type vocabulary, and the mapping is a table rather
than code. Crossref `posted-content` and DataCite `Preprint` are preprints;
OpenAIRE `Part of book or chapter of book` is a chapter. Crossref calls
reviews `journal-article`, and OpenAIRE leaves the instance type empty for
11 of 26 sampled articles, so the source type is kept next to the canonical
one. A disagreement among article, review, and preprint is minor, because
Crossref files reviews as articles and an OpenAIRE product can hold a
preprint and its published version together.

`type` answers two questions at once. It says what a work is (an article,
a preprint, a book) and what its text does (it reports research, reviews
it, or corrects it). `article_kind` answers the second question alone,
with `research`, `review`, `case-report`, `guideline`, `comment`,
`letter`, `editorial`, `news`, `correction`, or `other`. A preprint stays
a form and keeps its role. `None` means that no source stated a role.

A kind has one of two evidence levels. A source declares a kind when a
term of its vocabulary means the role, such as `letter` in Crossref or
`Case Reports` in PubMed. A source only implies research when its term
covers most roles, such as `article` in OpenAlex or `journal-article`
without a subtype in Crossref. That kind carries
`article_kind_approximate`. Fusion takes the kind that a source declared,
in the order of the sources. An inferred kind never counts as dissent,
because a generic `article` does not contradict a `review`. Two declared
kinds that differ are a conflict, except a letter against a comment, which
is minor. OpenAlex `paratext` sets `is_paratext` and gives no kind, so a
reader can drop covers and tables of contents without a rule per source.

### Labels of identified entities

Venue and publisher names label an entity whose identity lies in an ISSN or
a registry id. Different names are a minor conflict; only disjoint ISSNs make
a venue conflict. OpenAlex names the venue of book chapters "Springer
eBooks" or "Wiley eBooks" where Crossref gives the book title, OpenAlex says
"arXiv" where OpenAIRE says "CoRR", and Crossref's "Springer Singapore" is
"Springer Science And Business Media Llc" in OpenCitations Meta.

## Source order per kind

`DEFAULT_ORDER` puts the authority of each kind first, and
`DEFAULT_FIELD_ORDER` overrides it for single fields:

|Kind|Default order|Why the first source leads|
|---|---|---|
|Work|Crossref, DataCite, OpenAlex, OpenAIRE, Europe PMC, Europe PMC full text, OpenCitations Meta, OAI-PMH|the DOI registration agency holds the publisher's deposit|
|Person|ORCID, OpenAIRE, OpenAlex, Wikidata|the ORCID record is the person's own statement|
|Organization|ROR, Crossref, OpenAlex, OpenAIRE, Wikidata|ROR curates the registry that the other sources link to|
|Venue|ISSN Portal, DOAJ, Crossref, OpenAlex, Wikidata, OAI-PMH|the ISSN Portal assigns ISSNs and the ISSN-L and holds the key title|
|Project|NIH RePORTER, UKRI GtR, NSF Award Search, Crossref, OpenAIRE, OpenAlex|each funder's database answers only for its own grants and holds the award as granted|

The Europe PMC full text is opt-in. It accepts DOIs and PMCIDs, looks a DOI
up for its PMCID first, and donates only authors with ORCID iDs and ROR
affiliations, references, funding, and keywords. Its rank keeps the
registration agency's author list as the base and lets the full text fill in
the byline details.

Published studies of source coverage agree with this shape. Aggregators
(OpenAlex, OpenAIRE) find the most entities, and registries hold the most
reliable values for the entities that they register, so the aggregators
supply coverage and the registries supply values.

A `FusionPolicy` can restrict who donates canonical values. Sources named
in `comparison_only` are compared and shown in provenance and discrepancy
reports, but never chosen for canonical values. With `allowed_licenses`
set, only sources whose documented data license (`SOURCE_LICENSES`) is in
the set donate values; a source without a documented license is barred,
and barred sources still appear in the provenance. Both settings leave
comparisons intact. They change who can win, not what is shown.

One source sometimes returns several records for one entity (OpenAlex
splits one author into several profiles under one ORCID iD). Two or three
records merge so that their values and metrics combine per source. More than
three do not merge, because a split that large usually means the source
lists several entities under one identifier; only the first record
donates values, and every record id is listed on a `CardinalityWarning`
(`source`, `count`, `record_ids`, `merged`) either way.

## Persons

A person's key is the ORCID iD, and every source is reachable from any
identifier that a person carries. ORCID and OpenAIRE search by ORCID iD,
OpenAlex answers by ORCID iD or by its own A-id, and Wikidata answers by
Q-item, ORCID iD (P496), or Semantic Scholar id (P4012). P4012 is Semantic
Scholar, not Scopus, so it maps to the `s2` scheme. The OpenAlex ORCID
search pages through its cursor so that a person with many profiles is not
cut off at the first page.

Every person source in the trial answered
for all 30 iDs except Wikidata, which holds only 15 of them, but the depth
of the answers differs. ORCID holds employments and educations with ROR
ids. OpenAlex holds a last-known institution and counts. OpenAIRE holds a
name and additional identifiers (Scopus author ids on 16 of 30). Wikidata
holds the library crosswalk: ISNI, VIAF, and GND.

- **Names.** ORCID and OpenAlex agree exactly on 25 of 30 names. The other
  five differ by a middle initial, token order (`Mao Kai`, `Kai Mao`),
  diacritics, case, or extra given names. The name comparator ignores these
  differences and reports them as minor.
- **Affiliations.** ORCID's current employer and OpenAlex's last-known
  institution name the same organization in 10 of 14 cases where both carry
  a ROR id. The other four are different views of now, such as an employer
  and its merged predecessor. Affiliations are a union with the source and
  dates on each entry, never one chosen value. One entry covers one
  organization and one relation. When two sources place the person at an
  organization in the same role, they share an entry, and the later source
  fills the role or dates that the first left out. A name-only organization
  also joins the same organization when another source carries it with a ROR
  id. OpenAlex's generic `affiliation` relation joins the same organization's
  employment entry, while the entry keeps the more specific relation.
  Distinct ORCID tenures at one organization (different roles or dates)
  stay separate entries. An
  ORCID disambiguation id
  counts as a ROR id whenever its value is one, whatever source label the
  record declares, because ORCID migrated GRID keys to ROR.
- **Keywords and links.** ORCID stores a profile's keywords as one
  comma-joined string; they are split on commas and semicolons into the
  `keywords` field. The `urls` field carries the ORCID researcher URLs and
  Wikidata's homepage (P856), and the Wikidata QID stays an identifier.
- **Works.** The `works` field lists `WorkRef` entries built from the ORCID
  works summary that the record already carries: DOI, other work identifiers
  (PMID, PMCID, arXiv), title, year, and venue. No person source ships a
  works list beyond ORCID, so no new fetch happens for it.
- **Counts.** ORCID lists more works than OpenAlex for 10 of 29 persons and
  fewer for 19, from 4 against 148 to 516 against 499. Counts stay per
  source.

## Organizations and funders

An organization's key is the ROR id, and funders are organizations with
`funder` set. All four organization sources answered for all 40 ROR ids, and
OpenAlex agreed with ROR on all 40 countries.

The name of a funder needs another authority. ROR's display name is often
not the funder's official name. ROR gives `Commission européenne` and
Crossref `European Commission`, ROR `WT` and Crossref `Wellcome`, and ROR's
name for KWF is `DCS`. So `organization.name` takes Crossref's Funder
Registry first, and ROR's names go into `other_names`.

A Funder Registry DOI maps to one ROR id at most; the trial checked 120 of
them and none mapped to two. The other direction is ambiguous. ROR lists 62
Funder Registry DOIs for the European Commission and 58 for the NSFC,
because the registry has a DOI per program. Clustering therefore joins a
Crossref funder to an organization through the ROR record's Funder Registry
ids, and OpenAlex funder records, which are also per program, join the same
way. Funders are never resolved by a name search in ROR. The query
`European Commission` returns 1,349 ROR organizations.

Inactive ROR records keep their relationships, and a ROR record's
`successor` relation is kept as a link, so a merged organization stays
resolvable. Parent, child, related, successor, and predecessor relations of
ROR and of OpenAlex's associated institutions live in `links` as typed
`ClusterLink` entries (`part`, `version`, `related`) with the relation names
of each source.

Short names become acronyms only when they do not repeat a name (compared
casefolded) and read like acronyms (no whitespace, or short). OpenAIRE's
`legalShortName` often spells the full legal name out, and Wikidata's P1813
sometimes does the same; such values land in `other_names`. The `urls`
field gathers every web address the sources carry: the ROR website and
Wikipedia links, Wikidata P856, and the OpenAIRE and OpenAlex homepages.

## Venues

A venue's key is the ISSN-L, and each member ISSN is an identifier with its
medium. The ISSN Portal and OpenAlex answered for all 40 ISSNs; Wikidata
for 38, Crossref for 35, and DOAJ for 6, since DOAJ lists only open-access
journals. Normalized titles agreed across the Portal, OpenAlex, and Crossref
on all 40.

- **Publisher.** Crossref names the legal entity (`Springer Science and
  Business Media LLC`), DOAJ the brand (`Springer Nature`), and OpenAlex a
  host organization with a ROR id. A different publisher name is a minor
  conflict, because the names label one organization.
- **Type.** One ISSN can name both a journal and a repository. OpenAlex
  types arXiv as a repository with ISSN `2331-8422`. A venue therefore
  carries a type (journal, repository, book series, conference, ebook
  platform), and
  a type disagreement is reported.
- **Open access.** DOAJ membership matched OpenAlex `is_in_doaj` on all 40.
  APC amounts come in three vocabularies (DOAJ, OpenAlex `apc_usd`, JUFO),
  so they stay per source; the listed prices in every currency live in
  `apc_prices`, and the tri-state `has_apc` says whether the venue charges
  one (`None` when no source states it, which only DOAJ does). A computed
  `oa_model` names a journal `diamond` (open, with `has_apc` false or a
  zero APC), `gold` (open, with charges), or `open` (a source says open
  access but no source states charges). DOAJ's `oa_start` year (the year
  from which all new content is open) has its own `oa_start` field, next to
  `start_year` and `end_year` for the venue's own lifetime. Keywords, typed
  subjects, preservation services, and review processes from DOAJ fill the
  `keywords`, `topics`, `preservation`, and `review_process` fields, and
  OpenAlex adds its topic list and `summary_stats` h and i10 indexes.
  DOAJ's license entries keep the version. The versioned license URL maps to
  the SPDX id (`CC-BY-4.0`) even when the label omits the version.

## Projects

A project's key is the funder and the award code. Codes are normalized
before lookup. Spaces and case are stripped, and NIH codes drop the
application type and support year, so `5R01CA258298-05` is
`NIH/R01CA258298`. A spaced code (`KICH1. LWV02.20.004`) misses in both
OpenAlex and OpenAIRE until it is normalized.

OpenAlex awards matched 28 of 30 codes and OpenAIRE projects 24. The
funder databases answer only for their own grants but hold fields that no
aggregator has. NIH RePORTER holds full project dates, the PI, and the total
cost, including training and center grants that OpenAlex misses.

- **Amounts.** Amounts are near but never equal. EC grant `101057699` is
  5,838,580 EUR in OpenAIRE and 5,838,576 in OpenAlex, and NSF `2138008` is
  255,427 USD funded so far in OpenAIRE against a 375,000 USD total in
  OpenAlex.
  Amounts keep their currency and are compared, never added; OpenAlex's
  dollar conversion lands in `amount_usd`. Two sums in one currency within
  1% of each other are a minor conflict, because the gap is rounding; a
  larger gap is a conflict. An end date that sorts before its start is a
  source error and is dropped.
- **Grant DOIs.** A grant DOI reaches every project source that can answer
  it. OpenAlex indexes award DOIs directly, so a `doi` pid answers there
  without funder and code. The European Commission registers its grant DOIs
  under the `10.3030` prefix with the CORDIS code as suffix; the Crossref
  adapter turns such a DOI into the `award` pid `EC/<code>` (the deposited
  record carries no funder), and OpenAIRE, which cannot look projects up by
  DOI, is asked for that award.
- **Outputs.** Outputs never agree in count (91 against 170 works for one EC
  grant). Works join a project through the funding entries of the works, not
  through the project's count.
- **Participants and topics.** OpenAIRE's `hasParticipant` links name the
  participant organizations with their countries and ROR ids. Typed
  subjects become `topics` (UKRI research topics and subjects under
  `ukri-topic` and `ukri-subject`); free terms such as NIH terms and the
  NSF program element become `keywords`.

RAiD has no search by funder or award code, so it serves only when a RAiD
is already known.

## Repositories over OAI-PMH

A repository record adds what the aggregators lack: the repository's own
full-text location and rights statement, and works that have no DOI. It is
also the weakest bibliographic source. In the trial, HAL's `dc:identifier`
packed 5 to 9 forms per record (HAL id, portal URL, PDF URL, `DOI: ...`, Web
of Science id), dates were untyped and coarse (`2019`, `2019-03`), arXiv's
`oai_dc` carried no DOI, and Zenodo's abstracts arrived as escaped HTML.

So `oai` ranks last for bibliographic fields, and the adapter classifies
every `dc:identifier` and `dc:relation` by scheme before any value becomes a
link. A bare DOI or a `doi.org` URL becomes a `same` link; a `DOI:` value in
`dc:relation` is a related work; URLs become locations. An arXiv record gets
its DataCite DOI `10.48550/arxiv.<id>`. The repository's own name labels the
locations' host, never the venue. A repository is where a copy sits, not
where the work was published, and the same rule keeps OpenAlex repository
sources (`source.type == "repository"`) from naming `Work.venue` while their
ISSNs still reach it. `Canon.harvest` reads a page range of records and asks
the other sources about their DOIs. A repository record joins its work when
the work has a DOI and stays a separate work with duplicate candidates when
it has none.

During the initial `oai_dc` trial, the University of Twente repository
answered 404 or 403 on every OAI-PMH path tried. Version 0.2.0 later added
the `oai_cerif_openaire` metadata prefix so that bibliocanon can harvest
Pure and other Dutch CRIS repositories, such as `ris.utwente.nl/ws/oai`,
directly.

## Provenance and discrepancies

Every fused field has a `FieldProvenance` entry: the chosen source and
record, the other sources and their values, and a conflict level (`none`,
`minor`, `conflict`). Nothing is overwritten silently, and nothing is
discarded. The losing values stay in the provenance.

`discrepancies(entities)` flattens the provenance of many entities into one
list of `Discrepancy` rows: kind, canonical id, field, level, the chosen
sources, each source's value, and the sources that disagree. Identity
conflicts and duplicate candidates appear in the same list, under
`identity.<scheme>` and `possible_duplicate` (with the canonical id that the
other cluster could take), so one report covers values and identity.
`to_markdown` and `to_csv` write the list for review. Source names in
every explanation sentence come from `SOURCE_NAMES` in `rules.py`, so the
reports say `OpenAlex` rather than the internal code `openalex`.

A discrepancy is useful when someone can fix it. Each source in `CORRECTIONS`
has a correction channel, and each dissenting source in a `Discrepancy`
carries its channel in `fix_at`: the OpenAlex and ROR request forms, the
publisher for Crossref metadata, and the record holder for ORCID.

`agreement(entities)` counts, for each kind, field, and pair of sources, how
often both had a value and how often the values agreed. A pair with a low
rate on one field points at a mapping difference or a curation problem in
one source. Truth-discovery methods learn per-source trust from the same
counts; bibliocanon reports them and leaves the order to the policy, because
the trial shows source quality differs per field (OpenCitations Meta is
reliable for ORCID iDs and wrong on venues).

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

- `responses(id, source, method, url, status, content_type, body,
  fetched_at)` holds every HTTP body as received;
- `records(source, entity, record_id, response_id, fetched_at, facts)` holds
  the facts of each source record, with its kind in `entity`;
- `links(source, entity, record_id, kind, scheme, value, relation)` holds every
  typed identifier link.

Two columns joined later and are added to an existing store when it opens.
`responses.sha256` holds the SHA-256 of the body as received, taken before
compression, and `asks.identifier_used` holds, as a JSON object, the
identifier a source reached each requested pid through, as the PMCID it
looked up for a DOI. Rows written before a column existed keep its default:
NULL for the digest and `{}` for the routed identifiers.

Fusion reads only `records` and `links`, so `store.fuse(policy, kind=...)`
rebuilds the entities under another policy without network access.

## Resolution flow

`Canon` holds one `Resolver` per kind. `Resolver.resolve(ids)` runs these
steps:

1. Read each identifier with `pid_for`, which normalizes it per scheme.
2. For works, ask the DOI registration agency of each DOI with one batched
   `doi.org/ra` call so that Crossref is asked only for Crossref DOIs and
   DataCite only for DataCite DOIs. The call retries twice on failure; if
   it still fails, every source is asked and the `Resolution` carries
   `routing="all-sources"` with the error, so the degraded run stays
   visible.
3. Ask every source of the kind for the identifiers that it can look up,
   concurrently, with batch calls where the client has them. Each
   `SourceSpec` names the schemes its source accepts. The timeout limits
   each HTTP request, so one slow request fails its own identifiers
   without failing the ask.
4. In a second round, ask the sources for the identifiers that the first
   answers added: a Wikidata item found by ORCID iD, an ISSN-L found by
   e-ISSN, a ROR id found by Funder Registry DOI. A source is never
   re-asked for an identifier that its own records already hold.
5. Cluster the records, fuse each cluster, and return one `Resolution` per
   requested identifier.

A `Resolution` holds the entity, the sources that answered, and a
`SourceFailure` for each source that failed. A failure keeps the error type,
whether a retry may help, and a `FailureClass` from a closed set:
`not-configured`, `auth`, `rate-limit`, `quota`, `network`, `upstream`,
`changed`, `not-found`, `blocked`, `withheld`, or `bug`. `FailureClass.of()`
derives the class from
the exception that the source raised. The class brings `owner`, who can
resolve the failure (`you`, `source`, `maintainers`, or `none`), and
`next_action`, one sentence that says what to do. A failure stored before
the class existed gets its class from its error type when it loads. A
failing source degrades the result; it does not fail the call. The works
trial showed why. Europe PMC answered 53 of 74 requests with 503, and the
Semantic Scholar key in use was rejected with 403 on every request.

`blocked` and `withheld` are not misses. A bot challenge answers instead of
the record and says nothing about it, so nothing is worth a retry; a
withheld record exists and the source refuses to serve it to this client.
Both have the owner `none` and a next step that sends the caller to another
source. A withheld record is stored as a failed ask, never as a cached
absence.

## Citation edges, version groups, and topics

A citation edge is one work citing another, but each source reports its
own identifier space. `bibliocanon.edges` normalizes both ends to an
OpenAlex work id (`doi_map` translates OpenAlex ids to bare DOIs in
batched calls) and `merge_edges` folds the observations into one edge per
pair. The merged edge keeps every reporting source; an edge read from the
citing work's own reference list outranks one inferred from a citation
list, and a self-edge is dropped. This is the behavior the journal-browser
citation trial (`canon_trial.edges`) validated on real merges.

Works still stay separate across version links: a preprint and its version
of record are two fused works joined by a version relation.
`bibliocanon.versions` collects those groups (`version_groups`, the
`canon_trial.versions` logic) and `rollup_edges` maps both ends of every
edge to the group's representative, the member with the latest year, so a
citation of the preprint counts for the published version without merging
the two records.

Topics fuse per source today. `bibliocanon.topics` groups the topic chips
of one work across schemes: identical normalized labels first, then a
crosswalk of known links, then embedding similarity at a threshold, each
chip keeping how it joined. `coassignment_counts` and
`association_measures` (conditional probability, PMI, Jaccard) mine the
co-occurrences that fill the crosswalk, as prototyped in the
`canon_trial.topics` trial.

## Exports

`to_csl_json(work)` and `to_bibtex(work)` write the two citation formats from
a fused `Work`. Both are lossy by design and drop provenance, funding, and
conflicts. The `_many` variants cover a list of works. `to_skg_if(entities)`
writes any mix of entity kinds as one RDA SKG-IF JSON-LD document. Works
become research products, persons and organizations become agents, venues
stay venues, and projects become grants. The output uses the field names
that the SKG-IF interoperability framework defines and includes only the
fields that bibliocanon holds. Each object's `local_identifier` is its
canonical id, and cross-references (authors, affiliations, funders) use
`urn:biblio:...` strings built from the same ids so that an object
references the exported object of its kind when the graph carries it. A
referenced person without an ORCID iD gets a name-derived identifier, which
is stable across exports but not guaranteed unique.

## Curation

Disagreement triage and per-field fixes live in the store, not in the fused
data, so re-fusion under any policy keeps them. A dismissal states a class
(kind, field, source pair, level), and `dismissed_by` matches a discrepancy
when the field is the same, the sources are exactly the pair that disagree,
and the level is covered. A conflict dismissal covers minor items too,
because a curator who accepts a known difference does not want it reported
at either strength. Pins are applied after fusion, at read time, for two
reasons: the stored run results stay untouched evidence, and a policy change
re-fuses from records, which would otherwise drop the fix. A pin's
provenance keeps the other sources' values so that the comparison that a
curator used for the decision stays visible. `what_if` compares two curated
fusions rather than raw ones, so its changes are what the policy alone would
alter.

## First run results

Version 0.1 of the resolver ran over the 74 trial DOIs on 2026-12-11 with
the default sources. It took 31 seconds, returned a `Work` for all 74 DOIs, and had no
source failures. 42 works combined four sources, 24 three, and 8 two. No two
input DOIs resolved to the same work.

18 fields across the 74 works carry a `conflict`, and each one traces to a
wrong or different value in one source:

|Field|Works|Cause|
|---|---|---|
|authors|6|OpenAlex and OpenAIRE give one author different ORCID iDs (see Authors)|
|venue|4|OpenCitations Meta names an unrelated journal|
|type|4|OpenAIRE types University of Twente dissertations as articles|
|title|2|OpenCitations Meta drops spaces or keeps only the subtitle|
|issued|1|OpenAIRE gives 2020 for a 2024 article; it holds the arXiv preprint of the article in the same product|
|pages|1|OpenCitations Meta gives `1-21` for pages 415 to 435|

The fused works hold 1,201 authors, 797 of them with an ORCID iD. 234 of
those ORCID iDs come from OpenAlex alone, 97 from OpenCitations Meta alone,
and 66 from OpenAIRE alone, so every source in the default set adds ORCID
iDs that the others lack. 30 of the 151 funding entries merge claims from
more than one source. 35 of the 115 licenses map to SPDX ids and 15 more to
a Creative
Commons family without a version; the other 65 are publisher
text-and-data-mining licenses or unmapped URLs, kept raw.

The minor conflicts (30 `issued`, 20 `type`, 10 `venue`, 10 `publisher`)
are the online and print dates, the review and article types, and the label
differences described above. Counted as conflicts, they would flag about two
thirds of the works, which is why the minor level exists.

## What bibliocanon leaves out

- **Merges from title similarity.** Title, first author, and year produce
  duplicate candidates for review, never automatic merges, because that rule
  joined correctly only 77% of the time in OpenAlex's measurement, and
  ut-metadata had to retract the merges that it made.
- **Person and organization matching without an identifier.** An author
  string without an ORCID iD, or an affiliation string without a ROR id,
  stays a label on the work. On 20 Crossref affiliation strings, ROR's
  affiliation matching agreed with OpenAlex 15 times, chose another
  organization twice, and chose none 3 times, so its answers need review
  before they become identifiers.
- **DBLP, BASE, and CORE.** DBLP answered every request with a bot
  challenge, which the resolver records as a `blocked` failure, and BASE
  requires a registered IP address. The CORE client
  needs an API key that the trial did not have, so CORE's repository
  aggregation was not measured and is not a source yet.
- **Funder search by name.** Each name search returns dozens or thousands of
  candidates; funders enter through a Funder Registry DOI or a ROR id.
- **A sync API.** The resolver is async only; the fusion, store, and exports
  do no I/O and work from sync code.
