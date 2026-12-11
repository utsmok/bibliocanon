import { useMemo } from "react";
import { Download } from "lucide-react";
import type { CanonRunDetail } from "../../../api/types";
import { coverageCell, coverageGapsCsv } from "../../../lib/canon";
import { humanize } from "../../../lib/format";
import { sourceInfo } from "../../../lib/sources";
import { EmptyState } from "../../../components/EmptyState";

interface CoverageTabProps {
  run: CanonRunDetail;
}

/**
 * Matrix of fields by source: the share of each source's records that
 * carry the field, and a "Download gaps" button for the CSV of entities
 * without a value.
 */
export function CoverageTab({ run }: CoverageTabProps) {
  const rows = useMemo(() => {
    const order = new Map(run.sources.map((source, index) => [source, index]));
    return [...run.coverage].sort(
      (left, right) =>
        (order.get(left.field) ?? 0) - (order.get(right.field) ?? 0) ||
        humanize(left.field).localeCompare(humanize(right.field)),
    );
  }, [run.coverage, run.sources]);

  function downloadGaps() {
    const csv = coverageGapsCsv(run.coverage, run.sources);
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `run-${run.id}-coverage-gaps.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  if (run.coverage.length === 0) {
    return <EmptyState message="No coverage data: the run has no compared fields." />;
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-label text-muted">Share of each source's records that carry the field.</p>
        <button
          type="button"
          onClick={downloadGaps}
          className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-label font-medium hover:bg-surface-muted"
        >
          <Download size={14} aria-hidden />
          Download gaps
        </button>
      </div>
      <div role="table" aria-label="Field coverage per source" className="overflow-x-auto rounded-[var(--radius-base)] border border-border bg-surface">
        <div role="row" className="flex min-w-fit border-b border-border bg-surface">
          <div role="columnheader" className="sticky left-0 z-10 min-w-52 flex-1 bg-surface px-2 py-1.5 text-label font-medium text-muted">
            Field
          </div>
          {run.sources.map((source) => {
            const info = sourceInfo(source);
            return (
              <div key={source} role="columnheader" data-source={source} className="w-32 shrink-0 px-2 py-1.5 text-label">
                <span
                  aria-hidden
                  className="mb-0.5 block h-0.5 w-8 rounded-[1px]"
                  style={{ background: info.hue }}
                />
                {info.title}
              </div>
            );
          })}
        </div>
        {rows.map((row) => (
          <div key={row.field} role="row" className="flex min-w-fit items-center border-b border-border last:border-b-0">
            <div role="cell" className="sticky left-0 z-10 min-w-52 flex-1 truncate bg-surface px-2 py-1.5 text-label" title={row.field}>
              {humanize(row.field)}
            </div>
            {run.sources.map((source) => {
              const cell = coverageCell(row, source);
              const share = cell.of > 0 ? cell.have / cell.of : 0;
              return (
                <div key={source} role="cell" data-source={source} className="w-32 shrink-0 px-2 py-1.5 text-label tabular-nums">
                  {cell.of === 0 ? (
                    <span className="text-muted" title={`${sourceInfo(source).title} never has this field`}>
                      <span aria-hidden> </span>
                      <span aria-hidden className="text-muted">·</span>
                      <span className="sr-only">never present</span>
                    </span>
                  ) : (
                    <>
                      <span className="block text-nowrap">
                        {cell.have} of {cell.of}
                      </span>
                      <span
                        role="img"
                        aria-label={`${Math.round(share * 100)} percent`}
                        className="mt-0.5 block h-1 w-20 overflow-hidden rounded-[1px] bg-surface-muted"
                      >
                        <span aria-hidden className="block h-full bg-[color:var(--color-agree)]" style={{ width: `${share * 100}%` }} />
                      </span>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
