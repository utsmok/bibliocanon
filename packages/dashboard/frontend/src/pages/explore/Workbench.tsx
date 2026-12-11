import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router";
import type { ClientSpec, MethodSpec, RunResult, SettingsView } from "../../api/types";
import { useCatalog, useRun, useSettings } from "../../api/hooks";
import { api } from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { ErrorState } from "../../components/ErrorState";
import { Skeleton } from "../../components/Skeleton";
import { argsFromFormValues, decodeSelection, formValuesFromArgs, runRequest, selectionToParams } from "../../lib/params";
import type { FormValues, Selection } from "../../lib/params";
import { queryFromRequest, runCall } from "./api";
import { CallForm } from "./components/CallForm";
import type { CacheControls } from "./components/CallForm";
import { ClientList } from "./components/ClientList";
import { ResultView } from "./components/ResultView";
import { presetsFor } from "./presets";
import type { ClientPreset } from "./presets";

interface WorkbenchProps {
  /** The run shown on /explore/runs/:id; absent on /explore. */
  runId?: number;
}

/**
 * The explore workbench: client list, call form, and results in three
 * panes from 1280px, stacked below. Selection and form state live in the
 * URL so runs are linkable.
 */
export function Workbench({ runId }: WorkbenchProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const catalog = useCatalog();
  const settings = useSettings();

  const selection = decodeSelection(searchParams);
  const clients = catalog.data?.clients ?? [];
  const client = clients.find((entry) => entry.module === selection?.client);
  const method = client !== undefined ? findMethod(client, selection) : undefined;

  const cache: CacheControls = {
    refresh: searchParams.get("refresh") === "1",
    maxAge: searchParams.get("max_age") ?? defaultMaxAge(settings.data),
  };

  const [draft, setDraft] = useState<FormValues>({});
  const [draftFor, setDraftFor] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  // The key covers the full selection including args, so a deep link to the
  // same client and method with different ids still refreshes the form.
  const methodKey = selection === null ? null : `${selection.client}\n${selection.resource ?? ""}\n${selection.method}\n${JSON.stringify(selection.args)}`;
  if (method !== undefined && selection !== null && draftFor !== methodKey) {
    setDraftFor(methodKey);
    setDraft(formValuesFromArgs(method, selection.args));
    setErrors({});
  }

  const runMutation = useMutation({
    mutationFn: runCall,
    onSuccess: (result, request) => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      navigate(`/explore/runs/${result.id}?${queryFromRequest(request)}`);
    },
  });

  function writeSelection(next: Selection, replace = false) {
    const params = new URLSearchParams(searchParams);
    for (const key of ["client", "resource", "method", "args"]) params.delete(key);
    for (const [key, value] of selectionToParams(next)) params.set(key, value);
    setSearchParams(params, { replace });
  }

  // Opened directly on /explore/runs/:id: prefill the form from the run.
  // Tracked per run id, so moving between two run pages refills both times.
  const [prefilledRun, setPrefilledRun] = useState<number | null>(null);
  useEffect(() => {
    if (runId === undefined || selection !== null || prefilledRun === runId) return;
    setPrefilledRun(runId);
    queryClient
      .fetchQuery({
        queryKey: ["runs", String(runId)],
        queryFn: () => api<RunResult>(`/api/runs/${runId}`),
      })
      .then((data) => {
        writeSelection(
          { client: data.client, resource: data.resource, method: data.method, args: data.args },
          true,
        );
      })
      .catch(() => {
        // RunPane shows the load error; the form stays empty.
      });
    // selection is null on exactly the passes this effect should act.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, selection === null, prefilledRun]);

  function changeSelection(next: { client?: string; resource?: string | null; method?: string }) {
    if (clients.length === 0) return;
    const module = next.client ?? selection?.client ?? "";
    const target = clients.find((entry) => entry.module === module) ?? clients[0]!;

    const kept = selection?.client === target.module ? selection : null;
    let resource: string | null;
    if (next.resource !== undefined) {
      resource = next.resource;
    } else if (kept?.resource != null) {
      resource = kept.resource;
    } else {
      resource = target.resources[0]?.name ?? null;
    }
    if (resource === null && target.client_methods.length === 0 && target.resources.length > 0) {
      resource = target.resources[0]!.name;
    }

    const methods =
      resource === null
        ? target.client_methods
        : (target.resources.find((entry) => entry.name === resource)?.methods ?? []);
    let name = next.method;
    if (name === undefined && kept !== null && kept.resource === resource) name = kept.method;
    if (name === undefined || !methods.some((entry) => entry.name === name)) {
      name = methods[0]?.name ?? "";
    }
    if (name === "" && resource === null && target.resources.length > 0) {
      resource = target.resources[0]!.name;
      name = target.resources[0]!.methods[0]?.name ?? "";
    }

    const sameCall = kept !== null && kept.resource === resource && kept.method === name;
    writeSelection({
      client: target.module,
      resource,
      method: name,
      args: sameCall ? (kept?.args ?? {}) : {},
    });
  }

  function applyPreset(preset: ClientPreset) {
    if (preset.method === null) return;
    writeSelection({
      client: client?.module ?? selection?.client ?? "",
      resource: preset.resource,
      method: preset.method,
      args: preset.args,
    });
  }

  function changeValue(name: string, value: string) {
    setDraft((previous) => ({ ...previous, [name]: value }));
    setErrors((current) => {
      if (!(name in current)) return current;
      const rest = { ...current };
      delete rest[name];
      return rest;
    });
  }

  function run() {
    if (selection === null || method === undefined) return;
    const { args, errors: fieldErrors } = argsFromFormValues(method, draft);
    if (Object.keys(fieldErrors).length > 0) {
      setErrors(fieldErrors);
      document
        .querySelector<HTMLElement>('#explore-form [aria-invalid="true"]')
        ?.focus();
      return;
    }
    const maxAgeHours = Number(cache.maxAge);
    const request = runRequest(
      { ...selection, args },
      {
        refresh: cache.refresh,
        maxAgeHours: cache.maxAge !== "" && Number.isFinite(maxAgeHours) ? maxAgeHours : null,
      },
    );
    writeSelection({ ...selection, args });
    runMutation.mutate(request);
  }

  const presets = client === undefined ? [] : presetsFor(client);

  return (
    <section className="flex min-h-0 flex-col gap-4">
      <h1 className="font-[family-name:var(--font-display)] text-page font-bold tracking-[-0.025em]">
        Explore
      </h1>
      <div className="grid min-h-0 items-start gap-4 xl:grid-cols-[16rem_24rem_minmax(0,1fr)]">
        <div className="min-h-0 xl:max-h-[calc(100dvh-10rem)] xl:overflow-y-auto xl:pr-1">
          {catalog.isPending ? (
            <div className="flex flex-col gap-1" role="status" aria-label="Loading clients">
              {Array.from({ length: 8 }, (_, index) => (
                <Skeleton key={index} className="h-10 w-full" />
              ))}
            </div>
          ) : catalog.isError ? (
            <ErrorState
              problem="The client catalog could not be loaded"
              error={catalog.error}
              onRetry={() => void catalog.refetch()}
            />
          ) : (
            <ClientList
              clients={clients}
              settings={settings.data}
              selectedModule={selection?.client ?? null}
              onSelect={(module) => changeSelection({ client: module })}
            />
          )}
        </div>
        <div className="min-w-0">
          {client !== undefined && selection !== null && method !== undefined ? (
            <CallForm
              client={client}
              selection={selection}
              values={draft}
              errors={errors}
              cache={cache}
              presets={presets}
              running={runMutation.isPending}
              onSelectionChange={changeSelection}
              onApplyPreset={applyPreset}
              onValueChange={changeValue}
              onCacheChange={(next) => {
                const params = new URLSearchParams(searchParams);
                if (next.refresh) params.set("refresh", "1");
                else params.delete("refresh");
                if (next.maxAge !== defaultMaxAge(settings.data)) params.set("max_age", next.maxAge);
                else params.delete("max_age");
                setSearchParams(params, { replace: true });
              }}
              onRun={run}
            />
          ) : (
            <EmptyState message="Pick a client, then a resource and method, and fill the parameters." />
          )}
        </div>
        <div className="min-w-0 flex flex-col gap-3">
          {runMutation.isError && (
            <ErrorState
              problem="The run failed"
              error={runMutation.error}
              retryLabel="Run again"
              onRetry={run}
            />
          )}
          {runId === undefined ? (
            <EmptyState message="Pick a method and run it. Results stay stored so that you can reopen them from History." />
          ) : (
            <RunPane runId={runId} client={client} />
          )}
        </div>
      </div>
    </section>
  );
}

/** Result pane with its own run query, mounted only for a real run id. */
function RunPane({ runId, client }: { runId: number; client: ClientSpec | undefined }) {
  const run = useRun(runId);
  if (run.isPending) {
    return (
      <div className="flex flex-col gap-2" role="status" aria-label="Loading result">
        <Skeleton className="h-4 w-80" />
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (run.isError) {
    return <ErrorState error={run.error} problem="The run could not be loaded" />;
  }
  return <ResultView run={run.data} clientTitle={client?.title ?? run.data.client} docsUrl={client?.docs_url} />;
}

/** The method the selection names: from the resource, or from the client. */
function findMethod(client: ClientSpec, selection: Selection | null): MethodSpec | undefined {
  if (selection === null) return undefined;
  if (selection.resource === null) {
    return client.client_methods.find((entry) => entry.name === selection.method);
  }
  return client.resources
    .find((entry) => entry.name === selection.resource)
    ?.methods.find((entry) => entry.name === selection.method);
}

function defaultMaxAge(settings: SettingsView | undefined): string {
  const value = settings?.dashboard.cache.max_age_hours;
  return value === undefined ? "" : String(value);
}
