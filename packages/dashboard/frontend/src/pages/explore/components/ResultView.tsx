import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { AlertTriangle, BookOpen } from "lucide-react";
import type { RunItem, RunResult } from "../../../api/types";
import { Button } from "../../../components/Button";
import { Disclosure } from "../../../components/Disclosure";
import { DownloadMenu } from "../../../components/DownloadMenu";
import { InspectorPanel } from "../../../components/InspectorPanel";
import { JsonView } from "../../../components/JsonView";
import { ProvenanceLine } from "../../../components/ProvenanceLine";
import { Skeleton } from "../../../components/Skeleton";
import { TabGroup, TabPanel, Tabs } from "../../../components/Tabs";
import { VirtualRows } from "../../../components/VirtualRows";
import { formatNumber } from "../../../lib/format";
import { fetchItems, fetchModelSchema } from "../api";
import { callSummary } from "../../../lib/params";
import { ModelFields } from "./ModelFields";
import { RecordCard } from "./RecordCard";
import { ResponseView } from "./ResponseView";
import { ResultTable } from "./ResultTable";

interface ResultViewProps {
  run: RunResult;
  clientTitle: string;
  docsUrl: string | undefined;
}

type Inspector =
  | { kind: "json"; title: string; value: unknown }
  | { kind: "fields" }
  | null;

