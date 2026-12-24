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

/** One field-level disagreement of a canon run. */
export type DiscrepancyRow = Schemas["DiscrepancyRow"];

/** JSON body of GET /api/canon/runs/{id}/discrepancies. */
export type DiscrepanciesPage = Schemas["DiscrepancyList"];

/** One accumulated job event. */
export type JobEvent =
  | { type: "ask"; ask: AskView }
  | { type: "progress"; progress: JobProgress };

/**
 * One failure of a source ask; mirrors `bibliocanon.SourceFailure`. The
 * schema types failures as open objects, so every field is optional here.
 * A run stored before failure classes existed carries only `source`,
 * `error_type`, `message`, and `retryable`.
 */
export type SourceFailure = AskView["failures"][number] & {
  source?: string;
  error_type?: string;
  message?: string;
  retryable?: boolean;
  /** One of the values of `bibliocanon.FailureClass`. */
  failure_class?: string;
  /** `you`, `source`, `maintainers`, or `none`. */
  owner?: string;
  /** One sentence that says what to do next. */
  next_action?: string;
};

/* ---- Curation (wave 2), over the generated schema ----------------------- */

/** Why a curator dismissed a disagreement class. */
export type DismissReason = Schemas["DismissReason"];

/** One stored dismissal of a disagreement class. */
export type DismissalView = Schemas["DismissalView"];

/** Body of POST /api/canon/dismissals. */
export type DismissalCreate = Schemas["DismissalCreate"];

/** One stored pin: a curator's fixed choice for one field of one entity. */
export type PinView = Schemas["PinView"];

/** Body of POST /api/canon/pins. */
export type PinCreate = Schemas["PinCreate"];

/** A source that returned several records for one entity and how fusion used them. */
export type CardinalityWarningView = Schemas["CardinalityWarningView"];

/** One field difference a policy change would make. */
export type FusionChangeView = Schemas["FusionChangeView"];

/** Response of POST /api/canon/runs/{id}/what-if. */
export type WhatIfResponse = Schemas["WhatIfResponse"];

/** One source of a kind with its display name and documented data license. */
export type PolicySourceView = Schemas["PolicySource"];

/** The default fusion policy of one kind, from GET /api/canon/policy/{kind}. */
export type PolicyView = Schemas["PolicyView"];

/** The policy a what-if request sends, mirroring FusionPolicy.to_json(). */
export type PolicyChange = Schemas["WhatIfPolicy"];
