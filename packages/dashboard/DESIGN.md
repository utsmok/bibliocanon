---
name: bibliofabric dashboard
description: Check where every value of a scholarly record comes from, and where the sources disagree.
colors:
  signal-orange: "#f06e00"
  signal-orange-hover: "#d46200"
  signal-orange-hover-dark: "#ff8a2a"
  warm-ink: "#1c0508"
  ember-text: "#b34f00"
  ember-text-dark: "#ffa25e"
  contract-navy: "#14274c"
  ink: "#12110c"
  paper: "#f8f9fc"
  card-white: "#ffffff"
  mist: "#f2f4f7"
  slate-text: "#515c65"
  hairline: "#dee2e6"
  conflict: "#c8283a"
  conflict-dark: "#f08c96"
  minor: "#9a6700"
  minor-dark: "#fbbf24"
  agree: "#1f7a4d"
  agree-dark: "#6ee7b7"
  night-bg: "#101318"
  night-card: "#171b21"
  night-muted: "#1f252d"
  night-fog: "#9aa4af"
  night-border: "#2a313b"
typography:
  display:
    fontFamily: "Montserrat, Inter, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Montserrat, Inter, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    letterSpacing: "-0.025em"
  body:
    fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    lineHeight: 1.5
  label:
    fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
  micro:
    fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
  data:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "0.8125rem"
rounded:
  base: "0.5rem"
  small: "0.25rem"
  pill: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
---

# Design system: bibliofabric dashboard

## Overview

The dashboard shares its visual language with Open Journal Browser: one
signal orange for actions and the chosen value, civic neutrals, flat
hairline-bordered surfaces, Inter for text and Montserrat for headings. It is
an Operate surface: dense, calm, and predictable, used for long comparison
sessions on a laptop or desktop screen.

The signature element is the **agreement strip**: a fixed-order row of
source marks drawn next to every fused value. Each mark is a small rounded
square with the source's two-letter code. Its state is drawn with shape and
fill, and color repeats the state, so the strip reads without color:

| State | Drawing |
|---|---|
| chosen | filled signal orange, warm ink code |
| agrees with the chosen value | filled mist, ink code, 1px ink border |
| differs, minor | white fill, 1px minor border, minor code, small dot in the corner |
| differs, conflict | white fill, 2px conflict border, conflict code, small dot in the corner |
| record but no value | dashed hairline border, slate code at 60% opacity |
| no record from this source | empty slot (keeps column alignment) |

The order of the marks is the same on every row of a page (the order in
which the sources first appear in the entity or the run), so a curator reads
a column as one source. Hovering a mark, or a source anywhere on the page,
highlights every value of that source on the page and dims the rest (the
spotlight).

## Colors

- Signal orange `#f06e00` is for primary buttons, focus rings, the current
  navigation item, and the chosen mark. Text on orange is warm ink `#1c0508`.
  Orange text on page backgrounds uses ember `#b34f00` (dark `#ffa25e`).
- State colors exist for disagreement only: conflict `#c8283a` (dark
  `#f08c96`), minor `#9a6700` (dark `#fbbf24`), agree `#1f7a4d` (dark
  `#6ee7b7`). They color text, borders, and marks; never large fills. A
  conflict count is red text with an icon, not a red badge.
- Source identity: each source has a code and a hue used only for the thin
  underline of its header in the Sources matrix and the left swatch of its
  chip in the source rail (a 6px square, not a border). Codes and hues live
  in `src/lib/sources.ts`:

  | source | code | hue |
  |---|---|---|
  | openalex | OX | `#c2410c` |
  | crossref | CR | `#2563eb` |
  | datacite | DC | `#0f766e` |
  | openaire | AI | `#7c3aed` |
  | europepmc | EP | `#be123c` |
  | opencitations | OC | `#4d7c0f` |
  | orcid | OR | `#65a30d` |
  | ror | RR | `#0e7490` |
  | wikidata | WD | `#9d174d` |
  | issn | IS | `#1d4ed8` |
  | doaj | DJ | `#b45309` |
  | crossref_funder | CF | `#1e40af` |
  | nihreporter | NI | `#334155` |
  | nsfawards | NS | `#0369a1` |
  | ukrigtr | UK | `#6d28d9` |
  | arxiv | AX | `#b91c1c` |
  | raid | RA | `#047857` |
  | oai | RP | `#57534e` |

  Unknown sources take the first two letters of the name and slate.
- Neutrals as in Open Journal Browser: paper `#f8f9fc`, card `#ffffff`, mist
  `#f2f4f7`, slate text `#515c65`, hairline `#dee2e6`, ink `#12110c`; the
  night palette swaps them for `#101318`, `#171b21`, `#1f252d`, `#9aa4af`,
  `#2a313b`, `#e6e8eb`.
