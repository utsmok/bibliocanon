import { useEffect } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { ChevronLeft, ChevronRight, CircleAlert } from "lucide-react";
import { useCanonEntity, useCanonRun, useCreatePin, useDeletePin } from "../../api/hooks";
import { errorMessage } from "../../api/client";
import { ErrorState } from "../../components/ErrorState";
import { Skeleton } from "../../components/Skeleton";
import { SourceRail } from "../../components/SourceRail";
import { TabGroup, TabPanel, Tabs } from "../../components/Tabs";
import { CopyButton } from "../../components/CopyButton";
import { IdentifierLink } from "../../components/IdentifierLink";
import { TraceWaterfall } from "../../components/TraceWaterfall";
import { JsonView } from "../../components/JsonView";
import type { CanonKind } from "../../api/types";
import { entityWarnings, stripOrderOfEntity } from "../../lib/canon";
import { CanonDownloadMenu } from "./components/CanonDownloadMenu";
import { FieldsTab } from "./components/FieldsTab";
import { OverviewTab } from "./overview/OverviewTab";
import { IdentityTab } from "./components/IdentityTab";
import { SourcesTab } from "./components/SourcesTab";
import { KeyboardHelp } from "./components/KeyboardHelp";
import { useRecordInspector } from "./components/useRecordInspector";

const TAB_IDS = ["overview", "fields", "sources", "identity", "trace", "json"] as const;

