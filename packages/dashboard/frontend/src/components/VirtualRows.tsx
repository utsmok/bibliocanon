import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

interface VirtualRowsProps<T> {
  items: T[];
  /** Estimated row height in px; refined after the first render. */
  estimateSize?: number;
  overscan?: number;
  className?: string;
  renderItem: (item: T, index: number) => React.ReactNode;
}

/**
 * Scroll container that renders only visible rows, for lists over a few
 * hundred entries. Used by canon batch views and long discrepancy tables.
 */
export function VirtualRows<T>({
  items,
  estimateSize = 36,
  overscan = 12,
  className = "",
  renderItem,
}: VirtualRowsProps<T>) {
  const parentRef = useRef<HTMLDivElement>(null);
  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => estimateSize,
    overscan,
  });

  return (
    <div ref={parentRef} className={`overflow-y-auto ${className}`}>
      <div style={{ height: virtualizer.getTotalSize(), position: "relative" }}>
        {virtualizer.getVirtualItems().map((row) => {
          const item = items[row.index];
          return (
            <div
              key={row.key}
              data-index={row.index}
              ref={virtualizer.measureElement}
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                width: "100%",
                transform: `translateY(${row.start}px)`,
              }}
            >
              {renderItem(item!, row.index)}
            </div>
          );
        })}
      </div>
    </div>
  );
}
