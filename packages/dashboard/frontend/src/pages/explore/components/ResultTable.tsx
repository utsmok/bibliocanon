import { useMemo, useRef, useState } from "react";
import { Check, Columns3 } from "lucide-react";
import type { RunItem } from "../../../api/types";
import { EmptyState } from "../../../components/EmptyState";
import { Popover, handleMenuKeyDown } from "../../../components/Popover";
import { VirtualRows } from "../../../components/VirtualRows";
import { formatNumber } from "../../../lib/format";

interface ResultTableProps {
  items: RunItem[];
  /** Storage scope for the column picker, per result model. */
  storageKey: string;
}

interface Column {
  key: string;
  numeric: boolean;
}

const DEFAULT_VISIBLE = 8;

/** Short cell text; nested values summarize instead of expanding. */
function cellText(value: unknown, key: string): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    return key.includes("year") ? String(value) : formatNumber(value);
  }
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return `${value.length} items`;
  return "{...}";
}

/**
 * The Table tab: columns discovered from the first 200 records, sortable,
 * virtualized rows, and a column picker persisted per model.
 */
export function ResultTable({ items, storageKey }: ResultTableProps) {
  const columns = useMemo(() => discoverColumns(items), [items]);
  const [visible, setVisible] = useState<string[]>(() => loadColumns(storageKey, columns));
  const [sort, setSort] = useState<{ key: string; dir: "asc" | "desc" } | null>(null);
  const [loadedKey, setLoadedKey] = useState(storageKey);
  if (loadedKey !== storageKey) {
    setLoadedKey(storageKey);
    setVisible(loadColumns(storageKey, columns));
    setSort(null);
  }
  const [pickerOpen, setPickerOpen] = useState(false);
  const pickerAnchor = useRef<HTMLButtonElement>(null);

  const shown = columns.filter((column) => visible.includes(column.key));
  const template =
    shown.length > 1
      ? `minmax(12rem, 18rem) repeat(${shown.length - 1}, minmax(8rem, 1fr))`
      : "minmax(12rem, 1fr)";

  const sorted = useMemo(() => {
    if (sort === null) return items;
    const column = columns.find((entry) => entry.key === sort.key);
    const factor = sort.dir === "asc" ? 1 : -1;
    const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
    return [...items].sort((a, b) => {
      const left = a.data[sort.key];
      const right = b.data[sort.key];
      if (left === undefined || left === null) return right === undefined || right === null ? 0 : 1;
      if (right === undefined || right === null) return -1;
      if (column?.numeric === true) {
        return factor * (Number(left) - Number(right));
      }
      return factor * collator.compare(String(left), String(right));
    });
  }, [items, sort, columns]);

  function toggleColumn(key: string) {
    setVisible((previous) => {
      const next = previous.includes(key)
        ? previous.filter((entry) => entry !== key)
        : [...previous, key];
      saveColumns(storageKey, next);
      return next;
    });
  }

  function resetColumns() {
    const defaults = columns.slice(0, DEFAULT_VISIBLE).map((column) => column.key);
    setVisible(defaults);
    saveColumns(storageKey, defaults);
  }

  function changeSort(key: string) {
    setSort((previous) =>
      previous?.key === key ? { key, dir: previous.dir === "asc" ? "desc" : "asc" } : { key, dir: "asc" },
    );
  }

  return (
    <div className="flex min-h-0 flex-col gap-2">
      <div className="flex items-center justify-end">
        <button
          ref={pickerAnchor}
          type="button"
          aria-haspopup="menu"
          aria-expanded={pickerOpen}
          onClick={() => setPickerOpen((previous) => !previous)}
          className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-label font-medium hover:bg-surface-muted"
        >
          <Columns3 size={14} aria-hidden />
          Columns
        </button>
        <Popover
          open={pickerOpen}
          onClose={() => setPickerOpen(false)}
          anchor={pickerAnchor}
          align="end"
          className="max-h-80 w-64 overflow-y-auto"
        >
          <ul
            role="menu"
            aria-label="Columns"
            className="flex flex-col"
            onKeyDown={(event) => handleMenuKeyDown(event, () => setPickerOpen(false), pickerAnchor)}
          >
            {columns.map((column) => {
              const checked = visible.includes(column.key);
              return (
                <li key={column.key} role="none">
                  <button
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={checked}
                    onClick={() => toggleColumn(column.key)}
                    className="flex w-full cursor-pointer items-center gap-2 rounded-[var(--radius-small)] px-2 py-1 font-mono text-label hover:bg-surface-muted"
                  >
                    <span
                      aria-hidden
                      className={`inline-flex size-4 shrink-0 items-center justify-center rounded-[2px] border ${
                        checked ? "border-accent bg-accent text-on-accent" : "border-control bg-surface"
                      }`}
                    >
                      {checked && <Check size={12} />}
                    </span>
                    <span className="truncate">{column.key}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </Popover>
      </div>

      {shown.length === 0 ? (
        <EmptyState
          message="All columns are hidden."
          action={{ label: "Reset columns", onClick: resetColumns }}
        />
      ) : (
        <div
          role="region"
          aria-label="Result table"
          tabIndex={0}
          className="h-[calc(100dvh-18rem)] min-h-64 overflow-auto rounded-[var(--radius-base)] border border-border bg-surface"
        >
        <div role="table" aria-label="Result table" className="h-full">
        <div role="rowgroup" className="sticky top-0 z-10 bg-surface">
        <div role="row" className="grid items-center border-b border-border" style={{ gridTemplateColumns: template }}>
          {shown.map((column) => {
            const active = sort?.key === column.key;
            return (
              <div
                key={column.key}
                role="columnheader"
                aria-sort={active ? (sort?.dir === "desc" ? "descending" : "ascending") : undefined}
                className="px-2.5 py-2"
              >
                <button
                  type="button"
                  onClick={() => changeSort(column.key)}
                  aria-description="Sortable"
                  className="inline-flex min-h-6 cursor-pointer items-center gap-1 text-left font-mono text-label text-muted hover:text-text"
                >
                  {column.key}
                  <span aria-hidden className="text-micro">
                    {active ? (sort?.dir === "asc" ? "↑" : "↓") : "↕"}
                  </span>
                </button>
              </div>
            );
          })}
        </div>
        </div>
        <VirtualRows
          items={sorted}
          estimateSize={33}
          className="h-[calc(100%-2.6rem)]"
          renderItem={(item) => (
            <div role="row" className="grid border-b border-border" style={{ gridTemplateColumns: template }}>
              {shown.map((column) => (
                <div
                  key={column.key}
                  role="cell"
                  className={`truncate px-2.5 py-1.5 text-label ${column.numeric ? "text-right tabular-nums" : ""}`}
                  title={cellText(item.data[column.key], column.key)}
                >
                  {cellText(item.data[column.key], column.key)}
                </div>
              ))}
            </div>
          )}
        />
        </div>
        </div>
      )}
    </div>
  );
}

/** Union of top-level keys across the first 200 items, in first-seen order. */
function discoverColumns(items: RunItem[]): Column[] {
  const keys: string[] = [];
  const numeric = new Map<string, boolean>();
  for (const item of items.slice(0, 200)) {
    if (item.data === null || typeof item.data !== "object" || Array.isArray(item.data)) continue;
    for (const [key, value] of Object.entries(item.data)) {
      if (!numeric.has(key)) {
        keys.push(key);
        numeric.set(key, typeof value === "number");
      }
    }
  }
  return keys.map((key) => ({ key, numeric: numeric.get(key) === true }));
}

function columnStorageKey(storageKey: string): string {
  return `bibliofabric-columns:${storageKey}`;
}

function loadColumns(storageKey: string, columns: Column[]): string[] {
  let stored: string[] | null = null;
  try {
    const raw = localStorage.getItem(columnStorageKey(storageKey));
    if (raw !== null) {
      const parsed = JSON.parse(raw) as unknown;
      if (Array.isArray(parsed) && parsed.every((entry) => typeof entry === "string")) {
        stored = parsed as string[];
      }
    }
  } catch {
    // Unreadable storage: fall back to the defaults.
  }
  const known = stored?.filter((key) => columns.some((column) => column.key === key)) ?? [];
  return known.length > 0 ? known : columns.slice(0, DEFAULT_VISIBLE).map((column) => column.key);
}

function saveColumns(storageKey: string, keys: string[]): void {
  try {
    localStorage.setItem(columnStorageKey(storageKey), JSON.stringify(keys));
  } catch {
    // Storage full or unavailable: the picker still works for this session.
  }
}
