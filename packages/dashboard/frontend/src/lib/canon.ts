/**
 * Pure helpers for the canon pages: strip order, per-source mark states,
 * field filters, agreement and coverage math, identity warnings, trace
 * grouping, and CSV export. Pages stay thin; everything testable lives here.
 */

import type {
  AskView,
  CanonKind,
  CanonRunDetail,
  EntityRow,
  EntityView,
  FieldAgreement,
  FieldCoverage,
  FieldView,
  SourceFailure,
  UnionItem,
} from "../api/types";
import { sourceInfo } from "./sources";
import type { SourceState } from "../components/SourceMark";
import type { DiscrepancyRow } from "../api/types";

export type { DiscrepancyRow };

/** Strip order of an entity page: the order the entity's sources appear in. */
export function stripOrderOfEntity(entity: EntityView): string[] {
  return entity.sources.map((view) => view.source);
}

/** Strip order of a run page: every source that answered, in display order. */
export function stripOrderOfRun(run: CanonRunDetail): string[] {
  return run.sources;
}

/**
 * One source's mark state for a field: chosen, agrees, differs (minor or
 * conflict, the field's own level), has the record but no value, or no
 * record. Union fields mark a source that listed any item as agreeing.
 */
export function markState(field: FieldView, source: string): SourceState {
  if (field.chosen.includes(source)) return "chosen";
  if (field.dissent.includes(source)) return field.conflict === "minor" ? "minor" : "conflict";
  if (field.items.length > 0) {
    if (field.items.some((item) => item.sources.includes(source))) return "agree";
    return field.silent.includes(source) ? "silent" : "absent";
  }
  if (field.silent.includes(source)) return "silent";
  if (source in field.values) return "agree";
  return "absent";
}

/** The agreement strip of one field, in strip order. */
export function fieldStrip(
  field: FieldView,
  order: string[],
): { source: string; state: SourceState }[] {
  return order.map((source) => ({ source, state: markState(field, source) }));
}

/* ---- Fields tab filters ------------------------------------------------ */

export type FieldFilter = "all" | "differs" | "conflicts" | "empty";

export interface FieldCounts {
  all: number;
  differs: number;
  conflicts: number;
  empty: number;
}

export function fieldCounts(fields: FieldView[]): FieldCounts {
  let differs = 0;
  let conflicts = 0;
  let empty = 0;
  for (const field of fields) {
    if (field.conflict === "conflict") conflicts += 1;
    if (field.conflict !== "none") differs += 1;
    if (field.empty) empty += 1;
  }
  return { all: fields.length, differs, conflicts, empty };
}

/**
 * The Fields tab filter. "Differs" covers minor and conflict; the Empty
 * filter overrides "hide empty fields" (it exists to show them).
 */
export function filterFields(
  fields: FieldView[],
  filter: FieldFilter,
  search: string,
  hideEmpty: boolean,
): FieldView[] {
  const needle = search.trim().toLowerCase();
  return fields.filter((field) => {
    if (filter === "differs" && field.conflict === "none") return false;
    if (filter === "conflicts" && field.conflict !== "conflict") return false;
    if (filter === "empty" && !field.empty) return false;
    if (filter !== "empty" && hideEmpty && field.empty) return false;
    if (
      needle !== "" &&
      !field.label.toLowerCase().includes(needle) &&
      !field.name.toLowerCase().includes(needle)
    ) {
      return false;
    }
    return true;
  });
}

/* ---- Entities tab ------------------------------------------------------ */

/** Filter the entity list over label, canonical id, and the query. */
export function filterEntityRows(rows: EntityRow[], search: string): EntityRow[] {
  const needle = search.trim().toLowerCase();
  if (needle === "") return rows;
  return rows.filter(
    (row) =>
      row.label.toLowerCase().includes(needle) ||
      (row.canonical_id ?? "").toLowerCase().includes(needle) ||
      (row.query ?? "").toLowerCase().includes(needle),
  );
}

