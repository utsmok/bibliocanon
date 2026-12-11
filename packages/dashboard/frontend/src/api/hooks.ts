/** React Query hooks for every dashboard endpoint, plus SSE job events. */

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, del, post, put } from "./client";
import type {
  CacheStats,
  CanonKind,
  CanonRunDetail,
  CanonRunSummary,
  CanonSources,
  Catalog,
  Cleared,
  DashboardSettings,
  DiscrepanciesPage,
  DiscrepancyRow,
  DismissalCreate,
  DismissalView,
  EntityView,
  HarvestRequest,
  HttpExchange,
  Identified,
  AskView,
  ItemsPage,
  JobEvent,
  JobProgress,
  JobStarted,
  OaiTestResult,
  PinCreate,
  PinView,
  PolicyChange,
  PolicyView,
  RunResult,
  RunSummary,
  RuleView,
  SettingsView,
  SettingsUpdate,
  SourceRecordView,
  StoragePaths,
  WhatIfResponse,
} from "./types";

const PAGE = 50;

/** Get the dashboard settings envelope: paths, dashboard settings, client values. */
export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => api<SettingsView>("/api/settings", { signal }),
  });
}

export function useUpdateClientSettings(module: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (update: SettingsUpdate) =>
      put(`/api/settings/clients/${module}`, update),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });
}

export function useUpdateDashboardSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (dashboard: DashboardSettings) =>
      put("/api/settings/dashboard", dashboard),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });
}

export function useOaiTest() {
  return useMutation({
    mutationFn: (repository: { endpoint: string; metadata_prefix: string }) =>
      post<OaiTestResult>("/api/settings/oai/test", repository),
  });
}

export function useCatalog() {
  return useQuery({
    queryKey: ["catalog"],
    queryFn: ({ signal }) => api<Catalog>("/api/catalog", { signal }),
    staleTime: Infinity,
  });
}

export function useStoragePaths(): StoragePaths | undefined {
  const settings = useSettings();
  return settings.data?.paths;
}

export function useRun(runId: number | string) {
  return useQuery({
    queryKey: ["runs", String(runId)],
    queryFn: ({ signal }) => api<RunResult>(`/api/runs/${runId}`, { signal }),
  });
}

interface RunsFilter {
  client?: string;
}

export function useRuns(filter: RunsFilter = {}) {
  return useInfiniteQuery({
    queryKey: ["runs", "list", filter.client ?? null],
    queryFn: ({ pageParam, signal }) =>
      api<RunSummary[]>(
        `/api/runs?limit=${PAGE}&offset=${pageParam}${filter.client ? `&client=${encodeURIComponent(filter.client)}` : ""}`,
        { signal },
      ),
    initialPageParam: 0,
    getNextPageParam: (last, allPages) =>
      last.length === PAGE ? allPages.length * PAGE : undefined,
  });
}

export function useRunItems(runId: number | string) {
  return useInfiniteQuery({
    queryKey: ["runs", String(runId), "items"],
    queryFn: ({ pageParam, signal }) =>
      api<ItemsPage>(`/api/runs/${runId}/items?offset=${pageParam}&limit=${PAGE}`, { signal }),
    initialPageParam: 0,
    getNextPageParam: (last) =>
      last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined,
  });
}

