import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";

interface DisclosureProps {
  /** Summary text; keep it a plain label, not a heading. */
  summary: ReactNode;
  defaultOpen?: boolean;
  className?: string;
  children: ReactNode;
}

/** Native details/summary with a rotating chevron before the label. */
export function Disclosure({ summary, defaultOpen = false, className = "", children }: DisclosureProps) {
  return (
    <details open={defaultOpen} className={`group ${className}`}>
      <summary className="flex cursor-pointer list-none items-center gap-1 rounded-[var(--radius-small)] py-1 text-label font-medium text-text select-none hover:bg-surface-muted [&::-webkit-details-marker]:hidden">
        <ChevronRight
          size={14}
          className="shrink-0 text-muted transition-transform duration-150 group-open:rotate-90"
          aria-hidden
        />
        {summary}
      </summary>
      <div className="pt-1 pb-1">{children}</div>
    </details>
  );
}
