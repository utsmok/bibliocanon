import { useMemo } from "react";
import type { EntityView } from "../../../api/types";
import { filterFields, markState } from "../../../lib/canon";
import { sourceInfo } from "../../../lib/sources";
import { EmptyState } from "../../../components/EmptyState";
import { FieldValue } from "../../../components/FieldValue";
import { RelativeTime } from "../../../components/RelativeTime";
import { SourceChip } from "../../../components/SourceMark";

interface SourcesTabProps {
  entity: EntityView;
  order: string[];
}

/**
 * The sources matrix: one row per field, one column per source with its
 * own value; the chosen cell carries a 2px orange left border. Scrolls
 * horizontally inside the panel, never the page.
 */
export function SourcesTab({ entity, order }: SourcesTabProps) {
  const rows = useMemo(() => filterFields(entity.fields, "all", "", true), [entity.fields]);

  if (rows.length === 0) {
    return <EmptyState message="No field was stored for this entity." />;
  }

  return (
    <div
      role="table"
      aria-label="Every source's value per field"
      className="overflow-x-auto rounded-[var(--radius-base)] border border-border bg-surface"
    >
      <div className="min-w-fit">
        <div role="row" className="flex min-w-fit border-b border-border">
          <div role="columnheader" className="sticky left-0 z-10 min-w-52 flex-1 bg-surface px-2 py-1.5 text-label font-medium text-muted">
            Field
          </div>
          {order.map((source) => {
            const view = entity.sources.find((entry) => entry.source === source);
            return (
              <div key={source} role="columnheader" data-source={source} className="w-56 shrink-0 border-l border-border px-2 py-1.5">
                <span
                  aria-hidden
                  className="mb-0.5 block h-0.5 w-full rounded-[1px]"
                  style={{ background: sourceInfo(source).hue }}
                />
                <SourceChip source={source} />
                <div className="mt-0.5 text-micro text-muted">
                  {view?.record_ids[0] ?? ""}
                  {view?.fetched_at != null && (
                    <>
                      {" · "}
                      <RelativeTime date={view.fetched_at} />
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        {rows.map((field) => (
          <div key={field.name} role="row" className="flex min-w-fit items-start border-b border-border last:border-b-0">
            <div role="cell" className="sticky left-0 z-10 min-w-52 flex-1 bg-surface px-2 py-1.5 text-label" title={field.name}>
              {field.label !== "" ? field.label : field.name}
            </div>
            {order.map((source) => {
              const state = markState(field, source);
              const hasValue = source in field.values;
              return (
                <div
                  key={source}
                  role="cell"
                  data-source={source}
                  className={`w-56 shrink-0 border-l border-border px-2 py-1.5 text-label ${
                    state === "chosen" ? "border-l-2 border-l-accent" : ""
                  } ${state === "minor" ? "text-minor" : state === "conflict" ? "text-conflict" : ""}`}
                >
                  {hasValue ? (
                    <FieldValue value={field.values[source]} name={field.name} compact />
                  ) : state === "silent" ? (
                    <span className="text-muted">None</span>
                  ) : null}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
