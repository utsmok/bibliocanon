import type { components } from "./schema";

type Schemas = components["schemas"];

/** Named aliases over the generated OpenAPI schema components. */
export type AskView = Schemas["AskView"];
export type CacheBucket = Schemas["CacheBucket"];
export type CacheClear = Schemas["CacheClear"];
export type CacheSettings = Schemas["CacheSettings"];
export type CacheStats = Schemas["CacheStats"];
export type CacheSummary = Schemas["CacheSummary"];
export type CanonRequest = Schemas["CanonRequest"];
export type CanonRunDetail = Schemas["CanonRunDetail"];
export type CanonRunSummary = Schemas["CanonRunSummary"];
export type CanonSettings = Schemas["CanonSettings"];
export type Catalog = Schemas["Catalog"];
export type Cleared = Schemas["Cleared"];
export type ClientSettings = Schemas["ClientSettings"];
export type ClientSpec = Schemas["ClientSpec"];
export type Correction = Schemas["Correction"];
export type DashboardSettings = Schemas["DashboardSettings"];
export type EntityRow = Schemas["EntityRow"];
export type EntityView = Schemas["EntityView"];
export type FieldAgreement = Schemas["FieldAgreement"];
export type FieldCoverage = Schemas["FieldCoverage"];
export type FieldView = Schemas["FieldView"];
export type HarvestRequest = Schemas["HarvestRequest"];
export type HttpExchange = Schemas["HttpExchange"];
export type Identified = Schemas["Identified"];
export type ItemsPage = Schemas["ItemsPage"];
export type JobStarted = Schemas["JobStarted"];
export type JoinEdgeView = Schemas["JoinEdgeView"];
export type MethodSpec = Schemas["MethodSpec"];
export type OaiRepository = Schemas["OaiRepository"];
export type OaiTestResult = Schemas["OaiTestResult"];
export type PairAgreement = Schemas["PairAgreement"];
export type ParamSpec = Schemas["ParamSpec"];
export type ResourceSpec = Schemas["ResourceSpec"];
export type RuleView = Schemas["RuleView"];
export type RunError = Schemas["RunError"];
export type RunItem = Schemas["RunItem"];
export type RunRequest = Schemas["RunRequest"];
export type RunResult = Schemas["RunResult"];
export type RunSummary = Schemas["RunSummary"];
export type SettingField = Schemas["SettingField"];
export type SettingValue = Schemas["SettingValue"];
export type SettingsView = Schemas["SettingsView"];
export type SettingsUpdate = Schemas["SettingsUpdate"];
export type SourceRecordView = Schemas["SourceRecordView"];
export type SourceView = Schemas["SourceView"];
export type StoragePaths = Schemas["StoragePaths"];
export type Suggestion = Schemas["Suggestion"];
export type UnionItem = Schemas["UnionItem"];

/** Where a client setting's current value comes from. */
export type ValueOrigin = Schemas["SettingValue"]["origin"];

/** One parameter's type in the run form. */
export type ParamType = Schemas["ParamSpec"]["type"];

/** The result shape of a client method. */
export type ResultShape = Schemas["MethodSpec"]["shape"];

/** Canon entity kinds the resolver supports. */
export type CanonKind = Schemas["CanonRequest"]["kind"];

/** Sources available per entity kind, from GET /api/canon/sources. */
export type CanonSources = Record<string, { defaults: string[]; available: string[] }>;

/** Progress event of a canon job. */
export interface JobProgress {
  done: number;
  total: number;
  phase: string;
}

/** One field-level disagreement of a canon run; mirrors `DiscrepancyRow` in
 * schemas.py. The discrepancies endpoint also serves CSV and Markdown, so
 * the generated OpenAPI schema types its JSON only as `unknown`. */
export interface DiscrepancyRow {
  index: number;
  label: string;
  kind: string;
  canonical_id: string;
  field: string;
  level: "minor" | "conflict";
  chosen: string[];
  chosen_value: unknown;
  values: Record<string, unknown>;
  dissent: string[];
  fix_at: Record<string, { who: string; url?: string | null }>;
}

/** One accumulated job event. */
export type JobEvent =
  | { type: "ask"; ask: AskView }
  | { type: "progress"; progress: JobProgress };
