import { useEffect, useRef, useState } from "react";
import type { EntityView, FieldView } from "../../../api/types";
import {
  fieldCounts,
  fieldStrip,
  filterFields,
  type FieldFilter,
} from "../../../lib/canon";
import { humanize } from "../../../lib/format";
import { Button } from "../../../components/Button";
import { ComparisonPanel } from "../../../components/ComparisonPanel";
import { AgreementStrip } from "../../../components/SourceMark";
import { FieldValue } from "../../../components/FieldValue";
import { Input } from "../../../components/Input";
import { EmptyState } from "../../../components/EmptyState";

const ROW_GRID = "grid grid-cols-[13rem_minmax(12rem,1fr)_auto_6rem] items-start gap-x-3";

interface FieldsTabProps {
  entity: EntityView;
  order: string[];
  animate?: boolean;
  /** Field opened from a deep link (`?field=name`). */
  openField?: string | null;
  /** Filter preset from a deep link (`?filter=conflicts`). */
  initialFilter?: string | undefined;
  /** Opens the record inspector for one source value. */
  onOpenRecord: (record: { source: string; kind: string; recordId: string }) => void;
  /** Pins a field to one source's value; absent when pinning is off. */
  onPin?: (field: string, source: string) => void;
  /** Removes a field's pin; absent when pinning is off. */
  onUnpin?: (field: string, pinId: number) => void;
  /** Records each source returned in total; unused ones stay out of the comparison. */
  recordLimits?: Map<string, number>;
}

/**
 * The main view: one row per field with its value, the agreement strip in
 * rail order, and its state. A row toggles its comparison panel; `j`/`k`
 * move focus between rows, `o` toggles the open row.
 */
