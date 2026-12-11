import type { ReactNode } from "react";
import { Button } from "./Button";

interface EmptyStateProps {
  /** What is missing and what to do next, in one or two sentences. */
  message: ReactNode;
  action?: { label: string; onClick: () => void };
  icon?: ReactNode;
}

/** Shown where data would be; always says what to do next. */
export function EmptyState({ message, action, icon }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-[var(--radius-base)] border border-dashed border-border px-6 py-10 text-center">
      {icon !== undefined && <div className="text-muted">{icon}</div>}
      <p className="max-w-prose text-label text-muted">{message}</p>
      {action !== undefined && (
        <Button variant="secondary" size="sm" onClick={action.onClick}>
          {action.label}
        </Button>
      )}
    </div>
  );
}
