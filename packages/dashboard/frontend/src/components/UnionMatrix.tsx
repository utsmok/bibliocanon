import { Check } from "lucide-react";
import type { UnionItem } from "../api/types";
import { sortUnionItems } from "../lib/canon";
import { itemSummary } from "./FieldValue";
import { SourceChip } from "./SourceMark";

interface UnionMatrixProps {
  items: UnionItem[];
  /** Sources in strip order; defines the column order. */
  sources: string[];
  /** Accessible name of the matrix. */
  label: string;
}

/**
 * Rows are the merged items of one union field, columns are the sources in
 * strip order; a check icon marks every source that listed the item. Items
 * one source alone listed are tagged "Only {source}"; the last column
 * counts the listings.
 */
export function UnionMatrix({ items, sources, label }: UnionMatrixProps) {
  const sorted = sortUnionItems(items);
  return (
    <div role="table" aria-label={label} className="overflow-x-auto rounded-[var(--radius-base)] border border-border text-label">
      <div role="row" className="flex border-b border-border bg-surface">
        <div role="columnheader" className="min-w-56 flex-1 px-2 py-1.5 font-medium text-muted">
          Merged items
        </div>
        {sources.map((source) => (
          <div key={source} role="columnheader" className="w-14 shrink-0 px-1 py-1.5 text-center">
            <SourceChip source={source} compact />
          </div>
        ))}
        <div role="columnheader" className="w-28 shrink-0 px-2 py-1.5 text-right font-medium text-muted">
          Listed by
        </div>
      </div>
      {sorted.map((item) => (
        <div key={item.key} role="row" className="flex items-center border-b border-border last:border-b-0">
          <div role="cell" className="flex min-w-56 flex-1 flex-wrap items-center gap-x-2 px-2 py-1.5">
            {itemSummary(item.value).map((part, index) => (
              <span key={index} className={index === 0 ? "" : "text-muted"}>
                {part}
              </span>
            ))}
            {item.sources.length === 1 && (
              <span className="text-micro text-muted">(only {item.sources[0]})</span>
            )}
          </div>
          {sources.map((source) => (
            <div key={source} role="cell" className="flex w-14 shrink-0 justify-center py-1.5">
              {item.sources.includes(source) && <Check size={14} aria-label={`Listed by ${source}`} className="text-agree" />}
            </div>
          ))}
          <div role="cell" className="w-28 shrink-0 px-2 py-1.5 text-right tabular-nums text-muted">
            {item.sources.length} of {sources.length}
          </div>
        </div>
      ))}
    </div>
  );
}
