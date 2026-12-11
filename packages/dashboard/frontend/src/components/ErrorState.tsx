import { AlertTriangle, RotateCw } from "lucide-react";
import { errorMessage } from "../api/client";
import { Button } from "./Button";

interface ErrorStateProps {
  /** What went wrong; defaults to the error's own message. */
  problem?: string;
  error: unknown;
  /** Recovery action; defaults to "Try again" when onRetry is given. */
  onRetry?: () => void;
  retryLabel?: string;
}

/** Shown where data failed to load: the problem, then the recovery. */
export function ErrorState({ problem, error, onRetry, retryLabel = "Try again" }: ErrorStateProps) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2 rounded-[var(--radius-base)] border border-border bg-surface px-4 py-3">
      <div className="flex items-center gap-2 text-label font-medium text-conflict">
        <AlertTriangle size={15} aria-hidden />
        {problem ?? "This data could not be loaded"}
      </div>
      <p className="text-label text-muted">{errorMessage(error)}</p>
      {onRetry !== undefined && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          <RotateCw size={13} aria-hidden />
          {retryLabel}
        </Button>
      )}
    </div>
  );
}
