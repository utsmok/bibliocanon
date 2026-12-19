import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { RotateCw } from "lucide-react";
import {
  useCanonResolve,
  useCanonRun,
  useJobEvents,
} from "../../api/hooks";
import { errorMessage } from "../../api/client";
import type { AskView, CanonKind, CanonRunDetail, JobEvent } from "../../api/types";
import { ErrorState } from "../../components/ErrorState";
import { Button } from "../../components/Button";
import { SourceRail } from "../../components/SourceRail";
import { Skeleton } from "../../components/Skeleton";
import { TabGroup, TabPanel, Tabs } from "../../components/Tabs";
import { formatDuration } from "../../lib/format";
import { groupAsksByRound, stripOrderOfRun } from "../../lib/canon";
import { DiscrepancyMenu } from "./components/DiscrepancyMenu";
import { CanonDownloadMenu } from "./components/CanonDownloadMenu";
import { PolicyTab } from "./components/PolicyTab";
import { AgreementTab } from "./components/AgreementTab";
import { CoverageTab } from "./components/CoverageTab";
import { DiscrepanciesTab } from "./components/DiscrepanciesTab";
import { EntitiesTab } from "./components/EntitiesTab";
import { RunTraceTab } from "./components/RunTraceTab";
import { KeyboardHelp } from "./components/KeyboardHelp";
import { useRecordInspector } from "./components/useRecordInspector";

const RESOLVED_SCHEMES = new Set(["doi", "orcid", "ror", "issn", "openalex", "pmid", "pmcid", "arxiv"]);