/** One canonical entity: overview, fields, sources, identity, trace, and JSON. */
export default function CanonEntity() {
  const { id, index } = useParams();
  const runId = id ?? "";
  const entityIndex = Number(index ?? 0);
  const location = useLocation();
  const navigate = useNavigate();
  const run = useCanonRun(runId);
  const entity = useCanonEntity(runId, entityIndex);
  const createPin = useCreatePin();
  const deletePin = useDeletePin();
  const inspector = useRecordInspector();
  const searchParams = new URLSearchParams(location.search);

  const justFinished = (location.state as { justFinished?: boolean } | null)?.justFinished === true;

  // The tab comes from the URL so it survives a reload, a share, and
  // Back/Forward navigation; a `field` or `filter` deep link implies Fields.
  const tabParam = searchParams.get("tab");
  const tab = (TAB_IDS as readonly string[]).includes(tabParam ?? "")
    ? tabParam!
    : searchParams.has("field") || searchParams.has("filter")
      ? "fields"
      : "overview";

  // Tab and open field stay in the URL so they survive a reload or share.
  // The field and filter parameters only make sense on the Fields tab, so
  // they are dropped when the user leaves it.
  function switchTab(next: string) {
    const params = new URLSearchParams(location.search);
    params.set("tab", next);
    if (next !== "fields") {
      params.delete("field");
      params.delete("filter");
    }
    navigate({ search: params.toString() }, { replace: true });
  }

  // The overview's conflict banner opens the Fields tab with the conflicts filter.
  function reviewConflicts() {
    const params = new URLSearchParams(location.search);
    params.set("tab", "fields");
    params.set("filter", "conflicts");
    navigate({ search: params.toString() }, { replace: true });
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target !== null && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const count = TAB_IDS.length;
      const number = Number(event.key);
      if (number >= 1 && number <= count) {
        switchTab(TAB_IDS[number - 1]!);
        return;
      }
      if (run.data === undefined || run.data.entity_count <= 1) return;
      if (event.key === "[") {
        navigate(`/canon/runs/${runId}/${Math.max(0, entityIndex - 1)}`);
      }
      if (event.key === "]") {
        navigate(`/canon/runs/${runId}/${Math.min(run.data.entity_count - 1, entityIndex + 1)}`);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [run.data, runId, entityIndex, navigate, location.search]);

  if (entity.isError) {
    return <ErrorState problem="This entity could not be loaded" error={entity.error} onRetry={() => void entity.refetch()} />;
  }
  if (entity.data === undefined) {
    return (
      <div className="flex flex-col gap-3">
        <Skeleton className="h-7 w-96" />
        <Skeleton className="h-4 w-72" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  const view = entity.data;
  const order = stripOrderOfEntity(view);
  const warnings = entityWarnings(view);
  const entities = run.data?.entities ?? [];

  // A source with a merged=false cardinality warning keeps its unused
  // records out of the comparisons: one record button plus a count.
  const recordLimits = new Map(
    (view.warnings ?? []).filter((warning) => !warning.merged).map((warning) => [warning.source, warning.count]),
  );

  function pinField(field: string, source: string) {
    createPin.mutate({ kind: view.kind as CanonKind, canonical_id: view.canonical_id, field, source });
  }

  function unpinField(_field: string, pinId: number) {
    deletePin.mutate(pinId);
  }

  function openEntityRecord(source: string, kind: string, recordId: string) {
    const recordIds = view.sources.find((entry) => entry.source === source)?.record_ids;
    inspector.openRecord({ source, kind, recordId, recordIds });
  }

  return (
    <div className="flex flex-col gap-4">
      <nav aria-label="Breadcrumb" className="text-label text-muted">
        <Link to={`/canon/runs/${runId}`} className="text-accent-text hover:underline">
          {run.data?.label ?? "Run"}
        </Link>
        <span aria-hidden> › </span>
        <span className="text-text">{view.label}</span>
      </nav>

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="break-words font-[family-name:var(--font-display)] text-page font-bold tracking-[-0.025em]">{view.label}</h1>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-label text-muted">
            <span>{view.kind}</span>
            <span aria-hidden>·</span>
            <span className="font-mono text-text">{view.canonical_id}</span>
            <CopyButton value={view.canonical_id} label="Copy canonical id" quiet />
          </p>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
            {view.identifiers.map((identifier, position) => (
              <IdentifierLink key={`${identifier.scheme}:${identifier.value}:${position}`} scheme={identifier.scheme ?? ""} value={identifier.value ?? ""} />
            ))}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {entities.length > 1 && (
            <div className="flex items-center gap-1">
              {entityIndex > 0 ? (
                <Link
                  to={`/canon/runs/${runId}/${entityIndex - 1}`}
                  aria-label="Previous entity"
                  className="flex h-8 w-8 items-center justify-center rounded-[var(--radius-base)] border border-border hover:bg-surface-muted"
                >
                  <ChevronLeft size={15} aria-hidden />
                </Link>
              ) : (
                <span className="flex h-8 w-8 items-center justify-center opacity-30">
                  <ChevronLeft size={15} aria-hidden />
                </span>
              )}
              <span className="text-label tabular-nums text-muted">
                {entityIndex + 1} of {entities.length}
              </span>
              {entityIndex < entities.length - 1 ? (
                <Link
                  to={`/canon/runs/${runId}/${entityIndex + 1}`}
                  aria-label="Next entity"
                  className="flex h-8 w-8 items-center justify-center rounded-[var(--radius-base)] border border-border hover:bg-surface-muted"
                >
                  <ChevronRight size={15} aria-hidden />
                </Link>
              ) : (
                <span className="flex h-8 w-8 items-center justify-center opacity-30">
                  <ChevronRight size={15} aria-hidden />
                </span>
              )}
            </div>
          )}
          <CanonDownloadMenu runId={runId} kind={view.kind} entityIndex={entityIndex} />
        </div>
      </header>

      {warnings.length > 0 && (
        <ul className="flex flex-col gap-1 rounded-[var(--radius-base)] border border-border px-3 py-2">
          {warnings.map((warning, position) => (
            <li key={position} className="flex items-start gap-2 text-label">
              <CircleAlert size={14} aria-hidden className="mt-0.5 shrink-0 text-conflict" />
              <span>
                {(() => {
                  const text = warning.text.replace(/\s*See (Identity|Trace)\.?\s*$/, "");
                  return text.endsWith(".") ? text : `${text}.`;
                })()}
                {warning.see !== null && (
                  <>
                    {" "}
                    <button type="button" className="text-accent-text hover:underline" onClick={() => switchTab(warning.see === "identity" ? "identity" : "trace")}>
                      See {warning.see === "identity" ? "Identity" : "Trace"}
                    </button>
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}

      <SourceRail
        label="Sources of this entity"
        animate={justFinished}
        onSelect={(source) => {
          const viewSource = view.sources.find((entry) => entry.source === source);
          const recordIds = viewSource?.record_ids ?? [];
          const recordId = recordIds[0];
          if (recordId !== undefined) inspector.openRecord({ source, kind: view.kind, recordId, recordIds });
        }}
        sources={view.sources.map((entry) => ({
          source: entry.source,
          count: entry.record_ids.length,
          countLabel: entry.record_ids.length === 1 ? "record" : "records",
          fetchedAt: entry.fetched_at,
          cached: entry.cached,
        }))}
      />

      <TabGroup>
        <Tabs
          label="Entity views"
          value={tab}
          onChange={switchTab}
          tabs={[
            { id: "overview", label: "Overview" },
            { id: "fields", label: "Fields", count: view.fields.length },
            { id: "sources", label: "Sources" },
            { id: "identity", label: "Identity" },
            { id: "trace", label: "Trace" },
            { id: "json", label: "JSON" },
          ]}
        />

        <TabPanel id="overview" active={tab === "overview"}>
          {tab === "overview" && (
            <OverviewTab view={view} onOpenRecord={(source, recordId, kind) => openEntityRecord(source, kind, recordId)} onReviewConflicts={reviewConflicts} />
          )}
        </TabPanel>
        <TabPanel id="fields" active={tab === "fields"}>
          {tab === "fields" && (
            <FieldsTab
              entity={view}
              order={order}
              animate={justFinished}
              openField={searchParams.get("field")}
              initialFilter={searchParams.get("filter") ?? undefined}
              onOpenRecord={(record) => openEntityRecord(record.source, record.kind, record.recordId)}
              onPin={pinField}
              onUnpin={unpinField}
              recordLimits={recordLimits}
            />
          )}
        </TabPanel>
        <TabPanel id="sources" active={tab === "sources"}>
          {tab === "sources" && (
            <SourcesTab
              entity={view}
              order={order}
              onOpenRecord={(source, recordId) => openEntityRecord(source, view.kind, recordId)}
            />
          )}
        </TabPanel>
        <TabPanel id="identity" active={tab === "identity"}>
          {tab === "identity" && <IdentityTab entity={view} onOpenRecord={(source, recordId) => openEntityRecord(source, view.kind, recordId)} />}
        </TabPanel>
        <TabPanel id="trace" active={tab === "trace"}>
          {tab === "trace" && (
            <div className="overflow-x-auto pb-1">
              <TraceWaterfall
                asks={view.asks}
                onOpenRecord={(source, recordId) => openEntityRecord(source, view.kind, recordId)}
              />
            </div>
          )}
        </TabPanel>
        <TabPanel id="json" active={tab === "json"}>
          {tab === "json" && (
            <div className="flex flex-col gap-2">
              <p className="flex items-center gap-2 text-label text-muted">
                <CopyButton value={JSON.stringify(view.entity, null, 2)} label="Copy JSON" />
                <Link to={`/canon/runs/${runId}?tab=discrepancies`} className="text-accent-text hover:underline">
                  This run's discrepancies
                </Link>
              </p>
              <JsonView value={view.entity} initialDepth={2} />
            </div>
          )}
        </TabPanel>
      </TabGroup>
      {inspector.panel}
      {(createPin.isError || deletePin.isError) && (
        <p role="alert" className="text-micro text-conflict">
          {errorMessage(createPin.error ?? deletePin.error)}
        </p>
      )}
      <footer className="mt-6 flex justify-end border-t border-border pt-3">
        <KeyboardHelp />
      </footer>
    </div>
  );
}