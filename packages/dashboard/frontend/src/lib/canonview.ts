/**
 * Pure readers for the canonical entity JSON (``EntityView.entity``) and the
 * per-source metrics (``EntityView.metrics``). The overview tab renders from
 * these views; everything testable stays here, and every reader returns an
 * empty result instead of throwing when a field is absent or shaped
 * differently than expected.
 */

export type Json = Record<string, unknown>;

export function asRecord(value: unknown): Json | null {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Json) : null;
}

export function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function asString(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

export function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function asBool(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

/* ---- Identifiers -------------------------------------------------------- */

export interface PidView {
  scheme: string;
  value: string;
}

/** A `{scheme, value}` object from the entity JSON. */
export function pid(value: unknown): PidView | null {
  const record = asRecord(value);
  const scheme = record === null ? null : asString(record.scheme);
  const id = record === null ? null : asString(record.value);
  return scheme !== null && id !== null ? { scheme, value: id } : null;
}



/* ---- Organization and person references --------------------------------- */

export interface OrgRefView {
  name: string | null;
  ror: string | null;
  country: string | null;
}

export function orgRef(value: unknown): OrgRefView | null {
  const record = asRecord(value);
  if (record === null) return null;
  const view: OrgRefView = {
    name: asString(record.name),
    ror: asString(record.ror),
    country: asString(record.country),
  };
  return view.name !== null || view.ror !== null ? view : null;
}

export interface PersonRefView {
  name: string | null;
  orcid: string | null;
  orcidPending: boolean;
  affiliations: OrgRefView[];
  orcidSources: string[];
}

export function personRef(value: unknown): PersonRefView | null {
  const record = asRecord(value);
  if (record === null) return null;
  const name = asString(record.name);
  const orcid = asString(record.orcid);
  if (name === null && orcid === null) return null;
  return {
    name,
    orcid,
    orcidPending: record.orcid_pending === true,
    affiliations: asArray(record.affiliations).map(orgRef).filter((org) => org !== null),
    orcidSources: asArray(record.orcid_sources).filter((entry): entry is string => typeof entry === "string"),
  };
}

/* ---- Partial dates ------------------------------------------------------ */

/** A `{year, month, day}` object as "2021-05-13"; the parts drop as they are missing. */
export function dateText(value: unknown): string | null {
  const record = asRecord(value);
  if (record === null) return null;
  const year = asNumber(record.year);
  if (year === null) return null;
  const month = asNumber(record.month);
  const day = month === null ? null : asNumber(record.day);
  return `${year}-${month ?? 0}-${day ?? 0}`
    .split("-")
    .map((part, index) => (index === 0 ? part : part === "0" ? "" : part.padStart(2, "0")))
    .filter((part) => part !== "")
    .join("-");
}

/* ---- Topics ------------------------------------------------------------- */

export interface TopicView {
  name: string;
  scheme: string | null;
  id: string | null;
  score: number | null;
  sources: string[];
}

export function topics(value: unknown): TopicView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      if (record === null) return null;
      const name = asString(record.name);
      if (name === null) return null;
      return {
        name,
        scheme: asString(record.scheme),
        id: asString(record.id),
        score: asNumber(record.score),
        sources: asArray(record.sources).filter((entry): entry is string => typeof entry === "string"),
      };
    })
    .filter((topic): topic is TopicView => topic !== null);
}

const SCHEME_ORDER = [
  "openalex-topic",
  "openalex-subfield",
  "openalex-field",
  "openalex-domain",
  "openalex-concept",
  "mesh",
  "sdg",
  "fos",
  "ddc",
  "asjc",
  "crossref-subject",
];

export interface TopicSchemeGroup {
  scheme: string | null;
  topics: TopicView[];
}

/**
 * Topics grouped by scheme, best-known scheme first, an unnamed scheme
 * last. Within a group, higher scores come first and ties keep their order.
 */
export function topicGroups(items: TopicView[]): TopicSchemeGroup[] {
  const rank = (scheme: string | null): number => {
    if (scheme === null) return SCHEME_ORDER.length + 1;
    const index = SCHEME_ORDER.indexOf(scheme);
    return index === -1 ? SCHEME_ORDER.length : index;
  };
  const groups = new Map<string, TopicSchemeGroup>();
  for (const topic of items) {
    const key = topic.scheme ?? "";
    const group = groups.get(key) ?? { scheme: topic.scheme, topics: [] };
    group.topics.push(topic);
    groups.set(key, group);
  }
  return [...groups.values()]
    .sort((left, right) => rank(left.scheme) - rank(right.scheme) || (left.scheme ?? "").localeCompare(right.scheme ?? ""))
    .map((group) => ({
      ...group,
      topics: [...group.topics].sort((left, right) => (right.score ?? -1) - (left.score ?? -1)),
    }));
}