const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });

/** Sort the entity list; the default order is conflicts, highest first. */
export function sortEntityRows(
  rows: EntityRow[],
  key: "label" | "canonical_id" | "sources" | "conflicts" | "minor" | "failures",
  dir: "asc" | "desc",
): EntityRow[] {
  const factor = dir === "asc" ? 1 : -1;
  const sorted = [...rows].sort((left, right) => {
    if (key === "label" || key === "canonical_id") {
      return factor * collator.compare(left[key] ?? "", right[key] ?? "");
    }
    if (key === "sources") return factor * (left.sources.length - right.sources.length);
    return factor * (left[key] - right[key]);
  });
  return sorted;
}

/* ---- Agreement tab ----------------------------------------------------- */

/** One field per row, lowest agreement first; never-compared fields last. */
export function sortAgreement(rows: FieldAgreement[]): FieldAgreement[] {
  return [...rows].sort((left, right) => {
    const leftRate = left.compared > 0 ? left.agreed / left.compared : 2;
    const rightRate = right.compared > 0 ? right.agreed / right.compared : 2;
    return leftRate - rightRate || collator.compare(left.field, right.field);
  });
}

/* ---- Coverage tab ------------------------------------------------------ */

/** Have/of counts for one field and source; `of` is the source's records. */
export function coverageCell(
  coverage: FieldCoverage,
  source: string,
): { have: number; of: number } {
  return {
    have: coverage.by_source[source] ?? 0,
    of: coverage.records_by_source[source] ?? 0,
  };
}

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}

/**
 * CSV of the coverage gaps: field, source, and how many entities of the run
 * lack the field at that source. Only rows with a gap appear.
 */
export function coverageGapsCsv(coverage: FieldCoverage[], sources: string[]): string {
  const lines = ["field,source,entities_without_value"];
  for (const row of coverage) {
    for (const source of sources) {
      const gap = row.entities - (row.by_source[source] ?? 0);
      if (gap > 0) lines.push(`${csvCell(row.field)},${csvCell(source)},${gap}`);
    }
  }
  return `${lines.join("\n")}\n`;
}

/* ---- Discrepancies tab ------------------------------------------------- */

export type DiscrepancyLevel = "conflicts" | "conflicts_minor";

export interface DiscrepancyFilter {
  level: DiscrepancyLevel;
  /** Exact field name, or null for all. */
  field: string | null;
  /** A source that must be among the dissenters, or null for all. */
  source: string | null;
}

export function filterDiscrepancies(
  rows: DiscrepancyRow[],
  filter: DiscrepancyFilter,
): DiscrepancyRow[] {
  return rows.filter((row) => {
    if (filter.level === "conflicts" && row.level !== "conflict") return false;
    if (filter.field !== null && row.field !== filter.field) return false;
    if (filter.source !== null && !row.dissent.includes(filter.source)) return false;
    return true;
  });
}

/** Group the worklist by field, in first-appearance order. */
export function groupDiscrepancies(
  rows: DiscrepancyRow[],
): { field: string; rows: DiscrepancyRow[] }[] {
  const groups = new Map<string, DiscrepancyRow[]>();
  for (const row of rows) {
    const group = groups.get(row.field);
    if (group === undefined) groups.set(row.field, [row]);
    else group.push(row);
  }
  return [...groups].map(([field, groupRows]) => ({ field, rows: groupRows }));
}

/** Distinct field names of the worklist, in first-appearance order. */
export function discrepancyFields(rows: DiscrepancyRow[]): string[] {
  return [...new Set(rows.map((row) => row.field))];
}

/** Distinct dissenting sources of the worklist, in first-appearance order. */
export function discrepancySources(rows: DiscrepancyRow[]): string[] {
  return [...new Set(rows.flatMap((row) => row.dissent))];
}