/** One canon run: live progress while it runs, then the entity list and its tabs. */
export default function CanonRun() {
  const { id } = useParams();
  const runId = id ?? "";
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const run = useCanonRun(runId);
  const inspector = useRecordInspector();

  // The job id travels in navigation state right after the run was posted;
  // the run detail also carries `active_job_id` so a reload or a later
  // visit reconnects to the same SSE stream. The stream replays every
  // event so far, so both paths give the full live picture.
  const stateJobId = (location.state as { jobId?: string } | null)?.jobId ?? null;
  const activeJobId = (run.data as { active_job_id?: string | null } | undefined)?.active_job_id ?? null;
  const liveJobId = stateJobId ?? (run.data?.status === "running" ? activeJobId : null);
  const events = useJobEvents(liveJobId);
  const [justFinished, setJustFinished] = useState(false);
  const previousStatus = useRef<string | null>(null);

  const status = run.data?.status;
  useEffect(() => {
    if (status === "running") {
      const timer = setInterval(
        () => void queryClient.invalidateQueries({ queryKey: ["canon", "runs", String(runId)] }),
        2000,
      );
      return () => clearInterval(timer);
    }
    if (previousStatus.current === "running" && status === "done") setJustFinished(true);
    previousStatus.current = status ?? null;
  }, [status, runId, queryClient]);

  // A finished single-entity resolve is that entity's page.
  useEffect(() => {
    if (run.data?.status === "done" && run.data.mode === "resolve" && run.data.entity_count === 1) {
      void navigate(`/canon/runs/${runId}/0`, { replace: true, state: { justFinished: true } });
    }
  }, [run.data, runId, navigate]);

  // Keys 1 to 5 switch the tabs; ignored while typing in a control and
  // whenever a modifier key is held, so Cmd/Ctrl+1..6 still switch browser tabs.
  useEffect(() => {
    const ids = ["entities", "discrepancies", "agreement", "coverage", "policy", "trace"];
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target !== null && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const number = Number(event.key);
      if (number >= 1 && number <= ids.length) {
        const params = new URLSearchParams(window.location.search);
        params.set("tab", ids[number - 1]!);
        navigate({ search: params.toString() }, { replace: true });
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [navigate]);

  if (run.isError) {
    return <ErrorState problem="This run could not be loaded" error={run.error} onRetry={() => void run.refetch()} />;
  }
  if (run.data === undefined) {
    return (
      <div className="flex flex-col gap-3">
        <Skeleton className="h-7 w-96" />
        <Skeleton className="h-4 w-72" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  const runData = run.data;
  const order = stripOrderOfRun(runData);
  const running = runData.status === "running";
  const activeTab = tabFromUrl(location.search);
  const liveAsks = events.events.flatMap((event) => (event.type === "ask" ? [event.ask] : []));
  const progress = [...events.events].reverse().find((event) => event.type === "progress");
  const progressLine = buildProgressLine(liveAsks, progress, order, events.status);

  const duration =
    runData.finished_at === null
      ? null
      : formatDuration(Date.parse(runData.finished_at) - Date.parse(runData.started_at));

  const tabs = [
    { id: "entities", label: "Entities", count: runData.entity_count },
    { id: "discrepancies", label: "Discrepancies", count: runData.conflict_count },
    { id: "agreement", label: "Agreement" },
    { id: "coverage", label: "Coverage" },
    { id: "policy", label: "Policy" },
    { id: "trace", label: "Trace" },
  ];

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-[family-name:var(--font-display)] text-page font-bold tracking-[-0.025em]">
            {runData.label}
          </h1>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-label text-muted">
            <span>{runData.kind}</span>
            <span aria-hidden>·</span>
            <span>{runData.mode}</span>
            <span aria-hidden>·</span>
            <span>
              {runData.entity_count} entit{runData.entity_count === 1 ? "y" : "ies"}
            </span>
            <span aria-hidden>·</span>
            <span>started {relative(runData.started_at)}</span>
            {duration !== null && (
              <>
                <span aria-hidden>·</span>
                <span>{duration}</span>
              </>
            )}
          </p>
        </div>
        {!running && (
          <div className="flex items-center gap-2">
            <CanonDownloadMenu runId={runData.id} kind={runData.kind} />
            <DiscrepancyMenu runId={runData.id} includeMinor />
            <ResolveAgain run={runData} />
          </div>
        )}
      </header>

      {runData.status === "error" && runData.error !== null && (
        <ErrorState problem="This run failed" error={new Error(runData.error)} />
      )}

      <SourceRail
        label="Sources of this run"
        animate={justFinished}
        sources={order.map((source) => ({
          source,
          count: runData.entities.filter((entity) => entity.sources.includes(source)).length,
        }))}
      />

      {running ? (
        <RunTraceTab
          runId={runId}
          entityCount={runData.entity_count}
          mode={runData.mode}
          onOpenRecord={inspector.openRecord}
          liveAsks={liveAsks}
          progressLine={progressLine}
        />
      ) : (
        <TabGroup>
          <Tabs label="Run views" param="tab" value={activeTab} onChange={() => undefined} tabs={tabs} />
          {activeTab === "entities" && (
            <TabPanel id="entities" active>
              <EntitiesTab runId={runId} entities={runData.entities} runSources={order} animate={justFinished} />
            </TabPanel>
          )}
          {activeTab === "discrepancies" && (
            <TabPanel id="discrepancies" active>
              <DiscrepanciesTab run={runData} />
            </TabPanel>
          )}
          {activeTab === "agreement" && (
            <TabPanel id="agreement" active>
              <AgreementTab run={runData} />
            </TabPanel>
          )}
          {activeTab === "coverage" && (
            <TabPanel id="coverage" active>
              <CoverageTab run={runData} />
            </TabPanel>
          )}
          {activeTab === "policy" && (
            <TabPanel id="policy" active>
              <PolicyTab run={runData} />
            </TabPanel>
          )}
          {activeTab === "trace" && (
            <TabPanel id="trace" active>
              <RunTraceTab runId={runId} entityCount={runData.entity_count} mode={runData.mode} onOpenRecord={inspector.openRecord} />
            </TabPanel>
          )}
        </TabGroup>
      )}
      {inspector.panel}
      {!running && (
        <footer className="mt-6 flex justify-end border-t border-border pt-3">
          <KeyboardHelp />
        </footer>
      )}
    </div>
  );
}

function tabFromUrl(search: string): string {
  const tab = new URLSearchParams(search).get("tab");
  const known = ["entities", "discrepancies", "agreement", "coverage", "policy", "trace"];
  return tab !== null && known.includes(tab) ? tab : "entities";
}

/** Relative time with a stable render; the label keeps the page calm. */
function relative(iso: string): string {
  return `${new Date(iso).toLocaleDateString("en-GB")} ${new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}

function buildProgressLine(
  asks: AskView[],
  progress: JobEvent | undefined,
  sources: string[],
  status: string,
): string | undefined {
  if (status === "done") return undefined;
  if (asks.length > 0) {
    const rounds = groupAsksByRound(asks);
    const last = rounds[rounds.length - 1];
    if (last !== undefined) {
      const answered = new Set(last.asks.filter((ask) => ask.failures.length === 0).map((ask) => ask.source));
      return `Round ${last.round}: ${answered.size} of ${sources.length || answered.size} sources answered`;
    }
  }
  if (progress !== undefined && progress.type === "progress") {
    return `${progress.progress.phase}: ${progress.progress.done} of ${progress.progress.total}`;
  }
  return "Asking the sources…";
}

function ResolveAgain({ run }: { run: CanonRunDetail }) {
  const resolve = useCanonResolve();
  const navigate = useNavigate();

  const ids = useMemo(
    () =>
      run.entities
        .map((entity) => entity.query)
        .filter((query): query is string => query !== null)
        .map((query) => {
          const colon = query.indexOf(":");
          const scheme = colon === -1 ? "" : query.slice(0, colon);
          return RESOLVED_SCHEMES.has(scheme) ? query.slice(colon + 1) : query;
        }),
    [run.entities],
  );

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      {resolve.isError && (
        <span role="alert" className="text-micro text-conflict">
          {errorMessage(resolve.error)}
        </span>
      )}
      <Button
        variant="secondary"
        disabled={resolve.isPending || ids.length === 0}
        onClick={() =>
          resolve.mutate(
            { kind: run.kind as CanonKind, ids, refresh: true },
            {
              onSuccess: (started) => {
                void navigate(`/canon/runs/${started.canon_run_id}`, { state: { jobId: started.job_id } });
              },
            },
          )
        }
      >
        <RotateCw size={13} aria-hidden />
        Resolve again
      </Button>
    </span>
  );
}