/* ---- Licenses ----------------------------------------------------------- */

const SCHEME_LABELS: Record<string, string> = {
  "openalex-topic": "OpenAlex topic",
  "openalex-subfield": "OpenAlex subfield",
  "openalex-field": "OpenAlex field",
  "openalex-domain": "OpenAlex domain",
  "openalex-concept": "OpenAlex concept",
  mesh: "MeSH",
  sdg: "SDG",
  fos: "Fields of science",
  ddc: "Dewey Decimal",
  asjc: "ASJC",
  "crossref-subject": "Crossref subject",
};

/** Display name of a topic scheme; unknown schemes keep their own name. */
export function schemeLabel(scheme: string | null): string {
  if (scheme === null) return "Without scheme";
  return SCHEME_LABELS[scheme] ?? scheme;
}

export interface LicenseView {
  raw: string;
  spdx: string | null;
  family: string | null;
}

export function licenses(value: unknown): LicenseView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      if (record === null) return null;
      const raw = asString(record.raw) ?? asString(record.spdx);
      if (raw === null) return null;
      return { raw, spdx: asString(record.spdx), family: asString(record.family) };
    })
    .filter((license): license is LicenseView => license !== null);
}

/** The license's best label: SPDX id, else family, else the source's raw string. */
export function licenseLabel(license: LicenseView): string {
  return license.spdx ?? license.family ?? license.raw;
}

/* ---- Locations ----------------------------------------------------------- */

export interface LocationView {
  url: string;
  pdf: boolean;
  kind: string | null;
  host: string | null;
  hostId: PidView | null;
  hostOrg: OrgRefView | null;
  version: string | null;
  license: LicenseView | null;
  isOa: boolean | null;
  primary: boolean | null;
  bestOa: boolean | null;
  sources: string[];
}

export function locations(value: unknown): LocationView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      if (record === null) return null;
      const url = asString(record.url);
      if (url === null) return null;
      return {
        url,
        pdf: record.pdf === true,
        kind: asString(record.kind),
        host: asString(record.host),
        hostId: pid(record.host_id),
        hostOrg: orgRef(record.host_org),
        version: asString(record.version),
        license: licenses(record.license === undefined ? [] : [record.license])[0] ?? null,
        isOa: asBool(record.is_oa),
        primary: asBool(record.primary),
        bestOa: asBool(record.best_oa),
        sources: asArray(record.sources).filter((entry): entry is string => typeof entry === "string"),
      };
    })
    .filter((location): location is LocationView => location !== null);
}

const KIND_RANK: Record<string, number> = {
  publisher: 0,
  repository: 1,
  preprint: 2,
  aggregator: 3,
  other: 4,
};

/** Best free-to-read locations first, then publisher over repository over preprint. */
export function sortLocations(items: LocationView[]): LocationView[] {
  return [...items].sort((left, right) => {
    const marks = (location: LocationView): number =>
      (location.primary === true ? 2 : 0) + (location.bestOa === true ? 1 : 0);
    if (marks(left) !== marks(right)) return marks(right) - marks(left);
    const kinds = (KIND_RANK[left.kind ?? "other"] ?? 4) - (KIND_RANK[right.kind ?? "other"] ?? 4);
    if (kinds !== 0) return kinds;
    return left.url.localeCompare(right.url);
  });
}

/* ---- Funding, references, affiliations ---------------------------------- */

export interface FundingView {
  funderName: string | null;
  funderIds: PidView[];
  award: string | null;
  sources: string[];
}

export function funding(value: unknown): FundingView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      if (record === null) return null;
      const view: FundingView = {
        funderName: asString(record.funder_name),
        funderIds: asArray(record.funder_ids).map(pid).filter((entry): entry is PidView => entry !== null),
        award: asString(record.award),
        sources: asArray(record.sources).filter((entry): entry is string => typeof entry === "string"),
      };
      return view.funderName !== null || view.funderIds.length > 0 || view.award !== null ? view : null;
    })
    .filter((entry): entry is FundingView => entry !== null);
}

export interface WorkRefView {
  doi: string | null;
  ids: PidView[];
  title: string | null;
  year: number | null;
  venue: string | null;
  firstAuthor: string | null;
  raw: string | null;
  sources: string[];
}

