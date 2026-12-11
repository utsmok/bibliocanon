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
  DiscrepancyRow,
  EntityView,
  HarvestRequest,
  HttpExchange,
  Identified,
  ItemsPage,
  JobEvent,
  JobStarted,
  OaiTestResult,
  RunResult,
  RunSummary,
  RuleView,
  SettingsView,
  SettingsUpdate,
  SourceRecordView,
  StoragePaths,
} from "./types";

const PAGE = 50;

/** Get the dashboard settings envelope: paths, dashboard settings, client values. */
export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => api<SettingsView>("/api/settings"),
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
    queryFn: () => api<Catalog>("/api/catalog"),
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
    queryFn: () => api<RunResult>(`/api/runs/${runId}`),
  });
}

interface RunsFilter {
  client?: string;
}

export function useRuns(filter: RunsFilter = {}) {
  return useInfiniteQuery({
    queryKey: ["runs", "list", filter.client ?? null],
    queryFn: ({ pageParam }) =>
      api<RunSummary[]>(
        `/api/runs?limit=${PAGE}&offset=${pageParam}${filter.client ? `&client=${encodeURIComponent(filter.client)}` : ""}`,
      ),
    initialPageParam: 0,
    getNextPageParam: (last, allPages) =>
      last.length === PAGE ? allPages.length * PAGE : undefined,
  });
}

export function useRunItems(runId: number | string) {
  return useInfiniteQuery({
    queryKey: ["runs", String(runId), "items"],
    queryFn: ({ pageParam }) =>
      api<ItemsPage>(`/api/runs/${runId}/items?offset=${pageParam}&limit=${PAGE}`),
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
    queryFn: () => api<HttpExchange>(`/api/http/${httpId}/meta`),
    enabled: httpId !== null,
  });
}

export function useCacheStats() {
  return useQuery({
    queryKey: ["cache"],
    queryFn: () => api<CacheStats>("/api/cache"),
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

export function useCanonDiscrepancies(runId: number | string, includeMinor: boolean) {
  return useQuery({
    queryKey: ["canon", "runs", String(runId), "discrepancies", includeMinor],
    queryFn: () =>
      api<DiscrepancyRow[]>(
        `/api/canon/runs/${runId}/discrepancies?format=json&include_minor=${includeMinor}`,
      ),
  });
}

export function useCanonRuns() {
  return useInfiniteQuery({
    queryKey: ["canon", "runs", "list"],
    queryFn: ({ pageParam }) =>
      api<CanonRunSummary[]>(`/api/canon/runs?limit=${PAGE}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, allPages) =>
      last.length === PAGE ? allPages.length * PAGE : undefined,
  });
}

export function useCanonRun(runId: number | string) {
  return useQuery({
    queryKey: ["canon", "runs", String(runId)],
    queryFn: () => api<CanonRunDetail>(`/api/canon/runs/${runId}`),
  });
}

export function useCanonEntity(runId: number | string, index: number) {
  return useQuery({
    queryKey: ["canon", "runs", String(runId), "entity", index],
    queryFn: () => api<EntityView>(`/api/canon/runs/${runId}/entities/${index}`),
  });
}

export function useCanonRules(kind: string) {
  return useQuery({
    queryKey: ["canon", "rules", kind],
    queryFn: () => api<{ [field: string]: RuleView }>(`/api/canon/rules/${kind}`),
  });
}

export function useCanonRecord(source: string, kind: string, recordId: string) {
  return useQuery({
    queryKey: ["canon", "records", source, kind, recordId],
    queryFn: () => api<SourceRecordView>(`/api/canon/records/${source}/${kind}/${recordId}`),
  });
}

export function useCanonSources() {
  return useQuery({
    queryKey: ["canon", "sources"],
    queryFn: () => api<CanonSources>("/api/canon/sources"),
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

/**
 * Follow one canon job's server-sent events: `ask` and `progress` events
 * accumulate; `done` or `error` resolves the stream.
 */
export function useJobEvents(jobId: string | null): JobState {
  const [state, setState] = useState<JobState>({
    events: [],
    status: "connecting",
    error: null,
    canonRunId: null,
  });
  const eventsRef = useRef<JobEvent[]>([]);

  useEffect(() => {
    if (jobId === null) return;
    eventsRef.current = [];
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
      const data = sseData(event);
      if (data !== null) push({ type: "ask", ask: JSON.parse(data) });
    });
    source.addEventListener("progress", (event) => {
      const data = sseData(event);
      if (data !== null) push({ type: "progress", progress: JSON.parse(data) });
    });
    source.addEventListener("done", (event) => {
      const data = sseData(event);
      if (data === null) return;
      const parsed = JSON.parse(data) as { canon_run_id: number };
      setState((previous) => ({ ...previous, status: "done", canonRunId: parsed.canon_run_id }));
      source.close();
    });
    source.addEventListener("error", (event) => {
      // A named `error` SSE event carries the job's message; a transport
      // failure arrives as a plain Event without data.
      const data = sseData(event);
      const message = data === null
        ? "The canon job failed before it finished."
        : (JSON.parse(data) as { message: string }).message;
      setState((previous) => ({ ...previous, status: "error", error: message }));
      source.close();
    });

    return () => source.close();
  }, [jobId]);

  return state;
}

/** SSE payload of an event, or null for transport events without data. */
function sseData(event: Event): string | null {
  if (event instanceof MessageEvent && typeof event.data === "string") return event.data;
  return null;
}