export function FieldsTab({
  entity,
  order,
  animate = false,
  openField,
  initialFilter,
  onOpenRecord,
  onPin,
  onUnpin,
  recordLimits,
}: FieldsTabProps) {
  const [filter, setFilter] = useState<FieldFilter>(() =>
    initialFilter === "differs" || initialFilter === "conflicts" || initialFilter === "empty" ? initialFilter : "all",
  );
  const [search, setSearch] = useState("");
  const [hideEmpty, setHideEmpty] = useState(true);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const rowRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const counts = fieldCounts(entity.fields);
  const rows = filterFields(entity.fields, filter, search, hideEmpty);

  // The filter keeps its controls even at zero matches: the toolbar stays
  // mounted, and the empty state offers a reset out of the trap.
  function resetFilters() {
    setFilter("all");
    setSearch("");
    setHideEmpty(false);
  }

  // Deep links open the field's comparison and scroll it into view.
  useEffect(() => {
    if (openField === undefined || openField === null) return;
    setOpen((previous) => new Set(previous).add(openField));
    const timer = setTimeout(() => {
      document.getElementById(`field-row-${openField}`)?.scrollIntoView({ block: "center" });
    }, 50);
    return () => clearTimeout(timer);
  }, [openField]);

  function toggle(name: string) {
    setOpen((previous) => {
      const next = new Set(previous);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }

  function onRowKey(event: React.KeyboardEvent, position: number) {
    const focusRow = (target: number) => rowRefs.current[Math.max(0, Math.min(rows.length - 1, target))]?.focus();
    if (event.key === "j") {
      event.preventDefault();
      focusRow(position + 1);
    }
    if (event.key === "k") {
      event.preventDefault();
      focusRow(position - 1);
    }
    if (event.key === "o") {
      event.preventDefault();
      toggle(rows[position]!.name);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label="Field filter" value={filter} onChange={(id) => setFilter(id as FieldFilter)} counts={counts} />
        <Input
          type="search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search fields"
          aria-label="Search fields"
          className="max-w-56"
        />
        <label className="inline-flex cursor-pointer items-center gap-2 text-label select-none">
          <input type="checkbox" checked={hideEmpty} onChange={(event) => setHideEmpty(event.target.checked)} className="size-4 accent-[var(--signal-orange)]" />
          Hide empty fields
        </label>
      </div>

      {rows.length === 0 ? (
        <EmptyState message="No field matches this filter." action={{ label: "Reset filters", onClick: resetFilters }} />
      ) : (
        <div role="table" aria-label="Fields of this entity">
        {rows.map((field, position) => (
          <FieldRow
            key={field.name}
            field={field}
            entity={entity}
            order={order}

            open={open.has(field.name)}
            animate={animate}
            rowRef={(node) => {
              rowRefs.current[position] = node;
            }}
            onToggle={() => toggle(field.name)}
            onKeyDown={(event) => onRowKey(event, position)}
            onOpenField={(name) => {
              setOpen((previous) => new Set(previous).add(name));
              setTimeout(() => document.getElementById(`field-row-${name}`)?.scrollIntoView({ block: "center" }), 50);
            }}
            onOpenRecord={(source, recordId, kind) => onOpenRecord({ source, kind, recordId })}
            onPin={onPin}
            onUnpin={onUnpin}
            recordLimits={recordLimits}
          />
        ))}
        </div>
      )}
    </div>
  );
}

const FILTER_SEGMENTS: { id: FieldFilter; label: string; countOf: (counts: ReturnType<typeof fieldCounts>) => number }[] = [
  { id: "all", label: "All", countOf: (counts) => counts.all },
  { id: "differs", label: "Differs", countOf: (counts) => counts.differs },
  { id: "conflicts", label: "Conflicts", countOf: (counts) => counts.conflicts },
  { id: "empty", label: "Empty", countOf: (counts) => counts.empty },
];

function Segmented({
  label,
  value,
  onChange,
  counts,
}: {
  label: string;
  value: FieldFilter;
  onChange: (id: FieldFilter) => void;
  counts: ReturnType<typeof fieldCounts>;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex overflow-hidden rounded-[var(--radius-base)] border border-border">
      {FILTER_SEGMENTS.map((segment) => {
        const selected = segment.id === value;
        return (
          <label
            key={segment.id}
            className={`cursor-pointer px-2.5 py-1 text-label font-medium select-none ${
              selected ? "bg-accent text-on-accent" : "bg-surface text-text hover:bg-surface-muted"
            } has-focus-visible:outline-2 has-focus-visible:-outline-offset-2 has-focus-visible:outline-accent`}
          >
            <input type="radio" name="field-filter" className="sr-only" checked={selected} onChange={() => onChange(segment.id)} />
            {segment.label} {segment.countOf(counts)}
          </label>
        );
      })}
    </div>
  );
}

interface FieldRowProps {
  field: FieldView;
  entity: EntityView;
  order: string[];
  open: boolean;
  animate: boolean;
  rowRef?: (node: HTMLButtonElement | null) => void;
  onToggle: () => void;
  onKeyDown: (event: React.KeyboardEvent) => void;
  onOpenField: (name: string) => void;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
  onPin?: (field: string, source: string) => void;
  onUnpin?: (field: string, pinId: number) => void;
  recordLimits?: Map<string, number>;
}

function FieldRow({
  field,
  entity,
  order,
  open,
  animate,
  rowRef,
  onToggle,
  onKeyDown,
  onOpenField,
  onOpenRecord,
  onPin,
  onUnpin,
  recordLimits,
}: FieldRowProps) {
  const strip = fieldStrip(field, order);
  const union = field.items.length > 0;
  const describedBy = open ? `field-desc-${field.name}` : undefined;
  return (
    <div role="rowgroup" className="border-b border-border last:border-b-0">
      <div id={`field-row-${field.name}`} role="row" className={`${ROW_GRID} px-1 py-2 text-label`}>
        {/* The row's toggle is the field name alone, so links and buttons in
            the value cell are not nested inside a button. */}
        <div role="cell">
          <button
            type="button"
            ref={rowRef}
            aria-expanded={open}
            aria-describedby={describedBy}
            onClick={onToggle}
            onKeyDown={onKeyDown}
            className="cursor-pointer text-left font-medium hover:text-accent-text focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
          >
            {field.label !== "" ? field.label : humanize(field.name)}
          </button>
        </div>
        <span role="cell" className="min-w-0 text-body">
          <FieldValue value={field.value} name={field.name} />
        </span>
        <span role="cell" className="inline-flex flex-wrap items-center gap-0.5 pt-0.5">
          <AgreementStrip
            animate={animate}
            entries={strip}
            labels={Object.fromEntries(
              strip
                .map((entry) => [
                  entry.source,
                  union && entry.state === "agree"
                    ? "listed the item"
                    : entry.state === "agree"
                      ? "agrees"
                      : "",
                ])
                .filter(([, label]) => label !== ""),
            )}
          />
        </span>
        <span role="cell" className="flex flex-col items-end gap-1 text-right">
          {field.conflict === "conflict" ? (
            <span className="font-medium text-conflict">Conflict</span>
          ) : field.conflict === "minor" ? (
            <span className="font-medium text-minor">Minor</span>
          ) : union && new Set(field.items.flatMap((item) => item.sources)).size > 1 ? (
            <span className="text-muted">Union of {new Set(field.items.flatMap((item) => item.sources)).size}</span>
          ) : null}
          {field.pinned === true && (
            <span className="inline-flex items-center gap-1">
              <span className="rounded-[var(--radius-pill)] border border-accent px-2 py-0.5 text-micro font-medium text-accent-text">
                Pinned
              </span>
              {onUnpin !== undefined && field.pin_id != null && (
                <Button variant="ghost" size="sm" onClick={() => onUnpin(field.name, field.pin_id!)}>
                  Remove pin
                </Button>
              )}
            </span>
          )}
        </span>
      </div>
      {open && (
        <div role="row">
          <div role="cell" className="px-1 pb-2">
            <div className="pr-1 pl-[calc(13rem+0.75rem)]">
              <p id={`field-desc-${field.name}`} className="text-micro text-muted">
                {field.description ?? ""}
              </p>
              {/* The comparison panel has a fixed minimum width; it scrolls
                  here instead of stretching the page. */}
              <div className="overflow-x-auto pb-1">
                <ComparisonPanel
                  field={field}
                  sources={entity.sources}
                  order={order}
                  kind={entity.kind}
                  onOpenRecord={onOpenRecord}
                  onOpenField={onOpenField}
                  onPin={onPin}
                  onUnpin={onUnpin}
                  recordLimits={recordLimits}
                />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
