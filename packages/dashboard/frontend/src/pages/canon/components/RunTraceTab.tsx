import { useMemo } from "react";
import { useQueries } from "@tanstack/react-query";
import type { AskView } from "../../../api/types";
import { api } from "../../../api/client";
import type { EntityView } from "../../../api/types";
import { TraceWaterfall } from "../../../components/TraceWaterfall";
import { Skeleton } from "../../../components/Skeleton";
import type { OpenRecordSetter } from "./useRecordInspector";

interface RunTraceTabProps {
  runId: number | string;
  entityCount: number;
  onOpenRecord: OpenRecordSetter;
  /** Live asks from the job's SSE stream while the run is still going. */
  liveAsks?: AskView[];
  progressLine?: string;
}

/**
 * The run-level waterfall: the asks of every entity of the run, grouped by
 * round. While the job streams, the live asks render instead.
 */
export function RunTraceTab({ runId, entityCount, onOpenRecord, liveAsks, progressLine }: RunTraceTabProps) {
  const capped = Math.min(entityCount, 100);
  const views = useQueries({
    queries: Array.from({ length: capped }, (_, index) => ({
      queryKey: ["canon", "runs", String(runId), "entity", index],
      queryFn: () => api<EntityView>(`/api/canon/runs/${runId}/entities/${index}`),
      enabled: liveAsks === undefined,
    })),
  });
  const asks = useMemo(() => {
    if (liveAsks !== undefined) return liveAsks;
    return views.flatMap((view) => view.data?.asks ?? []);
  }, [liveAsks, views]);

  if (liveAsks === undefined && views.some((view) => view.isPending)) {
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
    liveAsks === undefined && entityCount > 100
      ? "Showing the asks of the first 100 entities of the run."
      : undefined;

  return (
    <div className="flex flex-col gap-2">
      {note !== undefined && <p className="text-label text-muted">{note}</p>}
      <TraceWaterfall asks={asks} progressLine={progressLine} onOpenRecord={(source, recordId) => onOpenRecord({ source, kind: viewKind(views), recordId })} />
    </div>
  );
}

/** The entity kind of the first loaded view; every entity of a run shares it. */
function viewKind(views: { data?: EntityView }[]): string {
  for (const view of views) {
    if (view.data !== undefined) return view.data.kind;
  }
  return "work";
}