/** Download link for the run's discrepancy export. */
export function discrepanciesDownloadUrl(
  runId: number,
  format: "csv" | "md" | "json",
  includeMinor: boolean,
): string {
  return `/api/canon/runs/${runId}/discrepancies?format=${format}&include_minor=${includeMinor}`;
}

/* ---- Entity warnings --------------------------------------------------- */

export interface EntityWarning {
  text: string;
  /** Where to look next; rendered as a link to that tab. */
  see: "identity" | "trace" | null;
}

function recordNoun(kind: string): string {
  if (kind === "person") return "author";
  if (kind === "venue") return "journal";
  return kind;
}

/**
 * The entity page warning area: identity conflicts, possible duplicates,
 * sources that returned several records where one is expected (built
 * client side), and failed sources.
 */
export function entityWarnings(entity: EntityView): EntityWarning[] {
  const warnings: EntityWarning[] = [];

  for (const conflict of entity.identity_conflicts) {
    const scheme = typeof conflict.scheme === "string" ? conflict.scheme : "identifier";
    const values = Array.isArray(conflict.values)
      ? conflict.values.filter((value): value is string => typeof value === "string")
      : [];
    warnings.push({
      text: `Records of this entity carry different ${scheme} values (${values.join(", ")}); they were not merged. See Identity.`,
      see: "identity",
    });
  }

  for (const duplicate of entity.possible_duplicates) {
    const id = typeof duplicate.canonical_id === "string" ? duplicate.canonical_id : "";
    const rule = typeof duplicate.rule === "string" ? duplicate.rule : "";
    warnings.push({
      text: `Another cluster may name the same entity (${id}); the match rule was ${rule}. See Identity.`,
      see: "identity",
    });
  }

  const oneExpected = entity.kind === "person" || entity.kind === "venue" || entity.kind === "work";
  const cardinalitySources = new Set((entity.warnings ?? []).map((warning) => warning.source));
  if (oneExpected) {
    for (const view of entity.sources) {
      // The fusion's own cardinality warning covers this source; the page
      // shows its sentence instead of this one.
      if (cardinalitySources.has(view.source)) continue;
      if (view.record_ids.length > 1) {
        const title = sourceInfo(view.source).title;
        warnings.push({
          text: `${title} has ${view.record_ids.length} ${recordNoun(entity.kind)} records in this entity, where one is expected; shared identifiers joined them. See Identity.`,
          see: "identity",
        });
      }
    }
  }

  for (const failure of entity.failures) {
    const source = typeof failure.source === "string" ? failure.source : "";
    const message = typeof failure.message === "string" ? failure.message : "ask failed";
    warnings.push({
      text: `${sourceInfo(source).title} failed: ${message}. See Trace.`,
      see: "trace",
    });
  }

  return warnings;
}

/* ---- Trace ------------------------------------------------------------- */

export interface TraceRound {
  round: number;
  /** "Round 1: asked with the DOI" line under the round header. */
  note: string;
  asks: AskView[];
}

/** Asks grouped by round, with the line that says what each round asked with. */
export function groupAsksByRound(asks: AskView[]): TraceRound[] {
  const rounds = new Map<number, AskView[]>();
  for (const ask of asks) {
    const round = rounds.get(ask.round);
    if (round === undefined) rounds.set(ask.round, [ask]);
    else round.push(ask);
  }
  return [...rounds]
    .sort(([left], [right]) => left - right)
    .map(([round, roundAsks]) => ({
      round,
      note: roundNote(round, roundAsks),
      asks: roundAsks,
    }));
}

function roundNote(round: number, asks: AskView[]): string {
  if (round > 1) return `asked with identifiers found in round ${round - 1}`;
  const schemes = [
    ...new Set(
      asks.flatMap((ask) =>
        ask.pids
          .map((pid) => (pid.indexOf(":") === -1 ? "" : pid.slice(0, pid.indexOf(":"))))
          .filter((scheme) => scheme !== ""),
      ),
    ),
  ];
  if (schemes.length === 0) return "asked with the query identifiers";
  return `asked with the ${schemes.map((scheme) => scheme.toUpperCase()).join(" and ")}`;
}