export function useDeleteRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (runId: number) => del<Cleared>(`/api/runs/${runId}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
  });
}

export function useHttpMeta(httpId: number | null) {
  return useQuery({
    queryKey: ["http", String(httpId)],
    queryFn: ({ signal }) => api<HttpExchange>(`/api/http/${httpId}/meta`, { signal }),
    enabled: httpId !== null,
  });
}

export function useCacheStats() {
  return useQuery({
    queryKey: ["cache"],
    queryFn: ({ signal }) => api<CacheStats>("/api/cache", { signal }),
  });
}

export function useCacheClear() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (clear: { scope: "client" | "canon" | "all"; name?: string; resource?: string }) =>
      post<Cleared>("/api/cache/clear", clear),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["cache"] });
    },
  });
}

export function useIdentify() {
  return useMutation({
    mutationFn: (text: string) => post<Identified>("/api/identify", { text }),
  });
}

export function useCanonResolve() {
  return useMutation({
    mutationFn: (request: { kind: CanonKind; ids: string[]; refresh?: boolean }) =>
      post<JobStarted>("/api/canon/resolve", { refresh: false, ...request }),
  });
}

export function useCanonHarvest() {
  return useMutation({
    mutationFn: (request: HarvestRequest) => post<JobStarted>("/api/canon/harvest", request),
  });
}

export function useCanonDiscrepancies(runId: number | string, includeMinor: boolean, includeDismissed = false) {
  return useQuery({
    queryKey: ["canon", "runs", String(runId), "discrepancies", includeMinor, includeDismissed],
    queryFn: ({ signal }) =>
      api<DiscrepanciesPage | DiscrepancyRow[]>(
        `/api/canon/runs/${runId}/discrepancies?format=json&include_minor=${includeMinor}&include_dismissed=${includeDismissed}`,
        { signal },
      ),
    // The endpoint served a bare row list before the curation wave; accept
    // both shapes so the tab renders while the service still runs old code.
    select: (page): DiscrepanciesPage =>
      Array.isArray(page) ? { items: page, dismissed_count: 0 } : page,
  });
}

export function useDismissals(kind?: string) {
  return useQuery({
    queryKey: ["canon", "dismissals", kind ?? null],
    queryFn: ({ signal }) =>
      api<DismissalView[]>(`/api/canon/dismissals${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`, { signal }),
  });
}

export function useCreateDismissal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (dismissal: DismissalCreate) => post<DismissalView>("/api/canon/dismissals", dismissal),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["canon", "dismissals"] });
      // The discrepancies list of every run is filtered by the dismissals.
      void queryClient.invalidateQueries({ queryKey: ["canon", "runs"] });
    },
  });
}

export function useDeleteDismissal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => del<void>(`/api/canon/dismissals/${id}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["canon", "dismissals"] });
      void queryClient.invalidateQueries({ queryKey: ["canon", "runs"] });
    },
  });
}

export function usePins(filter: { canonical_id?: string; kind?: string } = {}) {
  const params = new URLSearchParams();
  if (filter.canonical_id !== undefined) params.set("canonical_id", filter.canonical_id);
  if (filter.kind !== undefined) params.set("kind", filter.kind);
  const query = params.toString();
  return useQuery({
    queryKey: ["canon", "pins", filter.canonical_id ?? null, filter.kind ?? null],
    queryFn: ({ signal }) => api<PinView[]>(`/api/canon/pins${query ? `?${query}` : ""}`, { signal }),
  });
}

export function useCreatePin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (pin: PinCreate) => post<PinView>("/api/canon/pins", pin),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["canon", "pins"] });
      // Entity views apply pins at read time, so every view refetches.
      void queryClient.invalidateQueries({ queryKey: ["canon", "runs"] });
    },
  });
}

export function useDeletePin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => del<void>(`/api/canon/pins/${id}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["canon", "pins"] });
      void queryClient.invalidateQueries({ queryKey: ["canon", "runs"] });
    },
  });
}

export function useCanonPolicy(kind: string) {
  return useQuery({
    queryKey: ["canon", "policy", kind],
    queryFn: ({ signal }) => api<PolicyView>(`/api/canon/policy/${encodeURIComponent(kind)}`, { signal }),
  });
}

export function useWhatIf(runId: number | string) {
  return useMutation({
    mutationFn: (policy: PolicyChange) => post<WhatIfResponse>(`/api/canon/runs/${runId}/what-if`, { policy }),
  });
}

export function useCanonRuns() {
  return useInfiniteQuery({
    queryKey: ["canon", "runs", "list"],
    queryFn: ({ pageParam, signal }) =>
      api<CanonRunSummary[]>(`/api/canon/runs?limit=${PAGE}&offset=${pageParam}`, { signal }),
    initialPageParam: 0,
    getNextPageParam: (last, allPages) =>
      last.length === PAGE ? allPages.length * PAGE : undefined,
  });
}

export function useCanonRun(runId: number | string) {
  return useQuery({
    queryKey: ["canon", "runs", String(runId)],
    queryFn: ({ signal }) => api<CanonRunDetail>(`/api/canon/runs/${runId}`, { signal }),
  });
}

export function useCanonEntity(runId: number | string, index: number) {
  return useQuery({
    queryKey: ["canon", "runs", String(runId), "entity", index],
    queryFn: ({ signal }) => api<EntityView>(`/api/canon/runs/${runId}/entities/${index}`, { signal }),
  });
}

export function useCanonRules(kind: string) {
  return useQuery({
    queryKey: ["canon", "rules", kind],
    queryFn: ({ signal }) => api<{ [field: string]: RuleView }>(`/api/canon/rules/${kind}`, { signal }),
  });
}

export function useCanonRecord(source: string, kind: string, recordId: string) {
  return useQuery({
    queryKey: ["canon", "records", source, kind, recordId],
    // Record ids can carry `?`, `#`, or `/` (DOIs, URLs); encoding keeps
    // them inside the path segment the backend receives.
    queryFn: ({ signal }) =>
      api<SourceRecordView>(
        `/api/canon/records/${encodeURIComponent(source)}/${encodeURIComponent(kind)}/${encodeURIComponent(recordId)}`,
        { signal },
      ),
  });
}

