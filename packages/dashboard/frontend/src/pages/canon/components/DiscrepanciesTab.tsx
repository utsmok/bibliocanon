import { useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import {
  useCanonDiscrepancies,
  useCreateDismissal,
  useDeleteDismissal,
  useDismissals,
} from "../../../api/hooks";
import { errorMessage } from "../../../api/client";
import type { CanonKind, CanonRunDetail, DiscrepancyRow, DismissReason } from "../../../api/types";
import {
  discrepancyFields,
  discrepancySources,
  filterDiscrepancies,
  groupDiscrepancies,
  type DiscrepancyLevel,
} from "../../../lib/canon";
import { DISMISS_REASON_LABELS, disagreementSources } from "../../../lib/curation";
import { humanize } from "../../../lib/format";
import { sourceInfo } from "../../../lib/sources";
import { safeHttpUrl } from "../links";
import { Button } from "../../../components/Button";
import { Disclosure } from "../../../components/Disclosure";
import { ErrorState } from "../../../components/ErrorState";
import { FieldValue } from "../../../components/FieldValue";
import { Popover } from "../../../components/Popover";
import { Select } from "../../../components/Select";
import { Textarea } from "../../../components/Textarea";
import { SourceMark } from "../../../components/SourceMark";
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
  const [showDismissed, setShowDismissed] = useState(false);
  const rows = useCanonDiscrepancies(run.id, true, showDismissed);
  const dismissals = useDismissals(run.kind);

  const items = useMemo(() => rows.data?.items ?? [], [rows.data]);
  const dismissalById = useMemo(
    () => new Map((dismissals.data ?? []).map((dismissal) => [dismissal.id, dismissal])),
    [dismissals.data],
  );
  const filtered = useMemo(() => {
    return filterDiscrepancies(items, { level, field: field === "" ? null : field, source: source === "" ? null : source });
  }, [items, level, field, source]);

  const fields = useMemo(() => discrepancyFields(items), [items]);
  const sources = useMemo(() => discrepancySources(items), [items]);

  if (rows.isError) {
    return <ErrorState problem="The discrepancies could not be loaded" error={rows.error} onRetry={() => void rows.refetch()} />;
  }
  if (rows.isPending) {
    return <p className="text-label text-muted">Loading discrepancies…</p>;
  }

  const groups = groupDiscrepancies(filtered);
  const dismissedCount = rows.data?.dismissed_count ?? 0;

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
        <label className="inline-flex cursor-pointer items-center gap-2 text-label select-none">
          <input
            type="checkbox"
            checked={showDismissed}
            onChange={(event) => setShowDismissed(event.target.checked)}
            className="size-4 accent-[var(--signal-orange)]"
          />
          Show dismissed ({dismissedCount})
        </label>
        <span className="text-label text-muted">
          {filtered.length} of {items.length}
        </span>
        <span className="ml-auto">
          <DiscrepancyMenu runId={run.id} includeMinor={level === "conflicts_minor"} />
        </span>
      </div>

      {groups.length === 0 ? (
        <EmptyState
          message={
            items.length === 0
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
                <DiscrepancyRowView
                  key={`${row.index}:${row.field}`}
                  run={run}
                  row={row}
                  dismissal={dismissalById.get(row.dismissed_by ?? -1)}
                />
              ))}
            </div>
          </Disclosure>
        ))
      )}
    </div>
  );
}

function DiscrepancyRowView({
  run,
  row,
  dismissal,
}: {
  run: CanonRunDetail;
  row: DiscrepancyRow;
  /** The dismissal hiding this row, when it is dismissed. */
  dismissal: { id: number; reason: DismissReason; note: string | null } | undefined;
}) {
  const chosen = row.chosen.length > 0 ? row.chosen : [];
  const remove = useDeleteDismissal();
  return (
    <div className={`overflow-x-auto py-2 ${dismissal !== undefined ? "bg-surface-muted/50" : ""}`}>
      <div className="grid min-w-[36rem] grid-cols-[minmax(14rem,1fr)_minmax(12rem,20rem)_1fr_auto] items-start gap-x-3 gap-y-1 border-b border-border text-label">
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
        <span className="flex flex-col items-end gap-1">
          {dismissal === undefined ? (
            <DismissButton row={row} />
          ) : (
            <>
              <span className="text-micro text-muted">
                Dismissed: {DISMISS_REASON_LABELS[dismissal.reason]}.
                {dismissal.note !== null && dismissal.note !== "" ? ` ${dismissal.note}` : ""}
              </span>
              <Button variant="ghost" size="sm" onClick={() => remove.mutate(dismissal.id)}>
                Undo
              </Button>
              {remove.isError && (
                <span role="alert" className="text-micro text-conflict">
                  {errorMessage(remove.error)}
                </span>
              )}
            </>
          )}
        </span>
      </div>
    </div>
  );
}

const DISMISS_SCOPES = [
  { id: "pair", label: "Only this source pair" },
  { id: "any", label: "Any sources" },
] as const;

type DismissScope = (typeof DISMISS_SCOPES)[number]["id"];

/** The Dismiss action and its popover form: reason, optional note, scope. */
function DismissButton({ row }: { row: DiscrepancyRow }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<DismissReason>("known_difference");
  const [note, setNote] = useState("");
  const [scope, setScope] = useState<DismissScope>("pair");
  const anchor = useRef<HTMLButtonElement>(null);
  const create = useCreateDismissal();

  function submit() {
    create.mutate(
      {
        kind: row.kind as CanonKind,
        field: row.field,
        sources: scope === "pair" ? disagreementSources(row) : [],
        level: row.level,
        reason,
        note: note.trim() === "" ? null : note.trim(),
      },
      { onSuccess: () => setOpen(false) },
    );
  }

  return (
    <>
      <button
        ref={anchor}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((previous) => !previous)}
        className="inline-flex h-8 cursor-pointer items-center rounded-[var(--radius-base)] px-2 text-label text-muted hover:bg-surface-muted hover:text-text"
      >
        Dismiss
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} align="end" className="w-72">
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <p className="text-label font-medium">
            Dismiss {humanize(row.field)} for {row.label}
          </p>
          <Select aria-label="Reason" value={reason} onChange={(event) => setReason(event.target.value as DismissReason)}>
            {(Object.keys(DISMISS_REASON_LABELS) as DismissReason[]).map((value) => (
              <option key={value} value={value}>
                {DISMISS_REASON_LABELS[value]}
              </option>
            ))}
          </Select>
          <Textarea
            rows={2}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Note (optional)"
            aria-label="Note"
            className="font-[family-name:var(--font-body)]"
          />
          <div role="radiogroup" aria-label="Scope" className="flex flex-col gap-1">
            {DISMISS_SCOPES.map((option) => (
              <label key={option.id} className="inline-flex cursor-pointer items-center gap-2 text-label select-none">
                <input
                  type="radio"
                  name="dismiss-scope"
                  checked={scope === option.id}
                  onChange={() => setScope(option.id)}
                  className="size-4 accent-[var(--signal-orange)]"
                />
                {option.label}
              </label>
            ))}
          </div>
          {create.isError && (
            <span role="alert" className="text-micro text-conflict">
              {errorMessage(create.error)}
            </span>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" size="sm" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="primary" size="sm" type="submit" disabled={create.isPending}>
              Dismiss
            </Button>
          </div>
        </form>
      </Popover>
    </>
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
