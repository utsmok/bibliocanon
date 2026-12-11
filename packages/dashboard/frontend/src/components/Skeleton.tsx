interface SkeletonProps {
  className?: string;
}

/**
 * Placeholder of the final height; size it with h-/w- utilities so the
 * layout does not shift when the data arrives.
 */
export function Skeleton({ className = "h-4 w-full" }: SkeletonProps) {
  return <div aria-hidden className={`skeleton ${className}`} />;
}

/** N skeleton rows sized like table rows. */
export function SkeletonRows({ rows = 5, height = "h-9" }: { rows?: number; height?: string }) {
  return (
    <div role="status" aria-label="Loading" className="flex flex-col gap-2">
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className={height} />
      ))}
    </div>
  );
}
