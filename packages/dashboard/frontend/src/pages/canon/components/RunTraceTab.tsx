import { useEffect, useState } from "react";
import type { AskView } from "../../../api/types";
import { api } from "../../../api/client";
import type { EntityView } from "../../../api/types";
import { TraceWaterfall } from "../../../components/TraceWaterfall";
import { ErrorState } from "../../../components/ErrorState";
import { EmptyState } from "../../../components/EmptyState";
import { Skeleton } from "../../../components/Skeleton";
import type { OpenRecordSetter } from "./useRecordInspector";

interface RunTraceTabProps {
  runId: number | string;
  entityCount: number;
  /** The run's mode: a harvest run records no per-entity asks. */
  mode?: string;
  onOpenRecord: OpenRecordSetter;
  /** Live asks from the job's SSE stream while the run is still going. */
  liveAsks?: AskView[];
  progressLine?: string;
}

const BATCH_SIZE = 8;

/**
 * The run-level waterfall: the asks of every entity of the run, grouped by
 * round. While the job streams, the live asks render instead. Otherwise the
 * entities load in batches of 8 so a 100-entity run opens with 8 parallel
 * requests, not 100, and the waterfall fills in as each batch arrives.
 */
export function RunTraceTab({ runId, entityCount, mode, onOpenRecord, liveAsks, progressLine }: RunTraceTabProps) {
  const capped = Math.min(entityCount, 100);
  const live = liveAsks !== undefined;
  const [loaded, setLoaded] = useState<EntityView[]>([]);
  const [state, setState] = useState<"loading" | "done" | "error">("loading");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (live) return;
    let cancelled = false;
    setLoaded([]);
    setState("loading");
    async function load() {
      try {
        for (let start = 0; start < capped; start += BATCH_SIZE) {
          const end = Math.min(start + BATCH_SIZE, capped);
          const batch = await Promise.all(
            Array.from({ length: end - start }, (_, index) =>
              api<EntityView>(`/api/canon/runs/${runId}/entities/${start + index}`),
            ),
          );
          if (cancelled) return;
          setLoaded((previous) => [...previous, ...batch]);
        }
        if (!cancelled) setState("done");
      } catch {
        if (!cancelled) setState("error");
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [live, runId, capped, attempt]);

  if (live) {
    return (
      <div className="flex flex-col gap-2">
        <div className="overflow-x-auto pb-1">
          <TraceWaterfall asks={liveAsks} progressLine={progressLine} onOpenRecord={(source, recordId) => onOpenRecord({ source, kind: loaded[0]?.kind ?? "work", recordId })} />
        </div>
      </div>
    );
  }

  if (mode === "harvest") {
    return (
      <EmptyState message="A harvest run fetches records from one repository instead of asking sources to resolve identifiers, so it records no per-entity asks." />
    );
  }

  if (state === "error") {
    return (
      <ErrorState
        problem="The entities of this run could not be loaded"
        error={new Error(`Loading the trace of run ${runId} failed.`)}
        onRetry={() => setAttempt((previous) => previous + 1)}
      />
    );
  }

  if (loaded.length === 0) {
    return (
      <div className="flex flex-col gap-2">
        <Skeleton className="h-4 w-80" />
        {Array.from({ length: Math.min(capped, 6) }, (_, index) => (
          <Skeleton key={index} className="h-6 w-full" />
        ))}
      </div>
    );
  }

  const note =
    entityCount > 100
      ? `Showing the asks of the first 100 entities of the run${state === "loading" ? "; the batches are still loading" : ""}.`
      : state === "loading"
        ? `Loaded ${loaded.length} of ${capped} entities…`
        : undefined;

  return (
    <div className="flex flex-col gap-2">
      {note !== undefined && <p className="text-label text-muted">{note}</p>}
      <div className="overflow-x-auto pb-1">
        <TraceWaterfall asks={loaded.flatMap((view) => view.asks)} onOpenRecord={(source, recordId) => onOpenRecord({ source, kind: loaded[0]?.kind ?? "work", recordId })} />
      </div>
      {state === "loading" && <Skeleton className="h-6 w-full" />}
    </div>
  );
}