- Contract navy `#14274c` is for the top bar only.

All colors are CSS custom properties in `src/styles/tokens.css`, mapped into
Tailwind with `@theme inline`; components never hardcode a color. Dark mode is
the `.dark` class on `<html>`, defaulting to the system setting, with a
toggle that stores the choice.

## Typography

- Inter (variable) for all text, Montserrat 600 and 700 for page titles and
  section headings. Both are self-hosted through `@fontsource` packages.
- Base size is 14px (`0.875rem`) for tables, lists, and panels; forms use
  14px from `lg` and 16px below it. Page title 24px, section heading 18px,
  label 13px, micro 12px.
- Monospace (system stack) only for identifiers, field names, URLs, JSON,
  and HTTP details. Numbers in tables use `font-variant-numeric:
  tabular-nums`.
- Field labels are humanized field names ("Publication date"); the exact
  field name (`publication_date`) is in the tooltip and the comparison
  panel, in monospace.

## Layout

- Top bar (navy, 48px): wordmark, navigation (Canon, Explore, History,
  Settings), the identifier box, theme toggle.
- Content width: full width with 24px side padding; reading text capped at
  72ch.
- Entity page: header, source rail, tab bar, tab content. From 1280px the
  record inspector opens as a right panel (28rem) next to the content; below
  that it is a `<dialog>` sheet.
- Explore page: client list (16rem, own scroll) | form and results.
- Spacing: 4px inside marks, 8px inside controls, 16px between groups, 24px
  between sections. More space above a heading than below it.

## Elevation and shapes

- Flat. Surfaces step paper, card, mist. One shadow (`0 1px 2px rgb(0 0 0 /
  0.06)`) on floating panels and popovers only.
- Radius 8px for controls and panels, 4px for marks and chips, pill for
  status counts.
- Hairline borders separate regions; tables use row rules, no zebra.

## Components

- Buttons: primary (orange, warm ink), secondary (outline: card fill,
  hairline border), ghost, link (ember text). Heights 32px (dense) and 36px.
  Disabled keeps the label at 50% opacity.
- Inputs: card fill, hairline border, 36px, orange focus ring 2px with 2px
  offset.
- Tabs: text tabs with a 2px orange underline on the current tab; counts in
  slate after the label ("Fields 34", "Conflicts 3").
- Tooltips: native popover with `interestfor` where supported, else the
  `title`-free hover/focus fallback from the Modern Web Guidance tooltip guide;
  never put required information only in a tooltip.
- Provenance line: one line above any data view: source name (linked to the
  docs page), what was called, when it was fetched, whether it came from the
  cache and how old it is, how many HTTP requests ran (expands to the list).
- Agreement strip: see Overview.
- Comparison panel: opens under a field row (disclosure, not a modal). It has
  the rule sentence, then one row per source: mark, source name, value,
  state in words ("Chosen", "Agrees", "Differs, minor", "Differs", "No
  value"), fetched date, links to the record and the raw response, and for
  differing sources where to report a fix.
- Overview tab: first tab on an entity page and the default. Sections are
  specific to the kind (work: open access, locations table, authors with
  affiliations, institutions, topics, keywords, citations, funding,
  licenses, venue, retraction; person/org/venue/project have their own
  sets). Sections that would be empty do not render. Every identifier
  (DOI, ORCID, ROR, ISSN, OpenAlex id, QID, PMID, arXiv id, URL) renders
  as a link through IdentifierLink. List fields that sources fill
  differently (topics, keywords, licenses, locations) offer a
  "Compare by source" disclosure reusing the comparison panel.
- Union matrix: rows are merged items, columns are sources in strip order,
  cells hold a check icon when that source listed the item.
- Trace waterfall: one row per ask, grouped by round; a bar whose length is
  the duration on a shared time axis; cached asks draw a hollow bar and say
  "stored".
- Empty states say what to do next and offer the action.
- Loading: skeleton rows of the final height; the live canon progress
  replaces the skeleton as asks arrive.

## Motion

- 150 to 200 ms ease-out for disclosure, hover, and tab changes.
- One authored moment: when a canon job finishes, the agreement strips of
  the first screen fill in source order (30 ms stagger per mark).
- Everything stops under `prefers-reduced-motion`.

## Do and don't

- Do show the source and the retrieval date with every value outside a raw
  response.
- Do keep the order of source marks fixed within a page.
- Don't use source hues for anything but the source swatch and matrix
  header underline.
- Don't put labels above headings, number sections, or nest panels in
  panels.
- Don't use a modal where a disclosure or the inspector panel works.