export function workRefs(value: unknown): WorkRefView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      if (record === null) return null;
      const view: WorkRefView = {
        doi: asString(record.doi),
        ids: asArray(record.ids).map(pid).filter((entry): entry is PidView => entry !== null),
        title: asString(record.title),
        year: asNumber(record.year),
        venue: asString(record.venue),
        firstAuthor: asString(record.first_author),
        raw: asString(record.raw),
        sources: asArray(record.sources).filter((entry): entry is string => typeof entry === "string"),
      };
      return view.doi !== null || view.ids.length > 0 || view.title !== null || view.raw !== null ? view : null;
    })
    .filter((entry): entry is WorkRefView => entry !== null);
}

export interface AffiliationView {
  org: OrgRefView;
  role: string | null;
  relation: string | null;
  start: string | null;
  end: string | null;
  sources: string[];
}

export function affiliations(value: unknown): AffiliationView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      if (record === null) return null;
      const org = orgRef(record.org);
      if (org === null) return null;
      return {
        org,
        role: asString(record.role),
        relation: asString(record.relation),
        start: dateText(record.start),
        end: dateText(record.end),
        sources: asArray(record.sources).filter((entry): entry is string => typeof entry === "string"),
      };
    })
    .filter((entry): entry is AffiliationView => entry !== null);
}

/* ---- Institutions (Work computed field) ---------------------------------- */

export interface InstitutionView {
  org: OrgRefView;
  authors: number[];
}

export function institutions(value: unknown): InstitutionView[] {
  return asArray(value)
    .map((item) => {
      const record = asRecord(item);
      const org = record === null ? null : orgRef(record.org);
      const authors = record === null ? [] : asArray(record.authors).map(asNumber).filter((n): n is number => n !== null);
      return org === null ? null : { org, authors };
    })
    .filter((entry): entry is InstitutionView => entry !== null);
}

/* ---- Amounts ------------------------------------------------------------- */

/** An `{value, currency}` object as "950 EUR". */
export function amountText(value: unknown): string | null {
  const record = asRecord(value);
  const amount = record === null ? null : asNumber(record.value);
  const currency = record === null ? null : asString(record.currency);
  if (amount === null || currency === null) return null;
  return `${amount} ${currency}`;
}

/* ---- Per-source metrics --------------------------------------------------- */

export interface SourceMetricsView {
  citedByCount: number | null;
  referencesCount: number | null;
  oaStatus: string | null;
  accessRight: string | null;
  fwci: number | null;
  citationPercentile: number | null;
  countsByYear: [number, number][];
  worksCount: number | null;
  hIndex: number | null;
  i10Index: number | null;
  grantsCount: number | null;
}

/** One source's metrics block; ``null`` when the source reported nothing. */
export function sourceMetrics(metrics: unknown, source: string): SourceMetricsView | null {
  const all = asRecord(metrics);
  const record = all === null ? null : asRecord(all[source]);
  if (record === null) return null;
  const years = asRecord(record.cited_by_count_by_year);
  return {
    citedByCount: asNumber(record.cited_by_count),
    referencesCount: asNumber(record.references_count),
    oaStatus: asString(record.oa_status),
    accessRight: asString(record.access_right),
    fwci: asNumber(record.fwci),
    citationPercentile: asNumber(record.citation_percentile),
    countsByYear:
      years === null
        ? []
        : Object.entries(years)
            .map(([year, count]) => [Number(year), asNumber(count)] as [number, number | null])
            .filter((entry): entry is [number, number] => {
              const [year, count] = entry;
              return Number.isInteger(year) && year > 1900 && count !== null;
            })
            .sort(([a], [b]) => a - b),
    worksCount: asNumber(record.works_count),
    hIndex: asNumber(record.h_index),
    i10Index: asNumber(record.i10_index),
    grantsCount: asNumber(record.grants_count),
  };
}

/** Sources with a metrics block, strip order first, then the rest by name. */
export function metricSources(metrics: unknown, order: string[]): string[] {
  const all = asRecord(metrics);
  if (all === null) return [];
  const rest = Object.keys(all)
    .filter((source) => !order.includes(source))
    .sort();
  return [...order.filter((source) => source in all), ...rest];
}

/** Citation counts by year: the highest number any source reports per year. */
export function mergedCountsByYear(metrics: unknown, order: string[]): { year: number; count: number }[] {
  const byYear = new Map<number, number>();
  for (const source of metricSources(metrics, order)) {
    const view = sourceMetrics(metrics, source);
    if (view === null) continue;
    for (const [year, count] of view.countsByYear) {
      byYear.set(year, Math.max(byYear.get(year) ?? 0, count));
    }
  }
  return [...byYear.entries()]
    .sort(([a], [b]) => a - b)
    .map(([year, count]) => ({ year, count }));
}