/** Common time span of a trace, in ms from the first ask's start. */
export function traceTimeline(asks: AskView[]): { start: number; length: number } {
  if (asks.length === 0) return { start: 0, length: 1 };
  const times = asks.map((ask) => Date.parse(ask.started_at));
  const start = Math.min(...times);
  const end = Math.max(...asks.map((ask, index) => times[index]! + ask.duration_ms));
  return { start, length: Math.max(end - start, 1) };
}

/**
 * One ask's outcome in words: what came back, and each failure by its class
 * with the exception name in brackets. A failure stored before classes
 * existed names the exception only.
 */
export function askOutcome(ask: AskView): string {
  const found = new Set(Object.values(ask.found).flat()).size;
  const parts: string[] = [];
  if (found > 0) parts.push(`Found ${found} record${found === 1 ? "" : "s"}`);
  if (ask.not_found.length > 0) parts.push(`${ask.not_found.length} not found`);
  const routed = Object.keys(ask.identifier_used ?? {}).length;
  if (routed > 0) parts.push(`${routed} reached through another identifier`);
  for (const failure of ask.failures as SourceFailure[]) {
    const type = typeof failure.error_type === "string" ? failure.error_type : "error";
    const status = typeof failure.status_code === "number" ? ` ${failure.status_code}` : "";
    const detail = `${type}${status}`;
    parts.push(failure.failure_class === undefined ? `Failed: ${detail}` : `Failed: ${failure.failure_class} (${detail})`);
  }
  if (parts.length === 0) parts.push("No answer");
  return parts.join(", ");
}

/* ---- Union fields ------------------------------------------------------ */

/** Merged items with the widest support first; ties keep their order. */
export function sortUnionItems(items: UnionItem[]): UnionItem[] {
  return items
    .map((item, index) => ({ item, index }))
    .sort(
      (left, right) =>
        right.item.sources.length - left.item.sources.length || left.index - right.index,
    )
    .map(({ item }) => item);
}

/* ---- Canon home -------------------------------------------------------- */

export const KINDS: { id: CanonKind; label: string }[] = [
  { id: "work", label: "Works" },
  { id: "person", label: "Persons" },
  { id: "organization", label: "Organizations" },
  { id: "venue", label: "Venues" },
  { id: "project", label: "Projects" },
];

/** One slate line under the kind control: the identifiers this kind accepts. */
export const KIND_ID_HINTS: Record<CanonKind, string> = {
  work: "DOI, OpenAlex W id, PMID, PMCID, or arXiv id, one per line",
  person: "ORCID or OpenAlex A id, one per line",
  organization: "ROR, Crossref funder DOI, or OpenAlex I id, one per line",
  venue: "ISSN or OpenAlex S id, one per line",
  project: "award:<funder>/<number> or OpenAIRE project id, one per line",
};

/** Example identifiers per kind, from packages/bibliocanon/examples. */
export const KIND_EXAMPLES: Record<CanonKind, string[]> = {
  work: ["10.1038/s41467-019-10468-7"],
  person: ["0000-0002-1825-0097"],
  organization: ["https://ror.org/006hf6230", "10.13039/501100003246"],
  venue: ["0028-0836"],
  project: ["award:EC/101057699"],
};

/** Split a paste on newlines and commas; drop empties and duplicates. */
export function parseIdentifiers(text: string): {
  ids: string[];
  duplicatesRemoved: number;
} {
  const seen = new Set<string>();
  const ids: string[] = [];
  for (const raw of text.split(/[\n,]/)) {
    const id = raw.trim();
    if (id === "") continue;
    const key = id.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    ids.push(id);
  }
  const entered = text.split(/[\n,]/).filter((raw) => raw.trim() !== "").length;
  return { ids, duplicatesRemoved: entered - ids.length };
}
