import type { ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";

export interface SortState {
  key: string;
  dir: "asc" | "desc";
}

/** Scroll container for wide tables; keyboard users can scroll it. */
export function TableWrap({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div role="region" aria-label={label} tabIndex={0} className="overflow-x-auto rounded-[var(--radius-base)] border border-border bg-surface">
      {children}
    </div>
  );
}

/** Table with a sticky header row and hairline row rules (no zebra). */
export function Table({ dense = false, children }: { dense?: boolean; children: ReactNode }) {
  return (
    <table className={`w-full border-collapse text-body ${dense ? "text-label" : ""}`}>
      {children}
    </table>
  );
}

interface ThProps extends ThHTMLAttributes<HTMLTableCellElement> {
  /** Sortable header: renders a button that toggles the sort. */
  sortKey?: string;
  sort?: SortState;
  onSortChange?: (key: string) => void;
}

const baseHead = "sticky top-0 z-10 border-b border-border bg-surface px-2.5 py-2 text-left font-medium text-muted whitespace-nowrap";

/** Column header; with `sortKey` it is a sortable button with aria-sort. */
export function Th({ sortKey, sort, onSortChange, className = "", children, ...rest }: ThProps) {
  if (sortKey === undefined) {
    return (
      <th scope="col" className={`${baseHead} ${className}`} {...rest}>
        {children}
      </th>
    );
  }
  const active = sort?.key === sortKey;
  const Icon = active ? (sort?.dir === "desc" ? ArrowDown : ArrowUp) : ArrowUpDown;
  return (
    <th
      scope="col"
      className={`${baseHead} ${className}`}
      aria-sort={active ? (sort?.dir === "desc" ? "descending" : "ascending") : undefined}
      {...rest}
    >
      <button
        type="button"
        onClick={() => onSortChange?.(sortKey)}
        className="inline-flex cursor-pointer items-center gap-1 hover:text-text"
      >
        {children}
        <Icon size={13} className={active ? "text-accent-text" : "text-muted"} aria-hidden />
      </button>
    </th>
  );
}

type TdProps = TdHTMLAttributes<HTMLTableCellElement>;

/** Data cell; numeric content should set className="text-right tabular-nums". */
export function Td({ className = "", ...rest }: TdProps) {
  return (
    <td
      className={`border-b border-border px-2.5 py-1.5 align-middle text-text ${className}`}
      {...rest}
    />
  );
}

/** Table head wrapper. */
export function Thead({ children }: { children: ReactNode }) {
  return <thead>{children}</thead>;
}

/** Row; `onClick` is a convenience, put a real link in the primary cell too. */
export function Tr({
  onClick,
  className = "",
  children,
}: {
  onClick?: () => void;
  className?: string;
  children: ReactNode;
}) {
  return (
    <tr
      onClick={onClick}
      className={onClick ? `cursor-pointer hover:bg-surface-muted ${className}`.trim() : className}
    >
      {children}
    </tr>
  );
}
