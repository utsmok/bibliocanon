import { useMemo, useState } from "react";
import { Link } from "react-router";
import { useCanonDiscrepancies } from "../../../api/hooks";
import type { CanonRunDetail } from "../../../api/types";
import {
  discrepancyFields,
  discrepancySources,
  filterDiscrepancies,
  groupDiscrepancies,
  type DiscrepancyLevel,
  type DiscrepancyRow,
} from "../../../lib/canon";
import { humanize } from "../../../lib/format";
import { sourceInfo } from "../../../lib/sources";
import { safeHttpUrl } from "../links";
import { Disclosure } from "../../../components/Disclosure";
import { ErrorState } from "../../../components/ErrorState";
import { FieldValue } from "../../../components/FieldValue";
import { SourceMark } from "../../../components/SourceMark";
import { Select } from "../../../components/Select";
import { EmptyState } from "../../../components/EmptyState";
import { DiscrepancyMenu } from "./DiscrepancyMenu";

interface DiscrepanciesTabProps {
  run: CanonRunDetail;
}

/**
 * The worklist: every field on which the run's sources disagree, grouped by
 * field, filterable by level, field, and dissenting source.
 */
export function DiscrepanciesTab({ run }: DiscrepanciesTabProps) {
  const [level, setLevel] = useState<DiscrepancyLevel>("conflicts");
  const [field, setField] = useState<string>("");
  const [source, setSource] = useState<string>("");
  const rows = useCanonDiscrepancies(run.id, true);

  const filtered = useMemo(() => {
    const all = rows.data ?? [];
    return filterDiscrepancies(all, { level, field: field === "" ? null : field, source: source === "" ? null : source });
  }, [rows.data, level, field, source]);

  const fields = useMemo(() => discrepancyFields(rows.data ?? []), [rows.data]);
  const sources = useMemo(() => discrepancySources(rows.data ?? []), [rows.data]);

  if (rows.isError) {
    return <ErrorState problem="The discrepancies could not be loaded" error={rows.error} onRetry={() => void rows.refetch()} />;
  }
  if (rows.isPending) {
    return <p className="text-label text-muted">Loading discrepancies…</p>;
  }

  const groups = groupDiscrepancies(filtered);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Discrepancy level"
          value={level}
          onChange={(id) => setLevel(id as DiscrepancyLevel)}
          options={[
            { id: "conflicts", label: "Conflicts" },
            { id: "conflicts_minor", label: "Conflicts and minor" },
          ]}
        />
        <Select aria-label="Field" value={field} onChange={(event) => setField(event.target.value)} className="w-44">
          <option value="">All fields</option>
          {fields.map((name) => (
            <option key={name} value={name}>
              {humanize(name)}
            </option>
          ))}
        </Select>
        <Select aria-label="Dissenting source" value={source} onChange={(event) => setSource(event.target.value)} className="w-48">
          <option value="">Any source</option>
          {sources.map((name) => (
            <option key={name} value={name}>
              disagrees: {sourceInfo(name).title}
            </option>
          ))}
        </Select>
        <span className="text-label text-muted">
          {filtered.length} of {rows.data?.length ?? 0}
        </span>
        <span className="ml-auto">
          <DiscrepancyMenu runId={run.id} includeMinor={level === "conflicts_minor"} />
        </span>
      </div>

      {groups.length === 0 ? (
        <EmptyState
          message={
            (rows.data?.length ?? 0) === 0
              ? "No disagreements: on every compared field, the sources agree."
              : "No disagreement matches these filters."
          }
        />
      ) : (
        groups.map((group) => (
          <Disclosure
            key={group.field}
            defaultOpen
            summary={
              <span>
                {humanize(group.field)}
                <span className="ml-2 text-muted">
                  {group.rows.length} entit{group.rows.length === 1 ? "y" : "ies"}
                </span>
              </span>
            }
          >
            <div className="flex flex-col">
              {group.rows.map((row) => (
                <DiscrepancyRowView key={`${row.index}:${row.field}`} run={run} row={row} />
              ))}
            </div>
          </Disclosure>
        ))
      )}
    </div>
  );
}

function DiscrepancyRowView({ run, row }: { run: CanonRunDetail; row: DiscrepancyRow }) {
  const chosen = row.chosen.length > 0 ? row.chosen : [];
  return (
    <div className="overflow-x-auto py-2">
      <div className="grid min-w-[36rem] grid-cols-[minmax(14rem,1fr)_minmax(12rem,20rem)_1fr] items-start gap-x-3 gap-y-1 border-b border-border text-label">
        <Link
          to={`/canon/runs/${run.id}/${row.index}?tab=fields&field=${encodeURIComponent(row.field)}`}
          className="font-medium text-accent-text hover:underline"
        >
          {row.label}
        </Link>
        <span className="flex min-w-0 flex-wrap items-center gap-1.5">
          <span className="inline-flex gap-0.5">
            {chosen.map((source) => (
              <SourceMark key={source} source={source} state="chosen" />
            ))}
          </span>
          <FieldValue value={row.chosen_value} name={row.field} />
        </span>
        <span className="flex flex-col gap-1">
          {row.dissent.map((dissentSource) => {
            const fix = row.fix_at[dissentSource];
            const fixUrl = fix?.url !== undefined && fix.url !== null ? safeHttpUrl(fix.url) : null;
            return (
              <span key={dissentSource} className="flex flex-wrap items-center gap-1.5" data-source={dissentSource}>
                <SourceMark source={dissentSource} state={row.level === "minor" ? "minor" : "conflict"} />
                <span className={`min-w-0 ${row.level === "minor" ? "text-minor" : "text-conflict"}`}>
                  <FieldValue value={row.values[dissentSource]} name={row.field} />
                </span>
                {fixUrl !== null && (
                  <a href={fixUrl} target="_blank" rel="noreferrer" className="text-accent-text hover:underline">
                    Report at {fix?.who}
                  </a>
                )}
                {fix !== undefined && fixUrl === null && (
                  <span className="text-micro text-muted">Report at {fix.who}</span>
                )}
              </span>
            );
          })}
        </span>
      </div>
    </div>
  );
}

/** Two-option segmented control used for the level filter. */
function Segmented({
  options,
  value,
  onChange,
  label,
}: {
  options: { id: string; label: string }[];
  value: string;
  onChange: (id: string) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex overflow-hidden rounded-[var(--radius-base)] border border-border">
      {options.map((option) => {
        const selected = option.id === value;
        return (
          <label
            key={option.id}
            className={`cursor-pointer px-2.5 py-1 text-label font-medium select-none ${
              selected ? "bg-accent text-on-accent" : "bg-surface text-text hover:bg-surface-muted"
            } has-focus-visible:outline-2 has-focus-visible:-outline-offset-2 has-focus-visible:outline-accent`}
          >
            <input type="radio" name="discrepancy-level" className="sr-only" checked={selected} onChange={() => onChange(option.id)} />
            {option.label}
          </label>
        );
      })}
    </div>
  );
}