export function useCanonSources() {
  return useQuery({
    queryKey: ["canon", "sources"],
    queryFn: ({ signal }) => api<CanonSources>("/api/canon/sources", { signal }),
    staleTime: Infinity,
  });
}

export function useDeleteCanonRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (runId: number) => del<Cleared>(`/api/canon/runs/${runId}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["canon", "runs"] });
    },
  });
}

export interface JobState {
  /** Asks and progress events in arrival order. */
  events: JobEvent[];
  status: "connecting" | "running" | "done" | "error";
  error: string | null;
  canonRunId: number | null;
}

const IDLE_STATE: JobState = {
  events: [],
  status: "connecting",
  error: null,
  canonRunId: null,
};

/**
 * Follow one canon job's server-sent events: `ask` and `progress` events
 * accumulate; `done` or `error` resolves the stream. State resets when the
 * jobId changes, so a new job never inherits an old job's events.
 */
export function useJobEvents(jobId: string | null): JobState {
  const [state, setState] = useState<JobState>(IDLE_STATE);
  const eventsRef = useRef<JobEvent[]>([]);

  useEffect(() => {
    if (jobId === null) {
      eventsRef.current = [];
      setState(IDLE_STATE);
      return;
    }
    eventsRef.current = [];
    setState(IDLE_STATE);
    const source = new EventSource(`/api/jobs/${jobId}/events`);
    const push = (event: JobEvent) => {
      eventsRef.current = [...eventsRef.current, event];
      setState((previous) => ({
        ...previous,
        events: eventsRef.current,
        status: "running",
      }));
    };

    source.addEventListener("ask", (event) => {
      const ask = parseSsePayload<AskView>(event);
      if (ask !== null) push({ type: "ask", ask });
    });
    source.addEventListener("progress", (event) => {
      const progress = parseSsePayload<JobProgress>(event);
      if (progress !== null) push({ type: "progress", progress });
    });
    source.addEventListener("done", (event) => {
      const parsed = parseSsePayload<{ canon_run_id: number }>(event);
      setState((previous) => ({
        ...previous,
        status: "done",
        canonRunId: parsed?.canon_run_id ?? null,
      }));
      source.close();
    });
    source.addEventListener("error", (event) => {
      // A named `error` SSE event carries the job's message; a transport
      // failure arrives as a plain Event without data.
      const parsed = parseSsePayload<{ message: string }>(event);
      const message = parsed?.message ?? "The canon job failed before it finished.";
      setState((previous) => ({ ...previous, status: "error", error: message }));
      source.close();
    });

    return () => source.close();
  }, [jobId]);

  return state;
}

/** SSE payload parsed as JSON, or null for transport events and malformed payloads. */
function parseSsePayload<T>(event: Event): T | null {
  if (!(event instanceof MessageEvent) || typeof event.data !== "string") return null;
  try {
    return JSON.parse(event.data) as T;
  } catch {
    return null;
  }
}