/** The right pane: provenance header, result tabs, paging, inspector. */
export function ResultView({ run, clientTitle, docsUrl }: ResultViewProps) {
  const [searchParams] = useSearchParams();
  const [extraItems, setExtraItems] = useState<RunItem[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [inspector, setInspector] = useState<Inspector>(null);

  const listShape = run.shape === "one" || run.shape === "many" || run.shape === "page" || run.shape === "map";
  const defaultView = listShape ? "records" : "json";
  const requestedView = searchParams.get("view");
  const view = viewAllowed(requestedView, listShape) ? requestedView! : defaultView;

  const seenKeys = new Set<string>();
  const allItems = [...run.items, ...extraItems].filter((item) => {
    if (seenKeys.has(item.key)) return false;
    seenKeys.add(item.key);
    return true;
  });
  const hasMore = run.status === "ok" && allItems.length < (run.total ?? run.item_count);

  const schema = useQuery({
    queryKey: ["schema", run.model],
    queryFn: () => fetchModelSchema(run.model!),
    enabled: run.model !== null,
    staleTime: Infinity,
    retry: false,
  });
  const docs = Object.fromEntries(
    Object.entries(schema.data?.properties ?? {})
      .filter(([, node]) => node.description !== undefined)
      .map(([name, node]) => [name, node.description!]),
  );

  const idsArg = Array.isArray(run.args.ids)
    ? run.args.ids.filter((entry): entry is string => typeof entry === "string")
    : null;
  const missingIds =
    idsArg === null
      ? []
      : idsArg.filter(
          (id) =>
            !allItems.some(
              (item) =>
                item.key === id ||
                item.key.endsWith(id) ||
                (typeof item.data === "object" &&
                  item.data !== null &&
                  !Array.isArray(item.data) &&
                  String((item.data as Record<string, unknown>).id ?? "").endsWith(id)),
            ),
        );

  if (run.status === "error") {
    return <ErrorResult run={run} clientTitle={clientTitle} docsUrl={docsUrl} />;
  }

  async function loadMore() {
    setLoadingMore(true);
    setLoadError(false);
    try {
      const page = await fetchItems(run.id, allItems.length);
      setExtraItems((previous) => [...previous, ...page.items]);
    } catch {
      setLoadError(true);
    } finally {
      setLoadingMore(false);
    }
  }

  const jsonValue =
    run.shape === "count" || run.shape === "scalar"
      ? run.scalar
      : run.shape === "map"
        ? Object.fromEntries(allItems.map((item) => [item.key, item.data]))
        : run.shape === "one"
          ? (allItems[0]?.data ?? null)
          : allItems.map((item) => item.data);

  /** The paging bar lives under the tabs, so every view can load more. */
  const pagingBar = hasMore ? (
    <div className="flex items-center gap-2">
      <span className="text-micro text-muted tabular-nums">
        {formatNumber(allItems.length)} of {formatNumber(run.total ?? run.item_count)} loaded
      </span>
      <Button variant="secondary" size="sm" onClick={() => void loadMore()} disabled={loadingMore}>
        Load more
      </Button>
      {loadingMore && <Skeleton className="h-6 w-24" />}
      {loadError && (
        <span role="alert" className="text-label text-conflict">
          The next items could not be loaded.
        </span>
      )}
    </div>
  ) : null;

  const cacheNote = cacheSentence(run.cache.mode, run.cache.hits, run.cache.misses);

  return (
    <div className="flex min-w-0 flex-col gap-3" aria-label="Result">
      <ProvenanceLine
        source={run.client}
        docsUrl={docsUrl}
        call={callSummary(run.resource, run.method, run.args)}
        fetchedAt={run.started_at}
        cacheNote={cacheNote ?? undefined}
        http={run.http}
      />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-label text-muted">
          {formatNumber(run.item_count)} {run.item_count === 1 ? "item" : "items"}
          {run.total !== null && run.total !== undefined && (
            <span> of {formatNumber(run.total)} matching</span>
          )}
          {idsArg !== null && (
            <span>
              {" · "}
              {idsArg.length - missingIds.length} of {idsArg.length} ids found
            </span>
          )}
        </p>
        {missingIds.length > 0 && (
          <Disclosure summary={`${missingIds.length} id${missingIds.length === 1 ? "" : "s"} not found`}>
            <ul className="flex flex-wrap gap-x-3 gap-y-0.5">
              {missingIds.map((id) => (
                <li key={id} className="font-mono text-label text-minor">
                  {id}
                </li>
              ))}
            </ul>
          </Disclosure>
        )}
        <div className="flex items-center gap-2">
          {run.model !== null && (
            <Button variant="ghost" size="sm" onClick={() => setInspector({ kind: "fields" })}>
              <BookOpen size={13} aria-hidden />
              Fields
            </Button>
          )}
          <DownloadMenu runId={run.id} />
        </div>
      </div>

      {listShape ? (
        <TabGroup>
          <Tabs
            label="Result views"
            param="view"
            value={view}
            onChange={() => {
              // The URL is the source of truth; Tabs writes the param.
            }}
            tabs={[
              { id: "records", label: "Records", count: run.item_count },
              { id: "table", label: "Table" },
              { id: "json", label: "JSON" },
              { id: "response", label: "Response", count: run.http.length },
            ]}
          />
          <TabPanel id="records" active={view === "records"}>
            {view === "records" && (
              <VirtualRows
                items={allItems}
                estimateSize={230}
                className="h-[calc(100dvh-20rem)] min-h-64"
                renderItem={(item) => (
                  <div className="pb-2">
                    <RecordCard
                      item={item}
                      docs={docs}
                      onShowJson={(target) =>
                        setInspector({ kind: "json", title: target.key, value: target.data })
                      }
                    />
                  </div>
                )}
              />
            )}
          </TabPanel>
          <TabPanel id="table" active={view === "table"}>
            {view === "table" && (
              <ResultTable items={allItems} storageKey={run.model ?? `${run.client}.${run.resource}.${run.method}`} />
            )}
          </TabPanel>
          <TabPanel id="json" active={view === "json"}>
            {view === "json" && <JsonView value={jsonValue} initialDepth={2} />}
          </TabPanel>
          <TabPanel id="response" active={view === "response"}>
            {view === "response" && <ResponseView exchanges={run.http} />}
          </TabPanel>
          {pagingBar}
        </TabGroup>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="rounded-[var(--radius-base)] border border-border bg-surface px-3 py-4">
            <p className="text-title font-semibold break-all">{formatScalar(run.scalar)}</p>
          </div>
          <TabGroup>
            <Tabs
              label="Result views"
              param="view"
              value={view}
              onChange={() => {}}
              tabs={[
                { id: "json", label: "JSON" },
                { id: "response", label: "Response", count: run.http.length },
              ]}
            />
            <TabPanel id="json" active={view === "json"}>
              {view === "json" && <JsonView value={run.scalar} initialDepth={2} />}
            </TabPanel>
            <TabPanel id="response" active={view === "response"}>
              {view === "response" && <ResponseView exchanges={run.http} />}
            </TabPanel>
            {pagingBar}
          </TabGroup>
        </div>
      )}

      <InspectorPanel
        open={inspector !== null}
        onClose={() => setInspector(null)}
        title={inspector?.kind === "fields" ? "Fields" : (inspector?.kind === "json" ? `Record ${inspector.title}` : "")}
      >
        {inspector?.kind === "fields" && run.model !== null && (
          schema.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : schema.isError ? (
            <p role="alert" className="text-label text-muted">
              The schema for {run.model} could not be loaded.
            </p>
          ) : (
            <ModelFields model={run.model} schema={schema.data ?? {}} />
          )
        )}
        {inspector?.kind === "json" && <JsonView value={inspector.value} initialDepth={2} />}
      </InspectorPanel>
    </div>
  );
}

function viewAllowed(view: string | null, listShape: boolean): view is string {
  if (view === null) return false;
  const allowed = listShape ? ["records", "table", "json", "response"] : ["json", "response"];
  return allowed.includes(view);
}

function cacheSentence(mode: "fresh" | "cached" | "partial", hits: number, misses: number): string | null {
  if (mode === "cached") return "all from the store";
  if (mode === "partial") return `${hits} stored, ${misses} fetched`;
  return "fresh from the source";
}

function formatScalar(value: unknown): string {
  if (typeof value === "number") return formatNumber(value);
  if (value === null || value === undefined) return "null";
  return String(value);
}

/** A run that finished with an error: type, message, URL, and the requests. */
function ErrorResult({ run, clientTitle, docsUrl }: Omit<ResultViewProps, "run"> & { run: RunResult }) {
  const error = run.error;
  if (error === null || error === undefined) {
    return (
      <div role="alert" className="flex items-center gap-2 rounded-[var(--radius-base)] border border-border bg-surface px-4 py-3">
        <AlertTriangle size={15} className="text-conflict" aria-hidden />
        <span className="text-label font-medium text-conflict">The run failed</span>
      </div>
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-3" aria-label="Result">
      <ProvenanceLine
        source={run.client}
        docsUrl={docsUrl}
        call={callSummary(run.resource, run.method, run.args)}
        fetchedAt={run.started_at}
        http={run.http}
      />
      <div role="alert" className="flex flex-col items-start gap-2 rounded-[var(--radius-base)] border border-border bg-surface px-4 py-3">
        <div className="flex items-center gap-2 text-label font-medium text-conflict">
          <AlertTriangle size={15} aria-hidden />
          {error.type}
        </div>
        <p className="text-label text-muted">{error.message}</p>
        {(error.status_code !== null || error.url !== null) && (
          <p className="font-mono text-micro text-muted">
            {error.status_code !== null && `HTTP ${error.status_code}`}
            {error.status_code !== null && error.url !== null && " · "}
            {error.url !== null && error.url}
          </p>
        )}
        {run.http.length > 0 && (
          <Disclosure summary={`${run.http.length} HTTP request${run.http.length === 1 ? "" : "s"}`}>
            <ul className="ml-4 flex flex-col gap-0.5">
              {run.http.map((exchange) => (
                <li key={exchange.id} className="flex flex-wrap items-center gap-x-2 font-mono text-label">
                  <span className="text-muted">{exchange.method}</span>
                  <span className="break-all">{exchange.url}</span>
                  <span className={exchange.status >= 400 ? "text-conflict" : "text-agree"}>{exchange.status}</span>
                </li>
              ))}
            </ul>
          </Disclosure>
        )}
      </div>
      <p className="text-label text-muted">
        {clientTitle} returned no data for this call. Adjust the form and run it again.
      </p>
    </div>
  );
}
